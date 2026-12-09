"""Tạo user agent + token API.

Cách chạy:
    python manage.py create_agent_token agent-blog --groups api_blog_writer
    python manage.py create_agent_token agent-blog --rotate        # xoá token cũ, cấp token mới

- User chưa có thì tạo mới, không có mật khẩu đăng nhập được (chỉ dùng token).
- Token chỉ in ra MỘT lần khi tạo; mất thì dùng --rotate.
- Không cấp token cho tài khoản quản lý quanly: mỗi agent một user riêng để thu hồi/khoanh quyền được.
"""
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from rest_framework.authtoken.models import Token

from App_Api.access import MANAGER_USERNAME
from App_Api.groups import API_GROUPS


class Command(BaseCommand):
    help = "Tạo user agent (nếu chưa có), gán group API và in token một lần."

    def add_arguments(self, parser):
        parser.add_argument('username')
        parser.add_argument(
            '--groups', nargs='+', default=[], metavar='GROUP',
            help=f"Group cần gán (thêm vào group đang có). Có sẵn: {', '.join(API_GROUPS)}.",
        )
        parser.add_argument('--rotate', action='store_true', help="Xoá token cũ và cấp token mới.")

    def handle(self, *args, username, groups, rotate, **options):
        if username == MANAGER_USERNAME:
            raise CommandError("Không cấp token cho tài khoản quản lý quanly. Tạo user riêng cho agent, vd. agent-blog.")

        group_objs = []
        for name in groups:
            group = Group.objects.filter(name=name).first()
            if group is None:
                raise CommandError(f"Chưa có group {name}. Chạy: python manage.py setup_api_groups")
            group_objs.append(group)

        User = get_user_model()
        with transaction.atomic():
            user, created = User.objects.get_or_create(username=username)
            if created:
                user.set_unusable_password()
                user.save(update_fields=['password'])
                self.stdout.write(f"Đã tạo user {username} (không có mật khẩu, chỉ dùng token).")
            elif user.is_superuser or user.is_staff:
                raise CommandError(f"{username} là tài khoản staff/superuser, không dùng làm agent.")
            elif user.has_usable_password():
                self.stdout.write(self.style.WARNING(
                    f"Lưu ý: {username} đã có và đăng nhập được bằng mật khẩu; nên dùng user riêng cho agent."
                ))
            if group_objs:
                user.groups.add(*group_objs)

            token = Token.objects.filter(user=user).first()
            if token and rotate:
                token.delete()
                token = None
            if token:
                self.stdout.write(self.style.WARNING(
                    f"{username} đã có token (không in lại). Cấp token mới: --rotate"
                ))
                key = None
            else:
                key = Token.objects.create(user=user).key

        current_groups = ', '.join(sorted(user.groups.values_list('name', flat=True))) or '(chưa có group)'
        self.stdout.write(f"Group của {username}: {current_groups}")
        if key:
            self.stdout.write(self.style.SUCCESS("Token (chỉ hiện một lần, lưu lại ngay):"))
            self.stdout.write(key)
