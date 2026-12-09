from django.db import models


class Contact(models.Model):
    name = models.CharField(max_length=100, null=True, blank=True)
    phone = models.CharField(max_length=15, null=True, blank=True)
    email = models.EmailField(null=True, blank=True)
    message = models.TextField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    is_read = models.BooleanField(default=False)



class PageView(models.Model):
    path = models.CharField(max_length=255, unique=True)  # Lưu URL của trang
    view_count = models.PositiveIntegerField(default=0)  # Lưu số lần truy cập

    def __str__(self):
        return f"{self.path}: {self.view_count} lượt truy cập"


class SuspiciousAccess(models.Model):
    """Mỗi request bị chặn hoặc lượt vào trang quản trị giả. Khác PageView: đây là từng lần, không gộp theo URL."""

    REASON_PATH = 'path'
    REASON_USER_AGENT = 'user_agent'
    REASON_HONEY_ADMIN = 'honey_admin'
    REASON_CHOICES = (
        (REASON_PATH, 'Đường dẫn đáng ngờ'),
        (REASON_USER_AGENT, 'User-Agent đáng ngờ'),
        (REASON_HONEY_ADMIN, 'Trang quản trị giả'),
    )

    path = models.CharField(max_length=255)
    method = models.CharField(max_length=10, blank=True)
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    user_agent = models.TextField(blank=True)
    reason = models.CharField(max_length=20, choices=REASON_CHOICES)
    is_read = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ('-created_at',)
        indexes = [
            models.Index(fields=['-created_at']),
        ]

    def __str__(self):
        return f"{self.created_at:%Y-%m-%d %H:%M:%S} - {self.get_reason_display()} - {self.path}"


class BlockedIP(models.Model):
    """IP bị chặn. Mọi request từ IP này nhận 403, trừ /healthz/.

    Thủ công: quản trị bấm Chặn, không hết hạn. Tự động: middleware.maybe_auto_block, hết hạn sau ACCESS_AUTO_BLOCK_DAYS.
    """

    SOURCE_MANUAL = 'manual'
    SOURCE_AUTO = 'auto'
    SOURCE_CHOICES = ((SOURCE_MANUAL, 'Thủ công'), (SOURCE_AUTO, 'Tự động'))

    ip_address = models.GenericIPAddressField(unique=True)
    note = models.CharField(max_length=255, blank=True)
    source = models.CharField(max_length=10, choices=SOURCE_CHOICES, default=SOURCE_MANUAL)
    expires_at = models.DateTimeField(null=True, blank=True)  # None = không hết hạn
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ('-created_at',)

    def __str__(self):
        return self.ip_address

    @classmethod
    def active(cls):
        from django.db.models import Q
        from django.utils import timezone
        return cls.objects.filter(Q(expires_at__isnull=True) | Q(expires_at__gt=timezone.now()))


class IPStat(models.Model):
    """Gộp theo IP: số lượt trang bình thường (như PageView) và bất thường, lần đầu / lần cuối thấy. Cho modal thống kê IP."""

    ip_address = models.GenericIPAddressField(unique=True)
    normal_count = models.PositiveIntegerField(default=0)
    suspicious_count = models.PositiveIntegerField(default=0)
    first_seen = models.DateTimeField()
    last_seen = models.DateTimeField()
    last_path = models.CharField(max_length=255, blank=True)
    last_user_agent = models.CharField(max_length=500, blank=True)
    is_admin = models.BooleanField(default=False)  # IP từng mở trang Truy cập: không bao giờ tự chặn

    class Meta:
        indexes = [models.Index(fields=['last_seen'])]

    def __str__(self):
        return f"{self.ip_address}: {self.normal_count} bình thường, {self.suspicious_count} bất thường"

######################################## Cấu hình trang quản lý ########################################
