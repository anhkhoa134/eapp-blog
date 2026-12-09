"""Trang quản lý "Agent / API": agent (user + token + quyền), mục chờ duyệt, nhật ký API.

Logic nghiệp vụ nằm ở App_Api/agents.py; ở đây chỉ đọc request, gọi service và render.
Token chỉ hiện MỘT lần ngay sau khi tạo/đổi; danh sách không bao giờ hiện lại token.
"""
import json
from datetime import timedelta

from django.core.paginator import Paginator
from django.db.models import Count, IntegerField, OuterRef, Subquery
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, render
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import gettext as _

from App_Api.access import MANAGER_USERNAME
from App_Api.agents import (
    CAPABILITIES,
    AgentError,
    agent_capabilities,
    agents_queryset,
    create_agent,
    get_agent,
    revoke_token,
    rotate_token,
    set_agent_active,
    set_agent_capabilities,
)
from App_Api.models import ApiAuditLog
from App_Core.middleware import generate_response
from App_Post.models import Post
from App_Post.services import publish_post
from App_Quanly.decorators import quanly_required
from App_Quanly.table_sort import query_params_without_page

LOG_PAGE_SIZE = 20
PENDING_SCAN_LIMIT = 2000  # số dòng nhật ký gần nhất dùng để tìm nháp do agent tạo/sửa


def _api_base_url(request):
    return request.build_absolute_uri('/api/v1')


def _token_response(request, agent, key, title):
    """Modal hiện token một lần + làm mới danh sách agent."""
    html = render_to_string('quanly/agent_token.html', {
        'agent': agent,
        'token': key,
        'title': title,
        'api_base_url': _api_base_url(request),
    }, request=request)
    response = HttpResponse(html)
    response['HX-Trigger'] = json.dumps({'listChange': None})
    return response


def _codes_from_post(request):
    return [code for code in request.POST.getlist('capabilities') if code]


# ---------------------------------------------------------------- trang chính

@quanly_required
def agent_view(request):
    return render(request, 'quanly/agent_view.html', {
        'pending_count': len(_pending_items()),
        'api_base_url': _api_base_url(request),
    })


# ---------------------------------------------------------------- agent

@quanly_required
def agent_list(request):
    week_ago = timezone.now() - timedelta(days=7)
    logs = ApiAuditLog.objects.filter(user=OuterRef('pk'))
    agents = (
        agents_queryset()
        .select_related('auth_token')
        .annotate(
            last_seen=Subquery(logs.order_by('-created_at').values('created_at')[:1]),
            calls_7d=Subquery(
                logs.filter(created_at__gte=week_ago).order_by().values('user')
                .annotate(n=Count('pk')).values('n')[:1],
                output_field=IntegerField(),
            ),
        )
        .order_by('-is_active', 'username')
    )
    rows = []
    for agent in agents:
        caps = agent_capabilities(agent)
        rows.append({
            'agent': agent,
            'capabilities': [c for c in CAPABILITIES if caps[c.code]],
            'token': getattr(agent, 'auth_token', None),
        })
    return render(request, 'quanly/agent_list.html', {
        'rows': rows,
    })


@quanly_required
def agent_create(request):
    if request.method == 'POST':
        codes = _codes_from_post(request)
        try:
            agent, key = create_agent(request.POST.get('username'), codes)
        except AgentError as exc:
            return render(request, 'quanly/agent_form.html', {
                'capabilities': CAPABILITIES,
                'selected': set(codes),
                'username': request.POST.get('username', ''),
                'error': str(exc),
            })
        return _token_response(request, agent, key, _("Đã tạo agent %(name)s") % {'name': agent.username})

    return render(request, 'quanly/agent_form.html', {
        'capabilities': CAPABILITIES,
        'selected': {'blog'},
    })


def _agent_or_404(pk):
    try:
        return get_agent(pk)
    except AgentError:
        raise Http404("Không tìm thấy agent.")


@quanly_required
def agent_edit(request, id):
    agent = _agent_or_404(id)
    if request.method == 'POST':
        try:
            set_agent_capabilities(agent, _codes_from_post(request))
        except AgentError as exc:
            return generate_response(str(exc), type='bg-danger')
        return generate_response(_("Đã cập nhật quyền của %(name)s.") % {'name': agent.username})

    caps = agent_capabilities(agent)
    return render(request, 'quanly/agent_form.html', {
        'agent': agent,
        'capabilities': CAPABILITIES,
        'selected': {code for code, on in caps.items() if on},
    })


# (tiêu đề modal, nội dung xác nhận, nhãn nút, class nút)
AGENT_ACTIONS = {
    'rotate': ("Cấp token mới", "Token cũ (nếu có) ngừng hoạt động ngay. Nhớ cập nhật token mới cho agent.",
               "Cấp token mới", 'btn-primary'),
    'revoke': ("Thu hồi token", "Agent sẽ không gọi API được nữa cho tới khi được cấp token mới.",
               "Thu hồi", 'btn-danger'),
    'deactivate': ("Khoá agent", "Agent bị khoá không gọi API được, kể cả khi còn token. Quyền và nhật ký được giữ.",
                   "Khoá", 'btn-danger'),
    'activate': ("Mở khoá agent", "Agent gọi API lại được bằng token hiện có.", "Mở khoá", 'btn-success'),
}


