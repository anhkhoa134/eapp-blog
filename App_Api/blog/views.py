import os
import uuid
from datetime import datetime, time

from django.core.files.storage import default_storage
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.utils.dateparse import parse_date, parse_datetime
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, OpenApiResponse, extend_schema, extend_schema_view
from PIL import Image
from rest_framework import mixins, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from App_Api.access import can_publish_post
from App_Api.blog.serializers import (
    MediaSerializer,
    MediaUploadSerializer,
    PhotoUploadSerializer,
    PostContentSerializer,
    PostDetailSerializer,
    PostPhotoSerializer,
    PostSerializer,
    PostWriteSerializer,
    PublishSerializer,
    SubjectSerializer,
    SubSubjectSerializer,
)
from App_Api.permissions import (
    BASE_PERMISSIONS,
    ActionModelPermissions,
    ApiModelPermissions,
    CanPublishPost,
    HasAnyPermission,
)
from App_Api.throttling import ApiUploadRateThrottle, ApiUserRateThrottle
from App_Core.model_utils import compress_image
from App_Post import services
from App_Post.models import Post, PostPhoto, Subject

BLOG_TAG = 'Blog'


def mark_audit_object(request, object_type, object_id):
    """Cho ApiAuditMiddleware biết request ghi này tác động lên đối tượng nào.

    Middleware đọc thuộc tính trên HttpRequest gốc; DRF Request chỉ proxy khi đọc, nên phải gán vào ``_request``.
    """
    target = getattr(request, '_request', request)
    target.api_audit_object_type = object_type
    target.api_audit_object_id = '' if object_id is None else str(object_id)


@extend_schema_view(
    list=extend_schema(tags=[BLOG_TAG], summary='Danh sách chủ đề (kèm chủ đề phụ)'),
    retrieve=extend_schema(tags=[BLOG_TAG], summary='Một chủ đề'),
)
class SubjectViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = Subject.objects.prefetch_related('subsubjects').order_by('id')
    serializer_class = SubjectSerializer
    permission_classes = [*BASE_PERMISSIONS, ApiModelPermissions]

    @extend_schema(tags=[BLOG_TAG], summary='Chủ đề phụ của một chủ đề', responses=SubSubjectSerializer(many=True))
    @action(detail=True, methods=['get'], pagination_class=None)
    def subsubjects(self, request, pk=None):
        subject = self.get_object()
        return Response(SubSubjectSerializer(subject.subsubjects.order_by('id'), many=True).data)


POST_LIST_PARAMETERS = [
    OpenApiParameter('status', OpenApiTypes.STR, enum=['draft', 'scheduled', 'published'],
                     description='Lọc theo trạng thái suy ra (state).'),
    OpenApiParameter('subject', OpenApiTypes.INT, description='ID chủ đề.'),
    OpenApiParameter('q', OpenApiTypes.STR, description='Tìm trong tiêu đề/mô tả.'),
    OpenApiParameter('updated_after', OpenApiTypes.DATETIME,
                     description='Chỉ bài sửa sau thời điểm này (giờ Việt Nam, ISO 8601).'),
    OpenApiParameter('external_id', OpenApiTypes.STR, description='Tìm theo external_id.'),
]


