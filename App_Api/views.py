from django.contrib.auth.decorators import login_required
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


# Swagger UI chỉ cho người đã đăng nhập: chưa đăng nhập thì chuyển tới trang đăng nhập thay vì trả JSON 401.
docs_view = login_required(SpectacularSwaggerView.as_view(url_name='api:schema'))
