"""Trạng thái nháp / xuất bản dùng chung cho Post và Product.

- Nháp (draft): chỉ tài khoản quản lý thấy (xem trước).
- Xuất bản (published): công khai. Với Post, nếu published_at ở tương lai
  thì đó là "hẹn giờ" — chưa hiện cho khách đến khi tới giờ.
"""
from django.db import models


class PublishStatus(models.TextChoices):
    DRAFT = 'draft', 'Nháp'
    PUBLISHED = 'published', 'Xuất bản'


def can_preview_unpublished(user):
    """Tài khoản quản lý (xem App_Quanly/decorators.py) được xem trước nháp/hẹn giờ."""
    return bool(user and user.is_authenticated and user.username == 'quanly')
