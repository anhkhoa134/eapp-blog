from zoneinfo import ZoneInfo

from django.conf import settings
from rest_framework import serializers

from App_Core.constants import LIMIT_PRODUCT_OR_POST
from App_Core.model_utils import create_slug
from App_Core.remote_image import RemoteImageError, fetch_remote_image, image_file_from_bytes, max_image_bytes
from App_Post import services
from App_Post.models import Post, PostPhoto, SubSubject, Subject


# ---------------------------------------------------------------------------- tiện ích
def absolute(request, url):
    if not url:
        return None
    return request.build_absolute_uri(url) if request is not None else url


def read_image(file=None, url=None):
    """Ảnh từ multipart hoặc image_url -> file đã kiểm tra (định dạng, dung lượng, đúng là ảnh)."""
    try:
        if url:
            return fetch_remote_image(url)
        if file.size > max_image_bytes():
            raise RemoteImageError(f'Ảnh vượt quá {max_image_bytes() // (1024 * 1024)}MB.')
        file.seek(0)
        return image_file_from_bytes(file.read(), file.name)
    except RemoteImageError as exc:
        raise serializers.ValidationError(str(exc))


def content_from(attrs):
    """content_html | content_markdown -> HTML (chưa làm sạch; PostContent.save() làm sạch). None nếu không gửi."""
    if 'content_html' in attrs and 'content_markdown' in attrs:
        raise serializers.ValidationError('Chỉ gửi content_html HOẶC content_markdown.')
    if 'content_html' not in attrs and 'content_markdown' not in attrs:
        return None
    return services.render_content(html=attrs.get('content_html'), markdown=attrs.get('content_markdown'))


# ---------------------------------------------------------------------------- chủ đề
class SubSubjectSerializer(serializers.ModelSerializer):
    class Meta:
        model = SubSubject
        fields = ['id', 'title', 'slug', 'description']


class SubjectSerializer(serializers.ModelSerializer):
    subsubjects = SubSubjectSerializer(many=True, read_only=True)

    class Meta:
        model = Subject
        fields = ['id', 'title', 'slug', 'description', 'subsubjects']


class RefSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    title = serializers.CharField()


# ---------------------------------------------------------------------------- bài viết (đọc)
class PostPhotoSerializer(serializers.ModelSerializer):
    url = serializers.SerializerMethodField()

    class Meta:
        model = PostPhoto
        fields = ['id', 'url']

    def get_url(self, obj) -> str | None:
        return absolute(self.context.get('request'), obj.photo.url if obj.photo else None)


class PostSerializer(serializers.ModelSerializer):
    state = serializers.SerializerMethodField(
        help_text='draft = nháp; scheduled = đã chọn xuất bản nhưng published_at ở tương lai; published = đang hiện công khai.')
    subject = RefSerializer(read_only=True)
    subsubject = RefSerializer(read_only=True)
    image = serializers.SerializerMethodField()
    thumbnail = serializers.SerializerMethodField()
    photos = PostPhotoSerializer(source='photo_post', many=True, read_only=True)
    url = serializers.SerializerMethodField(help_text='URL công khai; null khi bài chưa hiện cho khách (nháp/hẹn giờ).')
    preview_url = serializers.SerializerMethodField(
        help_text='URL trang bài; tài khoản quanly xem trước được cả khi là nháp/hẹn giờ. null nếu chưa có chủ đề.')

    class Meta:
        model = Post
        fields = [
            'id', 'external_id', 'slug', 'title', 'seo_title', 'description',
            'status', 'state', 'published_at', 'featured', 'author',
            'subject', 'subsubject', 'image', 'thumbnail', 'photos',
            'url', 'preview_url', 'created_at', 'updated_at',
        ]

    def get_state(self, obj) -> str:
        if obj.is_draft:
            return 'draft'
        return 'scheduled' if obj.is_scheduled else 'published'

    def get_image(self, obj) -> str | None:
        return absolute(self.context.get('request'), obj.image.url if obj.image else None)

    def get_thumbnail(self, obj) -> str | None:
        return absolute(self.context.get('request'), obj.thumbnail.url if obj.thumbnail else None)

    def _page_url(self, obj):
        if not (obj.subject_id and obj.slug):
            return None
        return absolute(self.context.get('request'), obj.get_absolute_url())

    def get_url(self, obj) -> str | None:
        return self._page_url(obj) if obj.is_live else None

    def get_preview_url(self, obj) -> str | None:
        return self._page_url(obj)