@extend_schema_view(
    list=extend_schema(tags=[BLOG_TAG], summary='Danh sách bài viết', parameters=POST_LIST_PARAMETERS),
    retrieve=extend_schema(tags=[BLOG_TAG], summary='Chi tiết bài viết (kèm nội dung)'),
)
class PostViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet):
    """Bài viết. Không có DELETE: xoá bài do người làm ở trang quản lý."""
    queryset = Post.objects.select_related('subject', 'subsubject').prefetch_related('photo_post')
    permission_classes = [*BASE_PERMISSIONS, ActionModelPermissions]
    action_model_perms = {
        'content': ['change'],
        'photos': ['change'],
        'delete_photo': ['change'],
        'publish': ['change'],
        'unpublish': ['change'],
    }

    def initial(self, request, *args, **kwargs):
        # Ghi object cho nhật ký ngay từ đầu, để cả request bị từ chối (401/403/404) cũng có object_type/id
        if request.method not in ('GET', 'HEAD', 'OPTIONS') and kwargs.get('pk'):
            mark_audit_object(request, 'post', kwargs['pk'])
        super().initial(request, *args, **kwargs)

    def get_serializer_class(self):
        if self.action == 'list':
            return PostSerializer
        return PostDetailSerializer

    def get_permissions(self):
        permissions = super().get_permissions()
        if self.action in ('publish', 'unpublish'):
            permissions.append(CanPublishPost())
        return permissions

    def get_throttles(self):
        throttles = [ApiUserRateThrottle()]
        if self.action == 'photos' or (self.action in ('create', 'partial_update') and self.request.FILES):
            throttles.append(ApiUploadRateThrottle())
        return throttles

    def get_queryset(self):
        qs = super().get_queryset()
        if self.action != 'list':
            return qs.select_related('postcontent')
        params = self.request.query_params
        state = params.get('status')
        now = timezone.now()
        if state == 'draft':
            qs = qs.exclude(status=Post.Status.PUBLISHED)
        elif state == 'scheduled':
            qs = qs.filter(status=Post.Status.PUBLISHED, published_at__gt=now)
        elif state == 'published':
            qs = qs.published()
        elif state:
            raise ValidationError({'status': 'Dùng draft, scheduled hoặc published.'})
        if params.get('subject'):
            if not params['subject'].isdigit():
                raise ValidationError({'subject': 'Phải là số.'})
            qs = qs.filter(subject_id=params['subject'])
        if params.get('q'):
            q = params['q']
            qs = qs.filter(Q(title__icontains=q) | Q(description__icontains=q))
        if params.get('updated_after'):
            raw = params['updated_after']
            date_only = parse_date(raw)
            moment = parse_datetime(raw) or (datetime.combine(date_only, time.min) if date_only else None)
            if not moment:
                raise ValidationError({'updated_after': 'Ngày giờ ISO 8601, vd. 2026-12-09T08:00:00.'})
            if timezone.is_aware(moment):
                moment = timezone.make_naive(moment)  # USE_TZ=False: DB lưu giờ Việt Nam không kèm múi giờ
            qs = qs.filter(updated_at__gt=moment)
        if params.get('external_id'):
            qs = qs.filter(external_id=params['external_id'])
        return qs.order_by('-updated_at', '-id')

    def _detail(self, post, status_code=status.HTTP_200_OK):
        post = Post.objects.select_related('subject', 'subsubject', 'postcontent').prefetch_related('photo_post').get(pk=post.pk)
        return Response(PostDetailSerializer(post, context=self.get_serializer_context()).data, status=status_code)

    def _check_editable(self, post):
        """Người không có quyền xuất bản chỉ sửa được bài NHÁP: sửa bài đang hiện/hẹn giờ cũng là xuất bản."""
        if not post.is_draft and not can_publish_post(self.request.user):
            raise PermissionDenied(
                'Bài đã xuất bản hoặc đang hẹn giờ: cần quyền App_Post.publish_post để sửa. '
                'Nhờ người duyệt chuyển về nháp (unpublish) trước.')

    # ------------------------------------------------------------------ tạo / sửa
    @extend_schema(
        tags=[BLOG_TAG], summary='Tạo bài viết nháp',
        request=PostWriteSerializer,
        responses={201: PostDetailSerializer, 200: OpenApiResponse(PostDetailSerializer, 'Đã có bài cùng external_id')},
    )
    def create(self, request):
        external_id = request.data.get('external_id')
        if external_id:
            existing = Post.objects.filter(external_id=str(external_id).strip()).first()
            if existing:
                mark_audit_object(request, 'post', existing.pk)
                return self._detail(existing)
        serializer = PostWriteSerializer(data=request.data, context=self.get_serializer_context())
        serializer.is_valid(raise_exception=True)
        try:
            with transaction.atomic():
                post = serializer.save()
        except IntegrityError:
            # Hai request cùng external_id chạy song song: request sau trả bài của request trước
            existing = external_id and Post.objects.filter(external_id=str(external_id).strip()).first()
            if not existing:
                raise
            post = existing
            mark_audit_object(request, 'post', post.pk)
            return self._detail(post)
        mark_audit_object(request, 'post', post.pk)
        return self._detail(post, status.HTTP_201_CREATED)

    @extend_schema(tags=[BLOG_TAG], summary='Sửa metadata bài viết', request=PostWriteSerializer,
                   responses=PostDetailSerializer)
    def partial_update(self, request, pk=None):
        post = self.get_object()
        mark_audit_object(request, 'post', post.pk)
        self._check_editable(post)
        serializer = PostWriteSerializer(post, data=request.data, partial=True, context=self.get_serializer_context())
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return self._detail(post)

    @extend_schema(tags=[BLOG_TAG], summary='Thay toàn bộ nội dung (HTML hoặc Markdown)',
                   request=PostContentSerializer, responses=PostDetailSerializer)
    @action(detail=True, methods=['put'])
    def content(self, request, pk=None):
        post = self.get_object()
        mark_audit_object(request, 'post', post.pk)
        self._check_editable(post)
        serializer = PostContentSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        services.set_post_content(post, serializer.validated_data['content'])
        return self._detail(post)

    # ------------------------------------------------------------------ ảnh phụ
    @extend_schema(tags=[BLOG_TAG], summary='Thêm ảnh phụ', request=PhotoUploadSerializer,
                   responses={201: PostPhotoSerializer(many=True)})
    @action(detail=True, methods=['post'])
    def photos(self, request, pk=None):
        post = self.get_object()
        mark_audit_object(request, 'post', post.pk)
        self._check_editable(post)
        serializer = PhotoUploadSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        photos = services.add_post_photos(post, serializer.validated_data['files'], user=request.user)
        return Response(PostPhotoSerializer(photos, many=True, context=self.get_serializer_context()).data,
                        status=status.HTTP_201_CREATED)

    @extend_schema(tags=[BLOG_TAG], summary='Xoá một ảnh phụ', request=None, responses={204: None})
    @action(detail=True, methods=['delete'], url_path=r'photos/(?P<photo_id>\d+)', url_name='photo-detail')
    def delete_photo(self, request, pk=None, photo_id=None):
        post = self.get_object()
        mark_audit_object(request, 'post_photo', photo_id)
        self._check_editable(post)
        photo = get_object_or_404(PostPhoto, pk=photo_id, post=post)
        photo.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)

    # ------------------------------------------------------------------ xuất bản
    @extend_schema(tags=[BLOG_TAG], summary='Xuất bản / hẹn giờ (cần publish_post)', request=PublishSerializer,
                   responses=PostDetailSerializer)
    @action(detail=True, methods=['post'])
    def publish(self, request, pk=None):
        post = self.get_object()
        mark_audit_object(request, 'post', post.pk)
        serializer = PublishSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        if not post.subject_id:
            raise ValidationError('Bài chưa có chủ đề nên không có trang công khai; đặt subject_id trước.')
        published_at = serializer.validated_data.get('published_at')
        if published_at is not None and timezone.is_aware(published_at):
            published_at = timezone.make_naive(published_at)
        services.publish_post(post, published_at)
        return self._detail(post)

    @extend_schema(tags=[BLOG_TAG], summary='Chuyển về nháp (cần publish_post)', request=None,
                   responses=PostDetailSerializer)
    @action(detail=True, methods=['post'])
    def unpublish(self, request, pk=None):
        post = self.get_object()
        mark_audit_object(request, 'post', post.pk)
        services.unpublish_post(post)
        return self._detail(post)


