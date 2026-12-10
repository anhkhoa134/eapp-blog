from drf_spectacular.utils import extend_schema
from drf_spectacular.views import SpectacularSwaggerView
from rest_framework.response import Response
from rest_framework.views import APIView

from App_Api.access import can_publish_post, is_api_manager
from App_Api.serializers import MeSerializer


class MeView(APIView):
    """Kiểm tra token: trả về tài khoản đang gọi API và các quyền của nó."""

    @extend_schema(responses=MeSerializer, tags=['Tài khoản'])
    def get(self, request):
        user = request.user
        data = {
            'id': user.pk,
            'username': user.get_username(),
            'is_manager': is_api_manager(user),
            'groups': sorted(user.groups.values_list('name', flat=True)),
            'permissions': sorted(user.get_all_permissions()),
            'can_publish_post': can_publish_post(user),
        }
        return Response(MeSerializer(data).data)


# Swagger UI và schema mở công khai để agent đọc được trước khi có token (10/12/2026). Chỉ lộ danh sách
# endpoint; gọi API vẫn cần token và quyền như cũ.
docs_view = SpectacularSwaggerView.as_view(url_name='api:schema')
