from django.urls import path
from django.views.generic import RedirectView

from . import agent_views, views

app_name = 'quanly'

urlpatterns = [
   path('quanly/', RedirectView.as_view(pattern_name='quanly:post_view', permanent=False), name='legacy_dashboard_redirect'),
   path('quanly/<path:remaining>', RedirectView.as_view(url='/quan-ly/%(remaining)s', permanent=False, query_string=True), name='legacy_quanly_redirect'),

   path('quan-ly/', RedirectView.as_view(pattern_name='quanly:post_view', permanent=False), name='dashboard'),
   path('quan-ly/thong-tin-tai-khoan/', views.profile_quanly, name='profile_quanly'),

   ############# Customer, Comment #############
   path('quan-ly/khach-hang/', views.customer_view, name='customer_view'),
   path('quan-ly/khach-hang/danh-sach/', views.customer_list, name='customer_list'),

   path('quan-ly/binh-luan/', views.comment_view, name='comment_view'),
   path('quan-ly/binh-luan/danh-sach/', views.comment_list, name='comment_list'),
   path('quan-ly/binh-luan/xoa/<int:id>/', views.delete_comment, name='delete_comment'),

   ############# Post, Subject #############
   path('quan-ly/bai-viet/', views.post_view, name='post_view'),
   path('quan-ly/bai-viet/danh-sach/', views.post_list, name='post_list'),
   path('quan-ly/bai-viet/them/', views.add_post, name='add_post'),
   path('quan-ly/bai-viet/xoa/<int:id>/', views.delete_post, name='delete_post'),
   path('quan-ly/bai-viet/sua/<int:id>/', views.edit_post, name='edit_post'),
   path('quan-ly/bai-viet/noi-dung/sua/<int:id>/', views.edit_content, name='edit_content'),

   path('quan-ly/chu-de/', views.subject_view, name='subject_view'),
   path('quan-ly/chu-de/danh-sach/', views.subject_list, name='subject_list'),
   path('quan-ly/chu-de/them/', views.add_subject, name='add_subject'),
   path('quan-ly/chu-de/xoa/<int:id>/', views.delete_subject, name='delete_subject'),
   path('quan-ly/chu-de/sua/<int:id>/', views.edit_subject, name='edit_subject'),

   path('quan-ly/chu-de-phu/', views.subsubject_view, name='subsubject_view'),
   path('quan-ly/chu-de-phu/danh-sach/', views.subsubject_list, name='subsubject_list'),
   path('quan-ly/chu-de-phu/them/', views.add_subsubject, name='add_subsubject'),
   path('quan-ly/chu-de-phu/xoa/<int:id>/', views.delete_subsubject, name='delete_subsubject'),
   path('quan-ly/chu-de-phu/sua/<int:id>/', views.edit_subsubject, name='edit_subsubject'),

   path('htmx/lay-chu-de-phu/', views.get_subsubjects, name='get_subsubjects'),

   ############# Contact #############
   path('quan-ly/lien-he/', views.contact_view, name='contact_view'),
   path('quan-ly/lien-he/badge/', views.contact_badge, name='contact_badge'),
   path('quan-ly/lien-he/danh-sach/', views.contact_list, name='contact_list'),
   path('quan-ly/lien-he/xoa/<int:id>/', views.delete_contact, name='delete_contact'),
   path('quan-ly/lien-he/xoa-hang-loat/', views.bulk_delete_contacts, name='bulk_delete_contacts'),

   ############# Email #############
   path('quan-ly/email/', views.email_view, name='email_view'),
   path('quan-ly/email/danh-sach/', views.email_list, name='email_list'),
   path('quan-ly/email/gui-marketing/', views.send_marketing_email, name='send_marketing_email'),

   ############# Agent / API #############
   path('quan-ly/agent-api/', agent_views.agent_view, name='agent_view'),
   path('quan-ly/agent-api/agent/', agent_views.agent_list, name='agent_list'),
   path('quan-ly/agent-api/agent/them/', agent_views.agent_create, name='agent_create'),
   path('quan-ly/agent-api/agent/<int:id>/quyen/', agent_views.agent_edit, name='agent_edit'),
   path('quan-ly/agent-api/agent/<int:id>/<slug:action>/', agent_views.agent_action, name='agent_action'),
   path('quan-ly/agent-api/cho-duyet/', agent_views.agent_pending_list, name='agent_pending_list'),
   path('quan-ly/agent-api/xuat-ban/<slug:kind>/<int:id>/', agent_views.agent_publish, name='agent_publish'),
   path('quan-ly/agent-api/nhat-ky/', agent_views.agent_log_list, name='agent_log_list'),

   ############# View #############
   path('quan-ly/truy-cap/', views.view_view, name='view_view'),
   path('quan-ly/truy-cap/danh-sach/', views.view_list, name='view_list'),
   path('quan-ly/truy-cap/chan-ip/nhap/', views.block_ip_form, name='block_ip_form'),
   path('quan-ly/truy-cap/chan-ip/', views.block_ip, name='block_ip'),
   path('quan-ly/truy-cap/bo-chan-ip/', views.unblock_ip, name='unblock_ip'),
   path('quan-ly/truy-cap/bo-chan-ip/nhap/', views.unblock_ip_form, name='unblock_ip_form'),
   path('quan-ly/truy-cap/ip/', views.ip_detail, name='ip_detail'),
]
