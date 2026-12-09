"""Tạo/cập nhật các group quyền cho agent dùng API (chạy lại nhiều lần không sao).

Cách chạy: python manage.py setup_api_groups
Mỗi lần chạy đặt quyền của group về đúng danh sách trong App_Api/groups.py (thêm thiếu, bỏ thừa).
Trang quản lý "Agent / API" cũng tự gọi bước này khi tạo/sửa quyền agent.
"""
from django.core.management.base import BaseCommand, CommandError

from App_Api.agents import AgentError, ensure_api_groups


class Command(BaseCommand):
    help = "Tạo/cập nhật group quyền API: api_blog_writer, api_moderator."

    def handle(self, *args, **options):
        try:
            results = ensure_api_groups()
        except AgentError as exc:
            raise CommandError(str(exc)) from exc
        for group_name, created, count in results:
            status = 'tạo mới' if created else 'cập nhật'
            self.stdout.write(f"{group_name}: {status}, {count} quyền")
        self.stdout.write(self.style.SUCCESS("Xong. Gán group cho agent bằng: create_agent_token <username> --groups ..."))
