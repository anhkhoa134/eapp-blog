from django import forms
import django_filters
from django.db.models import Q
from django.utils import timezone

from App_Core.publishing import PublishStatus
from .models import Post, Subject, SubSubject

POST_STATUS_FILTER_CHOICES = [
    ('draft', 'Nháp'),
    ('scheduled', 'Hẹn giờ'),
    ('live', 'Đã đăng'),
]


class PostFilter(django_filters.FilterSet):
    keyword = django_filters.CharFilter(
        method='filter_by_keyword', label=False,
        widget=forms.TextInput(attrs={'class': 'form-control', 
                                      'placeholder': 'Tìm kiếm...'})
    )
    subject = django_filters.ModelChoiceFilter(
        field_name='subject',
        queryset=Subject.objects.all(),
        required=False,
        label='Chủ đề',
        widget=forms.Select(attrs={'class': 'form-select me-2'}),
    )
    subsubject = django_filters.ModelChoiceFilter(
        field_name='subsubject',
        queryset=SubSubject.objects.all(),
        required=False,
        label='Chủ đề con',
        widget=forms.Select(attrs={'class': 'form-select'}),
    )
    status = django_filters.ChoiceFilter(
        method='filter_by_status', choices=POST_STATUS_FILTER_CHOICES,
        label=False, empty_label='Tất cả trạng thái',
        widget=forms.Select(attrs={'class': 'form-select'}),
    )

    class Meta:
        model = Post
        fields = ['keyword', 'subject', 'subsubject', 'status']

    def filter_by_status(self, queryset, name, value):
        now = timezone.now()
        if value == 'draft':
            return queryset.exclude(status=PublishStatus.PUBLISHED)
        if value == 'scheduled':
            return queryset.filter(status=PublishStatus.PUBLISHED, published_at__gt=now)
        if value == 'live':
            return queryset.published()
        return queryset

    def filter_by_keyword(self, queryset, title, value):
        return queryset.filter(
            Q(title__icontains=value) | Q(description__icontains=value)
        )