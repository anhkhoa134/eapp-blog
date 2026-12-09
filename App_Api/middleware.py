import logging

from App_Core.middleware import client_ip

logger = logging.getLogger(__name__)

API_PREFIX = '/api/'
WRITE_METHODS = frozenset({'POST', 'PUT', 'PATCH', 'DELETE'})


class ApiAuditMiddleware:
    """Ghi ApiAuditLog cho mọi request ghi (POST/PUT/PATCH/DELETE) dưới /api/, kể cả request bị từ chối.

    User lấy sau khi view chạy: DRF gán user của token vào request gốc khi xác thực.
    View có thể đặt request.api_audit_object_type / request.api_audit_object_id (vd. trong perform_create);
    nếu không, lấy từ tên URL, tham số pk/id của URL hoặc trường "id" trong response.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        if request.method in WRITE_METHODS and request.path.startswith(API_PREFIX):
            try:
                self._record(request, response)
            except Exception:
                # Nhật ký không được làm hỏng request của agent
                logger.exception('Không ghi được ApiAuditLog cho %s %s', request.method, request.path)
        return response

    def _record(self, request, response):
        from App_Api.models import ApiAuditLog

        user = getattr(request, 'user', None)
        if not (user and user.is_authenticated):
            user = None
        match = getattr(request, 'resolver_match', None)
        object_type = getattr(request, 'api_audit_object_type', '') or (match.url_name if match else '') or ''
        object_id = getattr(request, 'api_audit_object_id', '')
        if not object_id and match:
            object_id = match.kwargs.get('pk') or match.kwargs.get('id') or ''
        if not object_id:
            data = getattr(response, 'data', None)
            if isinstance(data, dict) and data.get('id') is not None:
                object_id = data['id']
        ApiAuditLog.objects.create(
            user=user,
            username=user.get_username() if user else '',
            method=request.method,
            path=request.get_full_path()[:500],
            object_type=str(object_type)[:100],
            object_id=str(object_id)[:64],
            status_code=response.status_code,
            ip_address=client_ip(request) or None,
        )
