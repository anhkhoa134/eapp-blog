from django.urls import path
from rest_framework.routers import SimpleRouter

from . import views

# Không đặt app_name: tên URL nằm trong namespace 'api' của App_Api/urls.py (vd. api:post-list)
router = SimpleRouter()
router.register('subjects', views.SubjectViewSet, basename='subject')
router.register('posts', views.PostViewSet, basename='post')

urlpatterns = [
    path('media/', views.MediaUploadView.as_view(), name='media'),
    *router.urls,
]
