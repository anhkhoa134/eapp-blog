from django.contrib import admin

from .models import ApiAuditLog


@admin.register(ApiAuditLog)
class ApiAuditLogAdmin(admin.ModelAdmin):
    """Chỉ đọc: nhật ký không được sửa/xoá tay."""
    list_display = ('created_at', 'username', 'method', 'path', 'object_type', 'object_id', 'status_code', 'ip_address')
    list_filter = ('method', 'status_code', 'object_type', 'created_at')
    search_fields = ('username', 'path', 'object_id', 'ip_address')
    date_hierarchy = 'created_at'

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
