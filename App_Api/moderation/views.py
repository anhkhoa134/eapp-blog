"""Bình luận bài viết cho agent kiểm duyệt (group api_moderator).

Không có DELETE: agent chỉ đọc, đánh dấu đã đọc và trả lời.
"""
from django.db import transaction
from django.db.models import Prefetch
from django_filters.rest_framework import DjangoFilterBackend
from drf_spectacular.utils import extend_schema, extend_schema_view
from rest_framework import mixins, status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import BasePermission, IsAuthenticated
from rest_framework.response import Response

from App_Api.access import user_has_api_perm
from App_Api.moderation.filters import CommentFilter
from App_Api.moderation.serializers import (
    CommentSerializer, CommentUpdateSerializer, ReplyCreateSerializer, ReplySerializer,
)
from App_Api.permissions import ApiModelPermissions
from App_Post.models import Comment, Reply

COMMENT_TAG = 'Bình luận'


def require_perms(*perms):
    """Permission class đòi đủ các quyền Django ``perms`` (quanly luôn qua), dùng cho action không khớp
    quy tắc method -> add/change/view của ApiModelPermissions (vd. POST trả lời cần add_reply, không phải add_comment)."""

    class RequirePerms(BasePermission):
        message = f"Cần quyền: {', '.join(perms)}."

        def has_permission(self, request, view):
            return all(user_has_api_perm(request.user, perm) for perm in perms)

    return RequirePerms


def set_audit(request, object_type, object_id):
    """Ghi loại/ID đối tượng cho ApiAuditMiddleware.

    Phải gán lên HttpRequest gốc (``request._request``): middleware nhận HttpRequest, còn gán lên Request của DRF
    chỉ nằm trên object bọc ngoài.
    """
    http_request = getattr(request, '_request', request)
    http_request.api_audit_object_type = object_type
    http_request.api_audit_object_id = object_id


def moderation_permissions(view, model_permission):
    """IsAuthenticated + quyền theo model.

    Method view không hỗ trợ (DELETE, PUT…) chỉ cần đăng nhập để trả 405 thay vì 403 do thiếu quyền delete_*.
    """
    base = [IsAuthenticated()]
    if not hasattr(view, view.request.method.lower()):
        return base
    return base + [model_permission]


@extend_schema_view(
    list=extend_schema(tags=[COMMENT_TAG], summary='Danh sách bình luận (mới nhất trước)'),
    retrieve=extend_schema(tags=[COMMENT_TAG], summary='Chi tiết bình luận'),
    partial_update=extend_schema(
        tags=[COMMENT_TAG], summary='Đánh dấu đã đọc / chưa đọc',
        request=CommentUpdateSerializer, responses=CommentSerializer,
    ),
)
class CommentViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, mixins.UpdateModelMixin,
                     viewsets.GenericViewSet):
    """Bình luận của khách dưới bài viết. Cần quyền App_Post.view_comment (đọc), change_comment (PATCH),
    add_reply (trả lời)."""
    http_method_names = ['get', 'patch', 'post', 'head', 'options']
    queryset = Comment.objects.all()
    serializer_class = CommentSerializer
    filter_backends = [DjangoFilterBackend]
    filterset_class = CommentFilter

    def get_queryset(self):
        return (
            Comment.objects
            .select_related('post__subject', 'user')
            .prefetch_related(Prefetch('replies', queryset=Reply.objects.select_related('user').order_by('id')))
            .order_by('-created_at', '-id')
        )

    def get_permissions(self):
        if self.action == 'replies':
            return moderation_permissions(self, require_perms('App_Post.view_comment', 'App_Post.add_reply')())
        return moderation_permissions(self, ApiModelPermissions())

    def get_serializer_class(self):
        if self.action == 'partial_update':
            return CommentUpdateSerializer
        return super().get_serializer_class()

    def partial_update(self, request, *args, **kwargs):
        comment = self.get_object()
        serializer = CommentUpdateSerializer(comment, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        set_audit(request, 'comment', comment.pk)
        return Response(self._detail(comment.pk))

    @extend_schema(
        tags=[COMMENT_TAG], summary='Trả lời bình luận',
        description='Tạo Reply với user là tài khoản đang gọi API và đánh dấu bình luận đã đọc. '
                    'Nội dung là văn bản thuần: HTML bị loại.',
        request=ReplyCreateSerializer, responses={201: ReplySerializer},
    )
    @action(detail=True, methods=['post'])
    def replies(self, request, pk=None):
        comment = self.get_object()
        serializer = ReplyCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        with transaction.atomic():
            reply = Reply.objects.create(comment=comment, user=request.user, content=serializer.validated_data['content'])
            if not comment.is_read:
                Comment.objects.filter(pk=comment.pk).update(is_read=True)
        set_audit(request, 'reply', reply.pk)
        return Response(ReplySerializer(reply, context=self.get_serializer_context()).data,
                        status=status.HTTP_201_CREATED)

    def _detail(self, pk):
        return CommentSerializer(self.get_queryset().get(pk=pk), context=self.get_serializer_context()).data