@quanly_required
def agent_action(request, id, action):
    agent = _agent_or_404(id)
    if action not in AGENT_ACTIONS:
        raise Http404()

    if request.method == 'POST':
        name = agent.username
        if action == 'rotate':
            key = rotate_token(agent)
            return _token_response(request, agent, key, _("Token mới cho %(name)s") % {'name': name})
        if action == 'revoke':
            revoked = revoke_token(agent)
            message = _("Đã thu hồi token của %(name)s.") if revoked else _("%(name)s không có token.")
            return generate_response(message % {'name': name})
        set_agent_active(agent, action == 'activate')
        message = _("Đã mở khoá %(name)s.") if action == 'activate' else _("Đã khoá %(name)s.")
        return generate_response(message % {'name': name})

    title, body, button, button_class = AGENT_ACTIONS[action]
    return render(request, 'quanly/agent_confirm.html', {
        'title': title,
        'subject': agent.username,
        'body': body,
        'button': button,
        'button_class': button_class,
        'action_url': request.path,
    })


# ---------------------------------------------------------------- chờ duyệt

def _pending_items():
    """Bài viết đang NHÁP mà agent đã tạo hoặc sửa qua API (mới nhất trước).

    Lấy từ nhật ký API: mỗi bài giữ lần ghi thành công gần nhất (ai, lúc nào).
    """
    logs = (
        ApiAuditLog.objects
        .filter(object_type='post', status_code__gte=200, status_code__lt=300)
        .exclude(username=MANAGER_USERNAME)
        .order_by('-created_at', '-id')
        .values_list('object_id', 'username', 'created_at')[:PENDING_SCAN_LIMIT]
    )
    latest = {}
    for object_id, username, created_at in logs:
        if str(object_id).isdigit():
            latest.setdefault(int(object_id), (username, created_at))

    items = []
    for post in Post.objects.filter(pk__in=latest, status=Post.Status.DRAFT).select_related('subject'):
        username, touched_at = latest[post.pk]
        items.append({
            'kind': 'post',
            'obj': post,
            'title': post.title,
            'group': post.subject.title if post.subject_id else '',
            'agent': username,
            'touched_at': touched_at,
            'preview_url': post.get_absolute_url(),
        })
    items.sort(key=lambda item: item['touched_at'], reverse=True)
    return items


@quanly_required
def agent_pending_list(request):
    return render(request, 'quanly/agent_pending_list.html', {
        'items': _pending_items(),
    })


@quanly_required
def agent_publish(request, kind, id):
    if kind != 'post':
        raise Http404()
    post = get_object_or_404(Post, pk=id)

    if request.method == 'POST':
        publish_post(post)
        return generate_response(_("Đã xuất bản: %(name)s") % {'name': post.title})

    return render(request, 'quanly/agent_confirm.html', {
        'title': _("Xuất bản"),
        'subject': post.title,
        'body': "Bài viết sẽ hiện công khai ngay (nếu ngày đăng ở tương lai thì hiện khi tới giờ).",
        'button': _("Xuất bản"),
        'button_class': 'btn-success',
        'action_url': request.path,
        'preview_url': post.get_absolute_url(),
    })


# ---------------------------------------------------------------- nhật ký

@quanly_required
def agent_log_list(request):
    logs = ApiAuditLog.objects.all()
    agent = request.GET.get('agent', '').strip()
    object_type = request.GET.get('object_type', '').strip()
    errors_only = request.GET.get('errors') == '1'
    if agent:
        logs = logs.filter(username=agent)
    if object_type:
        logs = logs.filter(object_type=object_type)
    if errors_only:
        logs = logs.filter(status_code__gte=400)

    paginator = Paginator(logs.order_by('-created_at', '-id'), LOG_PAGE_SIZE)
    page_obj = paginator.get_page(request.GET.get('page'))

    # Liên kết tới bài viết còn tồn tại trên trang hiện tại
    post_ids = {int(log.object_id) for log in page_obj if log.object_type == 'post' and str(log.object_id).isdigit()}
    links = {
        ('post', str(post.pk)): (post.title, post.get_absolute_url())
        for post in Post.objects.filter(pk__in=post_ids)
    }
    for log in page_obj:
        log.link = links.get((log.object_type, str(log.object_id)))

    return render(request, 'quanly/agent_log_list.html', {
        'page_obj': page_obj,
        'elided_page_range': paginator.get_elided_page_range(number=page_obj.number, on_each_side=2, on_ends=1),
        'filtered_query_params': query_params_without_page(request),
        'URL_name': reverse('quanly:agent_log_list'),
        'target_container_id': '#agent-log-container',
        'agents': ApiAuditLog.objects.exclude(username='').order_by('username')
                  .values_list('username', flat=True).distinct(),
        'object_types': ApiAuditLog.objects.exclude(object_type='').order_by('object_type')
                        .values_list('object_type', flat=True).distinct(),
        'filters': {'agent': agent, 'object_type': object_type, 'errors': errors_only},
    })

