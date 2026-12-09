from rest_framework.throttling import UserRateThrottle

from App_Core.middleware import client_ip


class ApiUserRateThrottle(UserRateThrottle):
    """120 request/phút cho mỗi user (đổi bằng biến môi trường API_THROTTLE_USER).

    Đếm theo user id; chỉ khi chưa xác thực mới đếm theo IP. DRF mặc định ghép cả X-Forwarded-For do khách tự
    khai nên dùng cách lấy IP thật của site (X-Real-IP do proxy ghi đè), giống App_Core.middleware.
    """

    def get_ident(self, request):
        return client_ip(request) or super().get_ident(request)


class ApiUploadRateThrottle(ApiUserRateThrottle):
    """Giới hạn riêng cho upload ảnh (mặc định 30/phút, biến môi trường API_THROTTLE_UPLOAD)."""
    scope = 'upload'
