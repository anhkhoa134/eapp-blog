from rest_framework.permissions import BasePermission, DjangoModelPermissions, IsAuthenticated

from App_Api.access import can_publish_post, is_api_manager


class ApiModelPermissions(DjangoModelPermissions):
    """Quyền theo model của Django (add/change/delete/view) qua group; quanly được mọi quyền.

    Khác DjangoModelPermissions mặc định: GET/HEAD/OPTIONS cần quyền view_<model>, để agent chỉ đọc được
    những model được cấp (vd. agent viết blog không liệt kê được sản phẩm).
    """
    perms_map = {
        **DjangoModelPermissions.perms_map,
        'GET': ['%(app_label)s.view_%(model_name)s'],
        'HEAD': ['%(app_label)s.view_%(model_name)s'],
        'OPTIONS': ['%(app_label)s.view_%(model_name)s'],
    }

    def has_permission(self, request, view):
        if is_api_manager(request.user):
            return True
        return super().has_permission(request, view)


class CanPublishPost(BasePermission):
    """Cho action publish/unpublish bài viết."""
    message = 'Cần quyền App_Post.publish_post để xuất bản bài viết.'

    def has_permission(self, request, view):
        return can_publish_post(request.user)


class ActionModelPermissions(ApiModelPermissions):
    """Như ApiModelPermissions, nhưng action tuỳ chỉnh của viewset khai báo quyền model cần có.

    View khai báo ``action_model_perms = {'content': ['change'], 'delete_photo': ['change'], ...}``:
    action có trong dict thì cần các quyền ``<app>.<perm>_<model>`` đó thay vì quyền suy ra từ method
    (vd. DELETE ảnh phụ chỉ cần change_post, không cần delete_post).
    """

    def has_permission(self, request, view):
        perms = getattr(view, 'action_model_perms', {}).get(getattr(view, 'action', None))
        if perms is None or is_api_manager(request.user):
            return super().has_permission(request, view)
        if not request.user or not request.user.is_authenticated:
            return False
        model = self._queryset(view).model
        return request.user.has_perms([
            f'{model._meta.app_label}.{perm}_{model._meta.model_name}' for perm in perms
        ])


class HasAnyPermission(BasePermission):
    """Cần ít nhất một trong ``view.any_of_perms`` (quanly luôn qua)."""

    def has_permission(self, request, view):
        user = request.user
        if is_api_manager(user):
            return True
        return bool(user and user.is_authenticated and any(user.has_perm(p) for p in view.any_of_perms))


# Mặc định của REST_FRAMEWORK; view tự khai báo permission_classes phải giữ lại class này.
BASE_PERMISSIONS = [IsAuthenticated]
