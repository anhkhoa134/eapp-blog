from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from App_Api.moderation.text import REPLY_MAX_LENGTH, html_to_plain_text
from App_Post.models import Comment, Reply


@extend_schema_field(OpenApiTypes.URI)
class AbsoluteUrlField(serializers.Field):
    """URL đầy đủ (https://domain/...) của trang công khai chứa đối tượng."""

    def __init__(self, **kwargs):
        kwargs['source'] = '*'
        kwargs['read_only'] = True
        super().__init__(**kwargs)

    def to_representation(self, obj):
        path = obj.get_absolute_url()
        request = self.context.get('request')
        return request.build_absolute_uri(path) if request else path


class UserRefSerializer(serializers.Serializer):
    id = serializers.IntegerField(read_only=True)
    username = serializers.CharField(read_only=True)


class PostRefSerializer(serializers.Serializer):
    id = serializers.IntegerField(read_only=True)
    title = serializers.CharField(read_only=True)
    url = AbsoluteUrlField()


class ReplySerializer(serializers.ModelSerializer):
    user = UserRefSerializer(read_only=True)

    class Meta:
        model = Reply
        fields = ['id', 'user', 'content', 'created_at']
        read_only_fields = fields


class CommentSerializer(serializers.ModelSerializer):
    post = PostRefSerializer(read_only=True)
    user = UserRefSerializer(read_only=True)
    replies = ReplySerializer(many=True, read_only=True)

    class Meta:
        model = Comment
        fields = ['id', 'post', 'user', 'content', 'created_at', 'is_read', 'replies']
        read_only_fields = ['id', 'post', 'user', 'content', 'created_at', 'replies']


class CommentUpdateSerializer(serializers.ModelSerializer):
    """PATCH /comments/{id}/: chỉ đổi is_read; gửi trường khác trả 400 thay vì lặng lẽ bỏ qua."""
    is_read = serializers.BooleanField(required=True)

    class Meta:
        model = Comment
        fields = ['is_read']

    def validate(self, attrs):
        extra = sorted(set(self.initial_data) - set(self.fields)) if hasattr(self.initial_data, 'keys') else []
        if extra:
            raise serializers.ValidationError({name: ['Chỉ được đổi is_read.'] for name in extra})
        if 'is_read' not in attrs:
            raise serializers.ValidationError({'is_read': ['Trường này là bắt buộc.']})
        return attrs


class PlainTextReplyField(serializers.CharField):
    """Nội dung trả lời: bỏ HTML, tối đa REPLY_MAX_LENGTH ký tự (tính sau khi bỏ HTML)."""

    def __init__(self, **kwargs):
        kwargs.setdefault('help_text', f'Văn bản thuần (HTML bị loại), tối đa {REPLY_MAX_LENGTH} ký tự.')
        super().__init__(**kwargs)

    def to_internal_value(self, data):
        raw = super().to_internal_value(data)
        text = html_to_plain_text(raw)
        if raw.strip() and not text:
            raise serializers.ValidationError('Nội dung chỉ có HTML, không còn chữ sau khi loại thẻ.')
        if len(text) > REPLY_MAX_LENGTH:
            raise serializers.ValidationError(f'Tối đa {REPLY_MAX_LENGTH} ký tự (hiện có {len(text)}).')
        return text


class ReplyCreateSerializer(serializers.Serializer):
    content = PlainTextReplyField()
