from io import StringIO
from unittest.mock import patch

from django.contrib.auth.models import Group, User
from django.core.cache import cache
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase
from django.urls import reverse
from rest_framework.authtoken.models import Token
from rest_framework.test import APIClient, APIRequestFactory
from rest_framework.throttling import SimpleRateThrottle
from rest_framework.views import APIView

from App_Api.groups import API_GROUPS, group_permission_labels
from App_Api.models import ApiAuditLog
from App_Api.permissions import ApiModelPermissions, CanPublishPost
from App_Post.models import Post


def make_agent(username='agent-blog', groups=('api_blog_writer',)):
    call_command('setup_api_groups', stdout=StringIO())
    out = StringIO()
    call_command('create_agent_token', username, *(['--groups', *groups] if groups else []), stdout=out)
    token = out.getvalue().strip().splitlines()[-1]
    return User.objects.get(username=username), token


class ApiAuthTests(TestCase):
    def setUp(self):
        cache.clear()  # bộ đếm throttle
        self.client = APIClient()
        self.me_url = reverse('api:me')

    def test_url_has_no_language_prefix(self):
        self.assertEqual(self.me_url, '/api/v1/me/')

    def test_no_token_is_401(self):
        response = self.client.get(self.me_url)
        self.assertEqual(response.status_code, 401)
        self.assertEqual(response['WWW-Authenticate'], 'Token')

    def test_wrong_token_is_401(self):
        self.client.credentials(HTTP_AUTHORIZATION='Token ' + 'f' * 40)
        self.assertEqual(self.client.get(self.me_url).status_code, 401)

    def test_agent_me_returns_permissions(self):
        user, token = make_agent()
        self.client.credentials(HTTP_AUTHORIZATION=f'Token {token}')
        response = self.client.get(self.me_url)
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data['username'], 'agent-blog')
        self.assertEqual(data['groups'], ['api_blog_writer'])
        self.assertEqual(data['permissions'], sorted(group_permission_labels('api_blog_writer')))
        self.assertFalse(data['is_manager'])
        self.assertFalse(data['can_publish_post'])
        self.assertFalse(any('delete_' in p or 'publish_' in p for p in data['permissions']))

    def test_publish_permission_granted_separately(self):
        user, token = make_agent()
        from django.contrib.auth.models import Permission
        user.user_permissions.add(Permission.objects.get(codename='publish_post'))
        self.client.credentials(HTTP_AUTHORIZATION=f'Token {token}')
        data = self.client.get(self.me_url).json()
        self.assertTrue(data['can_publish_post'])

    def test_quanly_session_is_manager(self):
        User.objects.create_user(username='quanly', password='secret-test')
        self.client.login(username='quanly', password='secret-test')
        data = self.client.get(self.me_url).json()
        self.assertTrue(data['is_manager'])
        self.assertTrue(data['can_publish_post'])

    def test_throttle(self):
        user, token = make_agent()
        self.client.credentials(HTTP_AUTHORIZATION=f'Token {token}')
        with patch.object(SimpleRateThrottle, 'THROTTLE_RATES', {'user': '3/min'}):
            codes = [self.client.get(self.me_url).status_code for _ in range(4)]
        self.assertEqual(codes, [200, 200, 200, 429])


class ApiAuditLogTests(TestCase):
    def setUp(self):
        cache.clear()
        self.client = APIClient()

    def test_write_request_is_logged_with_agent(self):
        user, token = make_agent()
        self.client.credentials(HTTP_AUTHORIZATION=f'Token {token}')
        response = self.client.post(reverse('api:me'), {'x': 1}, format='json')
        self.assertEqual(response.status_code, 405)
        log = ApiAuditLog.objects.get()
        self.assertEqual((log.user, log.username, log.method, log.path, log.status_code),
                         (user, 'agent-blog', 'POST', '/api/v1/me/', 405))
        self.assertEqual(log.object_type, 'me')

    def test_rejected_write_is_logged_without_user(self):
        self.client.delete(reverse('api:me'))
        log = ApiAuditLog.objects.get()
        self.assertIsNone(log.user)
        self.assertEqual((log.method, log.status_code), ('DELETE', 401))

    def test_read_request_is_not_logged(self):
        user, token = make_agent()
        self.client.credentials(HTTP_AUTHORIZATION=f'Token {token}')
        self.client.get(reverse('api:me'))
        self.assertFalse(ApiAuditLog.objects.exists())

    def test_log_survives_user_deletion(self):
        user, token = make_agent()
        self.client.credentials(HTTP_AUTHORIZATION=f'Token {token}')
        self.client.put(reverse('api:me'))
        user.delete()
        log = ApiAuditLog.objects.get()
        self.assertIsNone(log.user)
        self.assertEqual(log.username, 'agent-blog')


