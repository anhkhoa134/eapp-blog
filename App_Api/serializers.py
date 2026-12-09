from rest_framework import serializers


class MeSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    username = serializers.CharField()
    is_manager = serializers.BooleanField(help_text='Tài khoản quản lý (quanly): có mọi quyền API.')
    groups = serializers.ListField(child=serializers.CharField())
    permissions = serializers.ListField(
        child=serializers.CharField(),
        help_text='Quyền Django dạng "app_label.codename" (từ group và cấp trực tiếp).',
    )
    can_publish_post = serializers.BooleanField()
