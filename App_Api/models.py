from django.conf import settings
from django.db import models


class ApiAuditLog(models.Model):
    """Nhật ký mọi request ghi (POST/PUT/PATCH/DELETE) dưới /api/: agent nào, làm gì, kết quả ra sao.

    Ghi bởi App_Api.middleware.ApiAuditMiddleware. Lưu cả username dạng chữ để nhật ký còn đọc được
    khi user agent bị xoá (vd. lệnh reset_demo xoá mọi tài khoản không phải superuser).
    """
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name='api_audit_logs',
    )
    username = models.CharField(max_length=150, blank=True, default='')
    method = models.CharField(max_length=10)
    path = models.CharField(max_length=500)
    object_type = models.CharField(max_length=100, blank=True, default='')
    object_id = models.CharField(max_length=64, blank=True, default='')
    status_code = models.PositiveSmallIntegerField()
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ('-created_at', '-id')
        verbose_name = 'Nhật ký API'
        verbose_name_plural = 'Nhật ký API'

    def __str__(self):
        return f'{self.created_at:%Y-%m-%d %H:%M} {self.username or "-"} {self.method} {self.path} {self.status_code}'
