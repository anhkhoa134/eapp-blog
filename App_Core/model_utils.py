import io
import os
from datetime import datetime

from django.core.files.uploadedfile import InMemoryUploadedFile
from django.utils.text import slugify
from PIL import Image as PILImage


def create_slug(name):
    name = name.replace("Đ", "D").replace("đ", "d")
    return slugify(name)


def get_default_datetime():
    now = datetime.now()
    return now.replace(second=0, microsecond=0)


def _upload_user_id(instance):
    """Id người dùng đang upload, hoặc None khi lưu ngoài view (shell, command, API...).

    Ưu tiên ``instance.upload_user`` (service gán trực tiếp), sau đó
    ``instance.request.user`` (view gán ``instance.request = request``).
    Bỏ qua user chưa đăng nhập (AnonymousUser).
    """
    user = getattr(instance, 'upload_user', None)
    if user is None:
        request = getattr(instance, 'request', None)
        user = getattr(request, 'user', None)
    if user is None or not getattr(user, 'is_authenticated', False):
        return None
    return user.id


def _user_scoped_path(instance, folder, filename):
    user_id = _upload_user_id(instance)
    if user_id:
        return f'{user_id}/{folder}/{filename}'
    return f'{folder}/{filename}'


def user_directory_path_product(instance, filename):
    return _user_scoped_path(instance, 'products', filename)


def user_directory_path_productphoto(instance, filename):
    return _user_scoped_path(instance, 'productphotos', filename)


def user_directory_path_category(instance, filename):
    return _user_scoped_path(instance, 'categories', filename)


def user_directory_path_subcategory(instance, filename):
    return _user_scoped_path(instance, 'subcategories', filename)


def user_directory_path_post(instance, filename):
    return _user_scoped_path(instance, 'post', filename)


def user_directory_path_postphoto(instance, filename):
    return _user_scoped_path(instance, 'postphotos', filename)


def user_directory_path_subject(instance, filename):
    return _user_scoped_path(instance, 'subjects', filename)


def user_directory_path_subsubject(instance, filename):
    return _user_scoped_path(instance, 'subsubjects', filename)


def user_directory_path_profile(instance, filename):
    if instance.user:
        return f'home/{instance.user.id}/user/{filename}'
    return f'home/user/{filename}'


def compress_image(image, max_width=1200, max_height=1200):
    img = PILImage.open(image)
    if img.mode in ('RGBA', 'LA') or (img.mode == 'P' and 'transparency' in img.info):
        img = img.convert('RGBA')
    else:
        img = img.convert('RGB')
    img.thumbnail((max_width, max_height), PILImage.LANCZOS)

    output = io.BytesIO()
    img.save(output, format='WEBP', quality=70)
    output.seek(0)

    return InMemoryUploadedFile(
        output,
        'ImageField',
        f'{os.path.splitext(image.name)[0]}.webp',
        'image/webp',
        output.getbuffer().nbytes,
        None,
    )
