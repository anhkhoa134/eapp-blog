from django.db import models


class QuanlyMenuConfig(models.Model):
    """Cấu hình thành phần hiển thị ở sidebar trang quản lý (singleton, chỉnh trong Django admin)."""

    # Nhóm kinh doanh
    show_dashboard = models.BooleanField(default=True, verbose_name='Dashboard')
    show_customer = models.BooleanField(default=True, verbose_name='Khách Hàng')

    # Nhóm nội dung
    show_post = models.BooleanField(default=True, verbose_name='Bài Viết')
    show_subject = models.BooleanField(default=True, verbose_name='Chủ Đề')
    show_comment = models.BooleanField(default=True, verbose_name='Bình Luận')

    # Nhóm hệ thống
    show_contact = models.BooleanField(default=True, verbose_name='Liên Hệ')
    show_email = models.BooleanField(default=True, verbose_name='Email')
    show_pageview = models.BooleanField(default=True, verbose_name='Truy Cập')
    show_api = models.BooleanField(default=True, verbose_name='Agent / API')

    # (mã trang, nhãn hiển thị, cờ ẩn/hiện tương ứng, tên url)
    PAGE_REGISTRY = [
        ('dashboard', 'Dashboard', 'show_dashboard', 'quanly:dashboard'),
        ('customer', 'Khách Hàng', 'show_customer', 'quanly:customer_view'),
        ('post', 'Bài Viết', 'show_post', 'quanly:post_view'),
        ('subject', 'Chủ Đề', 'show_subject', 'quanly:subject_view'),
        ('comment', 'Bình Luận', 'show_comment', 'quanly:comment_view'),
        ('contact', 'Liên Hệ', 'show_contact', 'quanly:contact_view'),
        ('email', 'Email', 'show_email', 'quanly:email_view'),
        ('pageview', 'Truy Cập', 'show_pageview', 'quanly:view_view'),
        ('api', 'Agent / API', 'show_api', 'quanly:agent_view'),
    ]

    default_page = models.CharField(
        max_length=20,
        choices=[(code, label) for code, label, _, _ in PAGE_REGISTRY],
        default='dashboard',
        verbose_name='Trang mặc định',
        help_text='Trang sẽ mở khi truy cập /quanly/. Nếu ẩn menu Dashboard, hãy chọn trang khác.',
    )

    class Meta:
        verbose_name = 'Cấu hình menu quản lý'
        verbose_name_plural = 'Cấu hình menu quản lý'

    def __str__(self):
        return 'Cấu hình menu trang quản lý'

    @property
    def default_page_url_name(self):
        for code, _, _, url_name in self.PAGE_REGISTRY:
            if code == self.default_page:
                return url_name
        return 'quanly:dashboard'

    def is_page_visible(self, code):
        for page_code, _, show_field, _ in self.PAGE_REGISTRY:
            if page_code == code:
                return getattr(self, show_field)
        return True

    def save(self, *args, **kwargs):
        self.pk = 1  # luôn ghi đè bản ghi duy nhất
        super().save(*args, **kwargs)

    @classmethod
    def load(cls):
        obj, _ = cls.objects.get_or_create(pk=1)
        return obj

    # Các cờ gộp nhóm để template quyết định hiển thị <hr> phân cách
    @property
    def any_business(self):
        return self.show_customer

    @property
    def any_content(self):
        return (
            self.show_post or self.show_subject or self.show_comment
            or self.show_contact or self.show_email
        )

    @property
    def any_system_menu(self):
        return True

    @property
    def any_system(self):
        return self.show_contact or self.show_email or self.show_pageview

    @property
    def any_above_content(self):
        return self.show_dashboard or self.any_business

    @property
    def any_above_system(self):
        return self.any_above_content or self.any_content

