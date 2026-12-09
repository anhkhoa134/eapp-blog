import json

from django.contrib.auth.models import User
from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse
from rest_framework.authtoken.models import Token
from rest_framework.test import APIClient

from App_Api.agents import agent_capabilities, create_agent
from App_Api.models import ApiAuditLog
from App_Post.models import Post, Subject


def hx_trigger(response):
    return json.loads(response.headers.get('HX-Trigger', '{}'))


class AgentPageTests(TestCase):
    """Trang quản lý Agent / API: tạo agent, quyền, token, chờ duyệt, nhật ký."""

    def setUp(self):
        cache.clear()
        self.manager = User.objects.create_user(username='quanly', password='secret-test')
        self.client.force_login(self.manager)

    # ------------------------------------------------------------ truy cập

    def test_requires_manager(self):
        self.client.logout()
        User.objects.create_user(username='khach', password='secret-test')
        self.client.login(username='khach', password='secret-test')
        for name in ('quanly:agent_view', 'quanly:agent_list', 'quanly:agent_log_list', 'quanly:agent_pending_list'):
            response = self.client.get(reverse(name))
            self.assertEqual(response.status_code, 302, name)

    def test_page_and_sidebar(self):
        response = self.client.get(reverse('quanly:agent_view'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, reverse('quanly:agent_list'))
        self.assertContains(response, reverse('quanly:agent_pending_list'))
        self.assertContains(response, reverse('quanly:agent_log_list'))
        self.assertContains(response, f'href="{reverse("quanly:agent_view")}"')  # mục sidebar

    # ------------------------------------------------------------ tạo agent

    def test_create_agent_shows_token_once(self):
        response = self.client.post(reverse('quanly:agent_create'), {
            'username': 'Agent-Blog', 'capabilities': ['blog', 'moderate'],
        })
        self.assertEqual(response.status_code, 200)
        self.assertIn('listChange', hx_trigger(response))

        agent = User.objects.get(username='agent-blog')
        self.assertFalse(agent.has_usable_password())
        self.assertFalse(agent.is_staff)
        key = Token.objects.get(user=agent).key
        self.assertContains(response, key)
        self.assertEqual(
            sorted(agent.groups.values_list('name', flat=True)), ['api_blog_writer', 'api_moderator'],
        )

        listing = self.client.get(reverse('quanly:agent_list'))
        self.assertContains(listing, 'agent-blog')
        self.assertNotContains(listing, key)  # danh sách không bao giờ hiện lại token

        # Token dùng được với API
        api = APIClient()
        api.credentials(HTTP_AUTHORIZATION=f'Token {key}')
        self.assertEqual(api.get('/api/v1/me/').status_code, 200)

    def test_create_agent_rejects_bad_names(self):
        User.objects.create_user(username='khach', password='x')
        for username in ('quanly', 'khach', 'ab', 'tên có dấu', ''):
            response = self.client.post(reverse('quanly:agent_create'), {'username': username, 'capabilities': ['blog']})
            self.assertEqual(response.status_code, 200, username)
            self.assertContains(response, 'alert-danger', msg_prefix=username)
        self.assertFalse(Token.objects.exists())

    def test_list_excludes_manager_and_staff(self):
        create_agent('agent-mod', ['moderate'])
        staff = User.objects.create_user(username='nhanvien', password='x', is_staff=True)
        Token.objects.create(user=staff)
        Token.objects.create(user=self.manager)
        response = self.client.get(reverse('quanly:agent_list'))
        self.assertContains(response, 'agent-mod')
        self.assertNotContains(response, 'nhanvien')
        self.assertNotContains(response, 'id="agent-%d"' % self.manager.id)

    # ------------------------------------------------------------ quyền, token, khoá

    def test_edit_capabilities(self):
        agent, _key = create_agent('agent-blog', ['blog'])
        response = self.client.post(reverse('quanly:agent_edit', args=[agent.id]), {
            'capabilities': ['moderate', 'publish_post'],
        })
        self.assertEqual(response.status_code, 204)
        agent = User.objects.get(pk=agent.pk)
        caps = agent_capabilities(agent)
        self.assertEqual({k for k, v in caps.items() if v}, {'moderate', 'publish_post'})
        self.assertTrue(agent.has_perm('App_Post.publish_post'))
        self.assertFalse(agent.has_perm('App_Post.add_post'))

    def test_rotate_revoke_and_lock(self):
        agent, old_key = create_agent('agent-blog', ['blog'])
        api = APIClient()

        response = self.client.post(reverse('quanly:agent_action', args=[agent.id, 'rotate']))
        new_key = Token.objects.get(user=agent).key
        self.assertNotEqual(new_key, old_key)
        self.assertContains(response, new_key)
        api.credentials(HTTP_AUTHORIZATION=f'Token {old_key}')
        self.assertEqual(api.get('/api/v1/me/').status_code, 401)
        api.credentials(HTTP_AUTHORIZATION=f'Token {new_key}')
        self.assertEqual(api.get('/api/v1/me/').status_code, 200)

        self.client.post(reverse('quanly:agent_action', args=[agent.id, 'deactivate']))
        self.assertFalse(User.objects.get(pk=agent.pk).is_active)
        self.assertEqual(api.get('/api/v1/me/').status_code, 401)
        self.client.post(reverse('quanly:agent_action', args=[agent.id, 'activate']))
        self.assertEqual(api.get('/api/v1/me/').status_code, 200)

        response = self.client.post(reverse('quanly:agent_action', args=[agent.id, 'revoke']))
        self.assertEqual(response.status_code, 204)
        self.assertFalse(Token.objects.filter(user=agent).exists())
        self.assertEqual(api.get('/api/v1/me/').status_code, 401)

    def test_actions_only_for_agents(self):
        response = self.client.get(reverse('quanly:agent_action', args=[self.manager.id, 'rotate']))
        self.assertEqual(response.status_code, 404)
        agent, _ = create_agent('agent-blog', ['blog'])
        self.assertEqual(self.client.get(reverse('quanly:agent_action', args=[agent.id, 'xoa'])).status_code, 404)

    # ------------------------------------------------------------ chờ duyệt

    def test_pending_lists_agent_drafts_and_publishes(self):
        agent, key = create_agent('agent-blog', ['blog'])
        api = APIClient()
        api.credentials(HTTP_AUTHORIZATION=f'Token {key}')
        subject = Subject.objects.create(title='Tin tức')
        response = api.post('/api/v1/posts/', {'title': 'Bài của agent', 'subject_id': subject.id}, format='json')
        self.assertEqual(response.status_code, 201, response.content)
        post = Post.objects.get(pk=response.json()['id'])

        # Bài agent tạo rồi đã được xuất bản thì không còn chờ duyệt
        live = api.post('/api/v1/posts/', {'title': 'Bài đã đăng', 'subject_id': subject.id}, format='json').json()
        Post.objects.filter(pk=live['id']).update(status=Post.Status.PUBLISHED)
        # Bản nháp do quanly tự tạo không vào danh sách chờ duyệt
        Post.objects.create(title='Bài của quản lý', subject=subject)

        listing = self.client.get(reverse('quanly:agent_pending_list'))
        self.assertContains(listing, 'Bài của agent')
        self.assertNotContains(listing, 'Bài đã đăng')
        self.assertNotContains(listing, 'Bài của quản lý')
        self.assertContains(self.client.get(reverse('quanly:agent_view')), 'id="agent-pending-badge"')

        self.assertEqual(self.client.get(reverse('quanly:agent_publish', args=['product', post.id])).status_code, 404)
        response = self.client.post(reverse('quanly:agent_publish', args=['post', post.id]))
        self.assertEqual(response.status_code, 204)
        post.refresh_from_db()
        self.assertEqual(post.status, Post.Status.PUBLISHED)
        self.assertIsNotNone(post.published_at)
        self.assertEqual(self.client.get(post.get_absolute_url()).status_code, 200)
        self.assertNotContains(self.client.get(reverse('quanly:agent_pending_list')), 'Bài của agent')

    # ------------------------------------------------------------ nhật ký

    def test_log_filters(self):
        ApiAuditLog.objects.create(username='agent-a', method='POST', path='/api/v1/posts/', object_type='post',
                                   object_id='999', status_code=201)
        ApiAuditLog.objects.create(username='agent-b', method='PATCH', path='/api/v1/comments/7/',
                                   object_type='comment', object_id='7', status_code=403)
        url = reverse('quanly:agent_log_list')
        self.assertContains(self.client.get(url), '/api/v1/comments/7/')
        only_a = self.client.get(url, {'agent': 'agent-a'})
        self.assertContains(only_a, '/api/v1/posts/')
        self.assertNotContains(only_a, '/api/v1/comments/7/')
        errors = self.client.get(url, {'errors': '1'})
        self.assertContains(errors, '/api/v1/comments/7/')
        self.assertNotContains(errors, '/api/v1/posts/</code>')
