from django.urls import include, path
from drf_spectacular.views import SpectacularAPIView

from . import views

app_name = 'api'

urlpatterns = [
    path('me/', views.MeView.as_view(), name='me'),
    path('schema/', SpectacularAPIView.as_view(), name='schema'),
    path('docs/', views.docs_view, name='docs'),
    path('', include('App_Api.blog.urls')),
    path('', include('App_Api.moderation.urls')),
]