class MediaUploadView(APIView):
    """Upload ảnh dùng trong thân bài. Chèn ``url`` trả về vào ``<img src="...">`` của content_html.

    Ảnh được nén (WebP, tối đa 1200px) và lưu dưới MEDIA_URL, nên khi gỡ khỏi nội dung bài viết thì
    PostContent.save() tự xoá file.
    """
    permission_classes = [*BASE_PERMISSIONS, HasAnyPermission]
    any_of_perms = ['App_Post.change_post', 'App_Post.change_postcontent']
    throttle_classes = [ApiUserRateThrottle, ApiUploadRateThrottle]

    @extend_schema(tags=['Media'], summary='Upload ảnh cho thân bài', request=MediaUploadSerializer,
                   responses={201: MediaSerializer})
    def post(self, request):
        serializer = MediaUploadSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        compressed = compress_image(serializer.validated_data['image'])
        name = default_storage.save(f'{request.user.id}/django_ckeditor_5/api-{uuid.uuid4().hex[:16]}.webp', compressed)
        with default_storage.open(name) as fh, Image.open(fh) as img:
            width, height = img.size
        url = default_storage.url(name)
        mark_audit_object(request, 'media', os.path.basename(name))
        return Response(
            {'url': url, 'absolute_url': request.build_absolute_uri(url), 'width': width, 'height': height},
            status=status.HTTP_201_CREATED,
        )
