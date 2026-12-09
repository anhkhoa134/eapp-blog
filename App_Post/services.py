"""Nghiệp vụ bài viết dùng chung cho trang quản lý và REST API (App_Api/blog).

Các hàm nhận dữ liệu thuần (str/dict/file/User), không nhận ``request``.
Site chỉ có một ngôn ngữ (tiếng Việt): không có cột dịch như ecom_final.
"""
from django.db import transaction
from django.utils import timezone

from App_Core.markdown import markdown_to_html
from App_Post.models import Post, PostContent, PostPhoto


def _now():
    return timezone.now().replace(second=0, microsecond=0)


def _apply_fields(post, *, title=None, description=None, **fields):
    if title is not None:
        post.title = title.strip()
    if description is not None:
        post.description = description or ''
    for name, value in fields.items():
        setattr(post, name, value)


def create_post(*, user=None, title, description='', image=None, **fields):
    """Tạo bài viết NHÁP. ``fields``: subject, subsubject, featured, author, external_id..."""
    with transaction.atomic():
        post = Post(status=Post.Status.DRAFT)
        post.upload_user = user
        _apply_fields(post, title=title, description=description, **fields)
        if image is not None:
            post.image = image
        post.save()
        return post


def update_post(post, *, user=None, image=None, **changes):
    """Sửa metadata (title, description, subject, subsubject, featured, author...).

    Không đổi status/published_at: dùng publish_post / unpublish_post.
    """
    with transaction.atomic():
        post.upload_user = user
        _apply_fields(post, **changes)
        if image is not None:
            post.image = image
        post.save()
        return post


def render_content(*, html=None, markdown=None):
    """HTML (hoặc Markdown -> HTML). Làm sạch HTML diễn ra trong PostContent.save()."""
    if markdown is not None:
        return markdown_to_html(markdown)
    return html or ''


def set_post_content(post, html):
    """Thay toàn bộ nội dung bài. HTML được làm sạch và ảnh /media/ bị gỡ khỏi nội dung được xoá
    trong PostContent.save()."""
    with transaction.atomic():
        content, _created = PostContent.objects.get_or_create(post=post)
        content.content = html or ''
        content.save()
        # Bài có updated_at = lúc sửa nội dung (agent lọc theo updated_after)
        Post.objects.filter(pk=post.pk).update(updated_at=timezone.now())
        return content


def publish_post(post, published_at=None):
    """Xuất bản. ``published_at`` ở tương lai = hẹn giờ; bỏ trống thì giữ ngày cũ, chưa có thì = bây giờ."""
    post.status = Post.Status.PUBLISHED
    if published_at is not None:
        post.published_at = published_at
    elif not post.published_at:
        post.published_at = _now()
    post.save()
    return post


def unpublish_post(post):
    """Về nháp (giữ published_at để xuất bản lại vẫn giữ ngày đăng)."""
    post.status = Post.Status.DRAFT
    post.save()
    return post


def add_post_photos(post, files, *, user=None):
    """Thêm ảnh phụ (PostPhoto). Ảnh được nén trong PostPhoto.save()."""
    photos = []
    for f in files:
        photo = PostPhoto(post=post, photo=f)
        photo.upload_user = user
        photo.save()
        photos.append(photo)
    return photos