class ApiPermissionClassTests(TestCase):
    """Permission class dùng cho các endpoint blog/bình luận."""

    def setUp(self):
        cache.clear()
        self.factory = APIRequestFactory()

        class PostView(APIView):
            permission_classes = [ApiModelPermissions]
            queryset = Post.objects.all()

            def get(self, request):
                return self._ok()

            def post(self, request):
                return self._ok()

            def delete(self, request):
                return self._ok()

            def _ok(self):
                from rest_framework.response import Response
                return Response({'ok': True})

        class PublishView(APIView):
            permission_classes = [CanPublishPost]

            def post(self, request):
                from rest_framework.response import Response
                return Response({'ok': True})

        self.view = PostView.as_view()
        self.publish_view = PublishView.as_view()

    def _call(self, view, method, token):
        request = getattr(self.factory, method)('/api/v1/x/', HTTP_AUTHORIZATION=f'Token {token}')
        return view(request).status_code

    def test_blog_writer_can_read_and_add_but_not_delete_or_publish(self):
        user, token = make_agent()
        self.assertEqual(self._call(self.view, 'get', token), 200)
        self.assertEqual(self._call(self.view, 'post', token), 200)
        self.assertEqual(self._call(self.view, 'delete', token), 403)
        self.assertEqual(self._call(self.publish_view, 'post', token), 403)

    def test_moderator_cannot_add_post(self):
        user, token = make_agent('agent-mod', ('api_moderator',))
        self.assertEqual(self._call(self.view, 'get', token), 200)
        self.assertEqual(self._call(self.view, 'post', token), 403)

    def test_agent_without_group_cannot_read_posts(self):
        user, token = make_agent('agent-none', ())
        self.assertEqual(self._call(self.view, 'get', token), 403)

    def test_quanly_has_every_permission(self):
        quanly = User.objects.create_user(username='quanly')
        token = Token.objects.create(user=quanly).key
        self.assertEqual(self._call(self.view, 'delete', token), 200)
        self.assertEqual(self._call(self.publish_view, 'post', token), 200)


class ApiCommandTests(TestCase):
    def test_setup_api_groups_is_idempotent(self):
        for _ in range(3):
            call_command('setup_api_groups', stdout=StringIO())
        self.assertEqual(Group.objects.filter(name__in=API_GROUPS).count(), len(API_GROUPS))
        for name in API_GROUPS:
            perms = Group.objects.get(name=name).permissions.all()
            labels = {f'{p.content_type.app_label}.{p.codename}' for p in perms}
            self.assertEqual(labels, set(group_permission_labels(name)))
            self.assertFalse(any(c.startswith(('delete_', 'publish_')) for c in perms.values_list('codename', flat=True)))

    def test_setup_api_groups_resets_extra_permissions(self):
        call_command('setup_api_groups', stdout=StringIO())
        from django.contrib.auth.models import Permission
        group = Group.objects.get(name='api_blog_writer')
        group.permissions.add(Permission.objects.get(codename='delete_post'))
        call_command('setup_api_groups', stdout=StringIO())
        self.assertFalse(group.permissions.filter(codename='delete_post').exists())

    def test_create_agent_token(self):
        user, token = make_agent()
        self.assertFalse(user.has_usable_password())
        self.assertEqual(Token.objects.get(user=user).key, token)
        # Chạy lại không --rotate: giữ token, không in lại
        out = StringIO()
        call_command('create_agent_token', 'agent-blog', stdout=out)
        self.assertNotIn(token, out.getvalue())
        self.assertEqual(Token.objects.get(user=user).key, token)
        # --rotate: token mới, token cũ hết hiệu lực
        out = StringIO()
        call_command('create_agent_token', 'agent-blog', '--rotate', stdout=out)
        new_token = Token.objects.get(user=user).key
        self.assertNotEqual(new_token, token)
        self.assertIn(new_token, out.getvalue())

    def test_create_agent_token_refuses_quanly_and_unknown_group(self):
        with self.assertRaises(CommandError):
            call_command('create_agent_token', 'quanly', stdout=StringIO())
        with self.assertRaises(CommandError):
            call_command('create_agent_token', 'agent-x', '--groups', 'khong-co', stdout=StringIO())
        self.assertFalse(User.objects.filter(username='agent-x').exists())


class ApiSchemaDocsTests(TestCase):
    def setUp(self):
        cache.clear()

    def test_schema_generates_without_warnings(self):
        # --fail-on-warn: lỗi nếu drf-spectacular có cảnh báo/lỗi khi sinh schema
        out = StringIO()
        call_command('spectacular', '--validate', '--fail-on-warn', stdout=out, stderr=StringIO())
        self.assertIn('/api/v1/me/', out.getvalue())

    def test_schema_and_docs_are_public_for_agents(self):
        """Agent chưa có token vẫn đọc được tài liệu API (curl, ChatGPT-User); gọi API vẫn cần token (10/12/2026)."""
        for ua in ('curl/8.0', 'Mozilla/5.0 (compatible; ChatGPT-User/1.0; +https://openai.com/bot)'):
            with self.subTest(ua=ua):
                schema = APIClient().get(reverse('api:schema'), {'format': 'json'}, HTTP_USER_AGENT=ua)
                self.assertEqual(schema.status_code, 200)
                self.assertIn('/api/v1/me/', schema.json()['paths'])
                docs = self.client.get(reverse('api:docs'), HTTP_USER_AGENT=ua)
                self.assertEqual(docs.status_code, 200)
                self.assertContains(docs, 'swagger')
        self.assertEqual(APIClient().get('/api/v1/me/', HTTP_USER_AGENT='curl/8.0').status_code, 401)

    def test_docs_for_logged_in_user(self):
        User.objects.create_user(username='quanly', password='secret-test')
        self.client.login(username='quanly', password='secret-test')
        response = self.client.get(reverse('api:docs'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'swagger')
