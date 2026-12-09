"""Quản lý user agent dùng API: tạo, cấp quyền, cấp/đổi/thu hồi token, khoá/mở.

Dùng chung cho trang quản lý (App_Quanly/agent_views.py) và các lệnh setup_api_groups / create_agent_token.

Agent = user riêng cho một bot (không phải quanly, không phải staff/superuser), không có mật khẩu đăng nhập,
gọi API bằng token. Quyền là tổ hợp:
- group theo việc: viết blog, trả lời bình luận (App_Api/groups.py);
- quyền xuất bản tách riêng (gán thẳng cho user): App_Post.publish_post.
"""
import re
from dataclasses import dataclass

from django.apps import apps
from django.contrib.auth import get_user_model
from django.contrib.auth.management import create_permissions
from django.contrib.auth.models import Group, Permission
from django.db import transaction
from django.db.models import Q
from rest_framework.authtoken.models import Token

from App_Api.access import MANAGER_USERNAME, PUBLISH_POST_PERM
from App_Api.groups import API_GROUPS, group_permission_labels


@dataclass(frozen=True)
class Capability:
    code: str
    label: str
    help: str
    group: str = ''        # group API (App_Api/groups.py)
    permission: str = ''   # hoặc quyền gán thẳng cho user ('app_label.codename')


CAPABILITIES = (
    Capability('blog', 'Viết blog', 'Tạo/sửa bài viết nháp, nội dung, ảnh.', group='api_blog_writer'),
    Capability('moderate', 'Trả lời bình luận', 'Đọc và trả lời bình luận, đánh dấu đã đọc.', group='api_moderator'),
    Capability('publish_post', 'Xuất bản bài viết', 'Tự xuất bản/hẹn giờ bài, không cần người duyệt.',
               permission=PUBLISH_POST_PERM),
)
CAPABILITY_CODES = tuple(c.code for c in CAPABILITIES)

USERNAME_RE = re.compile(r'^[a-z0-9][a-z0-9._-]{2,49}$')


class AgentError(ValueError):
    """Lỗi nghiệp vụ có thông điệp hiển thị được cho người dùng."""


def ensure_api_groups():
    """Tạo/cập nhật các group API theo App_Api/groups.py (chạy lại nhiều lần không sao).

    Trả về ``[(group_name, created, permission_count), ...]``.
    """
    # Quyền được tạo sau migrate (post_migrate); gọi lại để chắc chắn có đủ khi DB vừa tạo.
    for app_config in apps.get_app_configs():
        create_permissions(app_config, verbosity=0)

    results = []
    with transaction.atomic():
        for group_name in API_GROUPS:
            perms = [_permission(label) for label in group_permission_labels(group_name)]
            group, created = Group.objects.get_or_create(name=group_name)
            group.permissions.set(perms)
            results.append((group_name, created, len(perms)))
    return results


def _permission(label):
    app_label, codename = label.split('.', 1)
    perm = Permission.objects.filter(content_type__app_label=app_label, codename=codename).first()
    if perm is None:
        raise AgentError(f"Không tìm thấy quyền {label} (đã chạy migrate chưa?)")
    return perm


def agents_queryset():
    """User agent: có token hoặc thuộc group API; bỏ quanly và staff/superuser."""
    User = get_user_model()
    return (
        User.objects.filter(Q(auth_token__isnull=False) | Q(groups__name__in=API_GROUPS))
        .exclude(username=MANAGER_USERNAME)
        .exclude(is_staff=True)
        .exclude(is_superuser=True)
        .distinct()
    )


def get_agent(pk):
    agent = agents_queryset().filter(pk=pk).first()
    if agent is None:
        raise AgentError("Không tìm thấy agent.")
    return agent


def validate_new_username(username):
    """Trả về username đã chuẩn hoá, hoặc raise AgentError."""
    username = (username or '').strip().lower()
    if not USERNAME_RE.match(username):
        raise AgentError("Tên agent 3–50 ký tự: chữ thường không dấu, số, dấu chấm, gạch ngang, gạch dưới.")
    if username == MANAGER_USERNAME:
        raise AgentError("Không dùng tài khoản quản lý làm agent.")
    if get_user_model().objects.filter(username__iexact=username).exists():
        raise AgentError("Tên này đã có người dùng. Chọn tên khác, ví dụ agent-blog.")
    return username


def agent_capabilities(user):
    """``{code: bool}`` cho từng quyền trong CAPABILITIES."""
    group_names = set(user.groups.values_list('name', flat=True))
    direct = {
        f'{app}.{codename}'
        for app, codename in user.user_permissions.values_list('content_type__app_label', 'codename')
    }
    return {
        c.code: (c.group in group_names) if c.group else (c.permission in direct)
        for c in CAPABILITIES
    }


def set_agent_capabilities(user, codes):
    """Đặt quyền của agent đúng bằng ``codes`` (thêm thiếu, bỏ thừa)."""
    codes = set(codes)
    unknown = codes - set(CAPABILITY_CODES)
    if unknown:
        raise AgentError(f"Quyền không hợp lệ: {', '.join(sorted(unknown))}")
    ensure_api_groups()
    with transaction.atomic():
        for c in CAPABILITIES:
            wanted = c.code in codes
            if c.group:
                group = Group.objects.get(name=c.group)
                (user.groups.add if wanted else user.groups.remove)(group)
            else:
                perm = _permission(c.permission)
                (user.user_permissions.add if wanted else user.user_permissions.remove)(perm)
    # has_perm() cache trên instance
    for attr in ('_perm_cache', '_user_perm_cache', '_group_perm_cache'):
        user.__dict__.pop(attr, None)


def create_agent(username, codes):
    """Tạo user agent (không mật khẩu) + quyền + token. Trả về ``(user, token_key)``."""
    username = validate_new_username(username)
    User = get_user_model()
    with transaction.atomic():
        user = User(username=username)
        user.set_unusable_password()
        user.save()
        set_agent_capabilities(user, codes)
        key = Token.objects.create(user=user).key
    return user, key


def rotate_token(user):
    """Xoá token cũ (nếu có), cấp token mới. Trả về key mới — chỉ hiện một lần."""
    with transaction.atomic():
        Token.objects.filter(user=user).delete()
        return Token.objects.create(user=user).key


def revoke_token(user):
    """Thu hồi token: agent không gọi API được nữa cho tới khi cấp token mới."""
    return Token.objects.filter(user=user).delete()[0] > 0


def set_agent_active(user, active):
    user.is_active = bool(active)
    user.save(update_fields=['is_active'])
    return user