class PostDetailSerializer(PostSerializer):
    content = serializers.SerializerMethodField(help_text='HTML nội dung (đã làm sạch).')

    class Meta(PostSerializer.Meta):
        fields = PostSerializer.Meta.fields + ['content']

    def get_content(self, obj) -> str | None:
        content = getattr(obj, 'postcontent', None)
        return content.content if content else None


# ---------------------------------------------------------------------------- bài viết (ghi)
class PostWriteSerializer(serializers.Serializer):
    """Tạo (luôn là nháp) / sửa metadata. Trạng thái đổi qua /publish/, /unpublish/."""
    title = serializers.CharField(max_length=255, help_text='Tiêu đề (bắt buộc khi tạo, không trùng).')
    seo_title = serializers.CharField(
        required=False, allow_blank=True, max_length=70,
        help_text='Tiêu đề SEO cho thẻ <title> (nên ≤ 60 ký tự); để trống = dùng title.')
    description = serializers.CharField(required=False, allow_blank=True)
    subject_id = serializers.PrimaryKeyRelatedField(
        queryset=Subject.objects.all(), source='subject', help_text='Chủ đề, lấy từ GET /subjects/.')
    subsubject_id = serializers.PrimaryKeyRelatedField(
        queryset=SubSubject.objects.all(), source='subsubject', required=False, allow_null=True)
    featured = serializers.BooleanField(required=False)
    author = serializers.CharField(required=False, allow_blank=True, max_length=50)
    external_id = serializers.CharField(
        required=False, allow_null=True, max_length=100,
        help_text='Mã do agent tự đặt; gửi lại cùng external_id trả về bài đã có (200) thay vì tạo bài mới. Chỉ đặt khi tạo.')
    content_html = serializers.CharField(required=False, allow_blank=True, help_text='Nội dung HTML (chỉ khi tạo).')
    content_markdown = serializers.CharField(required=False, allow_blank=True, help_text='Như content_html nhưng Markdown.')
    image = serializers.ImageField(required=False, help_text='Ảnh chính (multipart).')
    image_url = serializers.URLField(required=False, help_text='Ảnh chính tải từ URL https công khai.')

    def validate_external_id(self, value):
        if self.instance is not None:
            raise serializers.ValidationError('Không đổi được external_id sau khi tạo.')
        return (value or '').strip() or None

    def _unique(self, column, value, message):
        qs = Post.objects.filter(**{column: value})
        if self.instance is not None:
            qs = qs.exclude(pk=self.instance.pk)
        if value and qs.exists():
            raise serializers.ValidationError(message)

    def validate_title(self, value):
        value = value.strip()
        slug = create_slug(value)
        if not slug:
            raise serializers.ValidationError('Tiêu đề phải có chữ hoặc số.')
        self._unique('title', value, 'Tiêu đề này đã tồn tại.')
        self._unique('slug', slug, 'Đã có bài khác cùng đường dẫn (slug) với tiêu đề này.')
        return value

    def validate(self, attrs):
        if self.instance is None and Post.objects.count() >= LIMIT_PRODUCT_OR_POST:
            raise serializers.ValidationError(f'Số lượng bài viết không được vượt quá {LIMIT_PRODUCT_OR_POST}.')
        if self.instance is not None and ('content_html' in attrs or 'content_markdown' in attrs):
            raise serializers.ValidationError('Sửa nội dung bằng PUT /posts/{id}/content/.')
        html = content_from(attrs)
        attrs.pop('content_html', None)
        attrs.pop('content_markdown', None)
        if html is not None:
            attrs['content'] = html
        if 'image' in attrs and 'image_url' in attrs:
            raise serializers.ValidationError('Chỉ gửi image HOẶC image_url.')
        subject = attrs.get('subject', getattr(self.instance, 'subject', None))
        subsubject = attrs.get('subsubject', getattr(self.instance, 'subsubject', None))
        if subsubject is not None and subsubject.subject_id != getattr(subject, 'id', None):
            raise serializers.ValidationError({'subsubject_id': 'Chủ đề phụ không thuộc chủ đề đã chọn.'})
        if 'image' in attrs or 'image_url' in attrs:
            attrs['image'] = read_image(attrs.pop('image', None), attrs.pop('image_url', None))
        return attrs

    def create(self, validated_data):
        user = self.context['request'].user
        content = validated_data.pop('content', None)
        post = services.create_post(user=user, **validated_data)
        if content is not None:
            services.set_post_content(post, content)
        return post

    def update(self, instance, validated_data):
        return services.update_post(instance, user=self.context['request'].user, **validated_data)


