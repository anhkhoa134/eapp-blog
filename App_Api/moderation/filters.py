from django import forms
from django.db.models import Exists, OuterRef
from django.utils import timezone
from django_filters import rest_framework as filters
from django_filters.filters import BooleanFilter as BaseBooleanFilter
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema_field

from App_Post.models import Comment, Reply


class StrictBooleanField(forms.NullBooleanField):
    """true/false (hoặc 1/0); giá trị khác báo lỗi 400 thay vì bị bỏ qua (BooleanWidget mặc định trả None)."""
    widget = forms.TextInput
    TRUE_VALUES = {'true', '1'}
    FALSE_VALUES = {'false', '0'}

    def to_python(self, value):
        if value in (None, ''):
            return None
        text = str(value).strip().lower()
        if text in self.TRUE_VALUES:
            return True
        if text in self.FALSE_VALUES:
            return False
        raise forms.ValidationError('Dùng true hoặc false.', code='invalid')

    def validate(self, value):
        pass


class StrictBooleanFilter(BaseBooleanFilter):
    field_class = StrictBooleanField


@extend_schema_field(OpenApiTypes.INT)
class IdFilter(filters.NumberFilter):
    """ID đối tượng (schema OpenAPI ghi integer thay vì number)."""


class LocalIsoDateTimeFilter(filters.IsoDateTimeFilter):
    """ISO 8601, lọc ``created_at > giá trị``.

    Site chạy USE_TZ=False (giờ Asia/Ho_Chi_Minh lưu dạng naive): giá trị có múi giờ (``...Z``, ``+07:00``) được đổi
    sang giờ địa phương rồi bỏ tzinfo; giá trị không có múi giờ coi là giờ địa phương.
    """

    def filter(self, qs, value):
        if value is not None and timezone.is_aware(value):
            value = timezone.make_naive(value, timezone.get_default_timezone())
        return super().filter(qs, value)


class CommentFilter(filters.FilterSet):
    is_read = StrictBooleanFilter(help_text='true: đã đọc, false: chưa đọc.')
    post = IdFilter(field_name='post_id', help_text='ID bài viết.')
    created_after = LocalIsoDateTimeFilter(
        field_name='created_at', lookup_expr='gt',
        help_text='Chỉ lấy bình luận tạo SAU thời điểm này (ISO 8601, vd. 2026-12-09T08:00:00+07:00).',
    )
    has_reply = StrictBooleanFilter(method='filter_has_reply', help_text='true: đã có trả lời, false: chưa có.')

    class Meta:
        model = Comment
        fields = ['is_read', 'post', 'created_after', 'has_reply']

    def filter_has_reply(self, queryset, name, value):
        has_reply = Exists(Reply.objects.filter(comment=OuterRef('pk')))
        return queryset.filter(has_reply if value else ~has_reply)
