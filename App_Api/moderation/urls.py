from rest_framework.routers import SimpleRouter

from App_Api.moderation import views

# SimpleRouter: không sinh trang gốc API '' (DefaultRouter) để không đè URL khác.
router = SimpleRouter()
router.register('comments', views.CommentViewSet, basename='comment')

urlpatterns = router.urls