class PostContentSerializer(serializers.Serializer):
    """Thay toàn bộ nội dung: gửi content_html HOẶC content_markdown."""
    content_html = serializers.CharField(required=False, allow_blank=True)
    content_markdown = serializers.CharField(required=False, allow_blank=True)

    def validate(self, attrs):
        html = content_from(attrs)
        if html is None:
            raise serializers.ValidationError('Cần content_html hoặc content_markdown.')
        return {'content': html}


class PublishSerializer(serializers.Serializer):
    # Có default_timezone: giờ kèm múi (+07:00, Z) được đổi đúng sang giờ Việt Nam thay vì UTC (USE_TZ=False)
    published_at = serializers.DateTimeField(
        required=False, allow_null=True, default_timezone=ZoneInfo(settings.TIME_ZONE),
        help_text='Giờ đăng (giờ Việt Nam). Tương lai = hẹn giờ. Bỏ trống: giữ ngày cũ, chưa có thì là bây giờ.')


class PhotoUploadSerializer(serializers.Serializer):
    photos = serializers.ListField(child=serializers.ImageField(), required=False, help_text='Một hoặc nhiều ảnh (multipart).')
    image_url = serializers.URLField(required=False, help_text='Hoặc một ảnh tải từ URL https công khai.')

    def validate(self, attrs):
        files = [read_image(f) for f in attrs.get('photos', [])]
        if attrs.get('image_url'):
            files.append(read_image(url=attrs['image_url']))
        if not files:
            raise serializers.ValidationError('Cần photos hoặc image_url.')
        if len(files) > 10:
            raise serializers.ValidationError('Tối đa 10 ảnh mỗi lần.')
        attrs['files'] = files
        return attrs


class MediaUploadSerializer(serializers.Serializer):
    file = serializers.ImageField(required=False, help_text='Ảnh (multipart): JPEG, PNG, WebP, GIF.')
    image_url = serializers.URLField(required=False, help_text='Hoặc tải từ URL https công khai.')

    def validate(self, attrs):
        if bool(attrs.get('file')) == bool(attrs.get('image_url')):
            raise serializers.ValidationError('Gửi đúng một trong file hoặc image_url.')
        attrs['image'] = read_image(attrs.get('file'), attrs.get('image_url'))
        return attrs


class MediaSerializer(serializers.Serializer):
    url = serializers.CharField(help_text='Đường dẫn dưới MEDIA_URL (/media/...): dùng nguyên giá trị này làm src của <img>.')
    absolute_url = serializers.CharField()
    width = serializers.IntegerField()
    height = serializers.IntegerField()
