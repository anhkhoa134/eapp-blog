"""Ai được làm gì qua API.

- Tài khoản quản lý `quanly` (nhận diện bằng username như App_Quanly/decorators.py) có mọi quyền.
- Agent: quyền Django chuẩn (add/change/view_<model>) cấp qua group, xem lệnh setup_api_groups.
- Quyền xuất bản tách riêng: App_Post.publish_post.
"""

# Tài khoản quản lý (App_Quanly/decorators.py so username == 'quanly')
MANAGER_USERNAME = 'quanly'

PUBLISH_POST_PERM = 'App_Post.publish_post'


def is_api_manager(user):
    return bool(user and user.is_authenticated and user.is_active and user.username == MANAGER_USERNAME)


def user_has_api_perm(user, perm):
    """Như user.has_perm nhưng tài khoản quanly luôn có quyền (quanly không phải superuser)."""
    if not (user and user.is_authenticated and user.is_active):
        return False
    return is_api_manager(user) or user.has_perm(perm)


def can_publish_post(user):
    return user_has_api_perm(user, PUBLISH_POST_PERM)
