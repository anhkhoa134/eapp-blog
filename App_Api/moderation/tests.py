from datetime import datetime

from django.contrib.auth.models import User
from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse
from rest_framework.authtoken.models import Token
from rest_framework.test import APIClient

from App_Api.models import ApiAuditLog
from App_Api.moderation.text import REPLY_MAX_LENGTH, html_to_plain_text
from App_Api.tests import make_agent
from App_Post.models import Comment, Post, Reply, Subject


class ModerationApiTestBase(TestCase):
    def setUp(self):
        cache.clear()  # bộ đếm throttle
        self.client = APIClient()
        self.customer = User.objects.create_user(username='khach', password='x')
        self.other = User.objects.create_user(username='khach2', password='x')
        subject = Subject.objects.create(title='Tin tức', slug='tin-tuc')
        self.post = Post.objects.create(title='Bài A', slug='bai-a', subject=subject, status='published')
        self.post_b = Post.objects.create(title='Bài B', slug='bai-b', subject=subject, status='published')

    def auth(self, token):
        self.client.credentials(HTTP_AUTHORIZATION=f'Token {token}')

    def as_moderator(self):
        user, token = make_agent('agent-mod', ('api_moderator',))
        self.auth(token)
        return user


class CommentApiTests(ModerationApiTestBase):
    def setUp(self):
        super().setUp()
        self.unread = Comment.objects.create(post=self.post, user=self.customer, content='Còn hàng không?')
        self.read = Comment.objects.create(post=self.post, user=self.other, content='Cảm ơn', is_read=True)
        self.other_post = Comment.objects.create(post=self.post_b, user=self.customer, content='Hay quá')
        self.answered_reply = Reply.objects.create(comment=self.read, user=self.other, content='Không có gì')
        self.list_url = reverse('api:comment-list')

    def ids(self, response):
        self.assertEqual(response.status_code, 200, response.content)
        return [item['id'] for item in response.json()['results']]

    def test_urls(self):
        self.assertEqual(self.list_url, '/api/v1/comments/')
        self.assertEqual(reverse('api:comment-replies', args=[1]), '/api/v1/comments/1/replies/')

    def test_no_token_is_401(self):
        self.assertEqual(self.client.get(self.list_url).status_code, 401)
        response = self.client.post(reverse('api:comment-replies', args=[self.unread.pk]), {'content': 'x'})
        self.assertEqual(response.status_code, 401)

    def test_blog_writer_is_403(self):
        user, token = make_agent('agent-blog', ('api_blog_writer',))
        self.auth(token)
        self.assertEqual(self.client.get(self.list_url).status_code, 403)
        detail = reverse('api:comment-detail', args=[self.unread.pk])
        self.assertEqual(self.client.patch(detail, {'is_read': True}, format='json').status_code, 403)
        response = self.client.post(reverse('api:comment-replies', args=[self.unread.pk]), {'content': 'x'})
        self.assertEqual(response.status_code, 403)
        self.assertFalse(Reply.objects.filter(user=user).exists())

    def test_list_shape(self):
        self.as_moderator()
        response = self.client.get(self.list_url)
        self.assertEqual(self.ids(response), [self.other_post.pk, self.read.pk, self.unread.pk])
        item = next(i for i in response.json()['results'] if i['id'] == self.read.pk)
        self.assertEqual(set(item), {'id', 'post', 'user', 'content', 'created_at', 'is_read', 'replies'})
        self.assertEqual(item['post']['id'], self.post.pk)
        self.assertEqual(item['post']['title'], 'Bài A')
        self.assertEqual(item['post']['url'], 'http://testserver' + self.post.get_absolute_url())
        self.assertEqual(item['user'], {'id': self.other.pk, 'username': 'khach2'})
        self.assertEqual(item['replies'], [{
            'id': self.answered_reply.pk,
            'user': {'id': self.other.pk, 'username': 'khach2'},
            'content': 'Không có gì',
            'created_at': item['replies'][0]['created_at'],
        }])

    def test_filter_is_read(self):
        self.as_moderator()
        self.assertEqual(self.ids(self.client.get(self.list_url, {'is_read': 'false'})),
                         [self.other_post.pk, self.unread.pk])
        self.assertEqual(self.ids(self.client.get(self.list_url, {'is_read': 'true'})), [self.read.pk])

    def test_filter_has_reply(self):
        self.as_moderator()
        self.assertEqual(self.ids(self.client.get(self.list_url, {'has_reply': 'true'})), [self.read.pk])
        self.assertEqual(self.ids(self.client.get(self.list_url, {'has_reply': 'false'})),
                         [self.other_post.pk, self.unread.pk])

    def test_filter_post_and_created_after(self):
        self.as_moderator()
        Comment.objects.filter(pk=self.unread.pk).update(created_at=datetime(2026, 1, 1, 8, 0))
        Comment.objects.filter(pk=self.read.pk).update(created_at=datetime(2026, 1, 2, 8, 0))
        Comment.objects.filter(pk=self.other_post.pk).update(created_at=datetime(2026, 1, 3, 8, 0))
        self.assertEqual(self.ids(self.client.get(self.list_url, {'post': self.post.pk})),
                         [self.read.pk, self.unread.pk])
        # Lớn hơn hẳn (không lấy lại bình luận đúng mốc lần chạy trước)
        self.assertEqual(self.ids(self.client.get(self.list_url, {'created_after': '2026-01-02T08:00:00'})),
                         [self.other_post.pk])
        # Có múi giờ: 01:00Z = 08:00 giờ Việt Nam
        self.assertEqual(self.ids(self.client.get(self.list_url, {'created_after': '2026-01-01T01:00:00Z'})),
                         [self.other_post.pk, self.read.pk])
        self.assertEqual(self.client.get(self.list_url, {'created_after': 'hôm qua'}).status_code, 400)

    def test_invalid_boolean_filter_is_400(self):
        self.as_moderator()
        for params in ({'is_read': 'maybe'}, {'has_reply': 'yes'}):
            response = self.client.get(self.list_url, params)
            self.assertEqual(response.status_code, 400, params)
            self.assertIn(next(iter(params)), response.json())
        self.assertEqual(self.ids(self.client.get(self.list_url, {'is_read': '0'})),
                         [self.other_post.pk, self.unread.pk])

    def test_retrieve(self):
        self.as_moderator()
        response = self.client.get(reverse('api:comment-detail', args=[self.unread.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['content'], 'Còn hàng không?')

    def test_patch_is_read_only(self):
        self.as_moderator()
        detail = reverse('api:comment-detail', args=[self.unread.pk])
        response = self.client.patch(detail, {'is_read': True}, format='json')
        self.assertEqual(response.status_code, 200, response.content)
        self.assertTrue(response.json()['is_read'])
        self.assertIn('replies', response.json())
        self.unread.refresh_from_db()
        self.assertTrue(self.unread.is_read)

        response = self.client.patch(detail, {'is_read': False, 'content': 'sửa'}, format='json')
        self.assertEqual(response.status_code, 400)
        self.assertIn('content', response.json())
        self.unread.refresh_from_db()
        self.assertEqual((self.unread.is_read, self.unread.content), (True, 'Còn hàng không?'))
        self.assertEqual(self.client.patch(detail, {}, format='json').status_code, 400)

    def test_no_put_or_delete(self):
        self.as_moderator()
        detail = reverse('api:comment-detail', args=[self.unread.pk])
        self.assertEqual(self.client.put(detail, {'is_read': True}, format='json').status_code, 405)
        self.assertEqual(self.client.delete(detail).status_code, 405)
        self.assertTrue(Comment.objects.filter(pk=self.unread.pk).exists())

    def test_reply_creates_reply_and_marks_read(self):
        agent = self.as_moderator()
        url = reverse('api:comment-replies', args=[self.unread.pk])
        response = self.client.post(url, {'content': '  Dạ còn hàng ạ.  '}, format='json')
        self.assertEqual(response.status_code, 201, response.content)
        reply = Reply.objects.get(comment=self.unread, user=agent)
        self.assertEqual(reply.content, 'Dạ còn hàng ạ.')
        self.assertEqual(response.json(), {
            'id': reply.pk,
            'user': {'id': agent.pk, 'username': 'agent-mod'},
            'content': 'Dạ còn hàng ạ.',
            'created_at': response.json()['created_at'],
        })
        self.unread.refresh_from_db()
        self.assertTrue(self.unread.is_read)
        # Bình luận vừa trả lời giờ thuộc has_reply=true
        self.assertIn(self.unread.pk, self.ids(self.client.get(self.list_url, {'has_reply': 'true'})))

        log = ApiAuditLog.objects.get()
        self.assertEqual((log.user, log.method, log.object_type, log.object_id, log.status_code),
                         (agent, 'POST', 'reply', str(reply.pk), 201))

    def test_reply_strips_html(self):
        self.as_moderator()
        url = reverse('api:comment-replies', args=[self.unread.pk])
        content = '<p>Xin <b>chào</b> &amp; cảm ơn</p><script>alert(1)</script><a href="javascript:x">link</a>'
        response = self.client.post(url, {'content': content}, format='json')
        self.assertEqual(response.status_code, 201, response.content)
        self.assertEqual(Reply.objects.get(pk=response.json()['id']).content, 'Xin chào & cảm ơn\nlink')

    def test_reply_validation(self):
        self.as_moderator()
        url = reverse('api:comment-replies', args=[self.unread.pk])
        for body in ({}, {'content': ''}, {'content': '   '}, {'content': '<script>x</script>'},
                     {'content': 'a' * (REPLY_MAX_LENGTH + 1)}):
            response = self.client.post(url, body, format='json')
            self.assertEqual(response.status_code, 400, body)
            self.assertIn('content', response.json())
        self.assertEqual(self.client.post(url, {'content': 'a' * REPLY_MAX_LENGTH}, format='json').status_code, 201)
        self.assertEqual(self.client.post(reverse('api:comment-replies', args=[99999]), {'content': 'x'},
                                          format='json').status_code, 404)

    def test_patch_audit_log(self):
        agent = self.as_moderator()
        self.client.patch(reverse('api:comment-detail', args=[self.unread.pk]), {'is_read': True}, format='json')
        log = ApiAuditLog.objects.get()
        self.assertEqual((log.user, log.object_type, log.object_id, log.status_code),
                         (agent, 'comment', str(self.unread.pk), 200))

    def test_quanly_token_can_reply(self):
        quanly = User.objects.create_user(username='quanly')
        self.auth(Token.objects.create(user=quanly).key)
        response = self.client.post(reverse('api:comment-replies', args=[self.unread.pk]), {'content': 'Ok'})
        self.assertEqual(response.status_code, 201)


class PlainTextTests(TestCase):
    def test_html_to_plain_text(self):
        self.assertEqual(html_to_plain_text('a < b & c > d'), 'a < b & c > d')
        self.assertEqual(html_to_plain_text('<style>p{}</style><i>x</i><!-- c -->'), 'x')
        # Thực thể mã hoá thẻ không biến thành thẻ thật
        self.assertEqual(html_to_plain_text('&lt;script&gt;alert(1)&lt;/script&gt;ok'), 'ok')
        self.assertEqual(html_to_plain_text('dòng 1\ndòng 2'), 'dòng 1\ndòng 2')
        self.assertEqual(html_to_plain_text('<p>a</p><p>b<br>c</p>\n\n\n\n<p>d</p>'), 'a\nb\nc\n\nd')
        self.assertEqual(html_to_plain_text(None), '')
