"""REST API blog: bài viết, nội dung, ảnh, xuất bản, media."""
import os
import shutil
import socket
import tempfile
from datetime import datetime, timedelta
from io import BytesIO
from unittest.mock import patch

from bs4 import BeautifulSoup
from django.conf import settings
from django.contrib.auth.models import Permission, User
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from PIL import Image
from rest_framework.authtoken.models import Token
from rest_framework.test import APIClient

from App_Api.models import ApiAuditLog
from App_Api.tests import make_agent
from App_Core.remote_image import RemoteImageError, validate_image_url
from App_Post.models import Post, PostContent, PostPhoto, Subject, SubSubject


def png_bytes(size=(16, 16), color='red', fmt='PNG'):
    buffer = BytesIO()
    Image.new('RGB', size, color).save(buffer, format=fmt)
    return buffer.getvalue()


def image_upload(name='photo.png', fmt='PNG', **kwargs):
    content_type = {'PNG': 'image/png', 'BMP': 'image/bmp', 'JPEG': 'image/jpeg'}[fmt]
    return SimpleUploadedFile(name, png_bytes(fmt=fmt, **kwargs), content_type=content_type)


def fake_getaddrinfo(*ips):
    def _getaddrinfo(host, port, *args, **kwargs):
        return [(socket.AF_INET6 if ':' in ip else socket.AF_INET, socket.SOCK_STREAM, 6, '', (ip, port))
                for ip in ips]
    return _getaddrinfo


class TempMediaMixin:
    """File upload ghi vào thư mục tạm (STORAGES['default'] đặt location cứng)."""

    def setUp(self):
        super().setUp()
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.media_root = os.path.join(self.tmp, 'media')
        os.makedirs(self.media_root)
        storages = {**settings.STORAGES, 'default': {
            'BACKEND': 'django.core.files.storage.FileSystemStorage',
            'OPTIONS': {'location': self.media_root},
        }}
        override = override_settings(MEDIA_ROOT=self.media_root, STORAGES=storages)
        override.enable()
        self.addCleanup(override.disable)


class BlogApiTestCase(TempMediaMixin, TestCase):
    def setUp(self):
        super().setUp()
        cache.clear()  # bộ đếm throttle
        self.subject = Subject.objects.create(title='Tin tức')
        self.subsubject = SubSubject.objects.create(title='Công nghệ', subject=self.subject)
        self.writer, writer_token = make_agent('agent-blog', ('api_blog_writer',))
        self.client = APIClient()
        self.client.credentials(HTTP_AUTHORIZATION=f'Token {writer_token}')
        self.quanly = User.objects.create_user(username='quanly', password='secret-test')
        self.manager = APIClient()
        self.manager.credentials(HTTP_AUTHORIZATION=f'Token {Token.objects.create(user=self.quanly).key}')

    # ---- tiện ích
    def create(self, client=None, **data):
        payload = {'title': 'Bài viết thử', 'subject_id': self.subject.id, **data}
        return (client or self.client).post(reverse('api:post-list'), payload, format='json')

    def create_post(self, **data):
        response = self.create(**data)
        self.assertEqual(response.status_code, 201, response.content)
        return response.json()

    def put_content(self, post_id, client=None, **data):
        return (client or self.client).put(reverse('api:post-content', args=[post_id]), data, format='json')

    def publish(self, post_id, client=None, **data):
        return (client or self.manager).post(reverse('api:post-publish', args=[post_id]), data, format='json')

    def upload_media(self, **files):
        return self.client.post(reverse('api:media'), files or {'file': image_upload()}, format='multipart')

    def media_path(self, url):
        self.assertTrue(url.startswith(settings.MEDIA_URL), url)
        return os.path.join(self.media_root, url[len(settings.MEDIA_URL):])


class PostCreateTests(BlogApiTestCase):
    def test_create_is_always_draft(self):
        data = self.create_post(status='published', published_at='2020-01-01T00:00:00')
        post = Post.objects.get(pk=data['id'])
        self.assertEqual(post.status, Post.Status.DRAFT)
        self.assertIsNone(post.published_at)
        self.assertEqual(data['state'], 'draft')
        self.assertIsNone(data['url'])
        self.assertEqual(data['preview_url'], 'http://testserver' + post.get_absolute_url())

    def test_response_shape(self):
        data = self.create_post(description='Mô tả', subsubject_id=self.subsubject.id)
        for key in ['id', 'slug', 'title', 'description', 'status', 'state', 'published_at',
                    'subject', 'subsubject', 'image', 'thumbnail', 'photos', 'url', 'preview_url',
                    'created_at', 'updated_at', 'content', 'external_id']:
            self.assertIn(key, data)
        self.assertEqual(data['subject'], {'id': self.subject.id, 'title': 'Tin tức'})
        self.assertEqual(data['subsubject']['id'], self.subsubject.id)
        self.assertEqual(data['slug'], 'bai-viet-thu')

    def test_content_saved_on_create(self):
        data = self.create_post(title='Xin chào', description='Mô tả', content_html='<p>Nội dung</p>')
        post = Post.objects.get(pk=data['id'])
        self.assertEqual((post.title, post.description, post.slug), ('Xin chào', 'Mô tả', 'xin-chao'))
        self.assertEqual(PostContent.objects.get(post=post).content, '<p>Nội dung</p>')
        self.assertEqual(data['content'], '<p>Nội dung</p>')

        md = self.create_post(title='Markdown', content_markdown='**Đậm**')
        self.assertEqual(md['content'].strip(), '<p><strong>Đậm</strong></p>')

    def test_create_rejects_html_and_markdown_together(self):
        self.assertEqual(self.create(content_html='<p>a</p>', content_markdown='b').status_code, 400)
        self.assertFalse(Post.objects.exists())

    def test_duplicate_title_rejected(self):
        self.create_post(title='Trùng')
        self.assertEqual(self.create(title='Trùng').status_code, 400)
        # khác tiêu đề nhưng cùng slug cũng bị từ chối
        self.assertEqual(self.create(title='trùng!').status_code, 400)

    def test_subject_required_and_subsubject_must_match(self):
        response = self.client.post(reverse('api:post-list'), {'title': 'Không chủ đề'}, format='json')
        self.assertEqual(response.status_code, 400)
        other = Subject.objects.create(title='Khác')
        self.assertEqual(self.create(subject_id=other.id, subsubject_id=self.subsubject.id).status_code, 400)

    def test_duplicate_external_id_returns_existing_post(self):
        first = self.create(external_id='agent-run-42', title='Bài gốc')
        self.assertEqual(first.status_code, 201)
        second = self.create(external_id='agent-run-42', title='Tiêu đề khác hẳn')
        self.assertEqual(second.status_code, 200)
        self.assertEqual(second.json()['id'], first.json()['id'])
        self.assertEqual(Post.objects.count(), 1)
        self.assertEqual(Post.objects.get().title, 'Bài gốc')

    def test_external_id_cannot_be_changed(self):
        data = self.create_post(external_id='abc')
        response = self.client.patch(reverse('api:post-detail', args=[data['id']]), {'external_id': 'xyz'}, format='json')
        self.assertEqual(response.status_code, 400)

    def test_create_with_multipart_image(self):
        response = self.client.post(reverse('api:post-list'), {
            'title': 'Có ảnh', 'subject_id': self.subject.id, 'image': image_upload('cover.png'),
        }, format='multipart')
        self.assertEqual(response.status_code, 201, response.content)
        post = Post.objects.get(pk=response.json()['id'])
        self.assertTrue(post.image.name.startswith(f'{self.writer.id}/post/'), post.image.name)
        self.assertTrue(os.path.isfile(post.image.path))

    def test_no_delete_and_no_put_on_post(self):
        data = self.create_post()
        url = reverse('api:post-detail', args=[data['id']])
        self.assertEqual(self.manager.delete(url).status_code, 405)
        self.assertEqual(self.manager.put(url, {'title': 'x'}, format='json').status_code, 405)
        self.assertTrue(Post.objects.filter(pk=data['id']).exists())

    def test_requires_token(self):
        self.assertEqual(APIClient().get(reverse('api:post-list')).status_code, 401)

    def test_agent_without_blog_group_forbidden(self):
        _user, token = make_agent('agent-none', ())
        client = APIClient()
        client.credentials(HTTP_AUTHORIZATION=f'Token {token}')
        self.assertEqual(client.get(reverse('api:post-list')).status_code, 403)
        self.assertEqual(self.create(client=client).status_code, 403)


class PostUpdateTests(BlogApiTestCase):
    def test_patch_metadata(self):
        data = self.create_post(title='Cũ')
        response = self.client.patch(reverse('api:post-detail', args=[data['id']]), {
            'title': 'Mới', 'featured': True,
        }, format='json')
        self.assertEqual(response.status_code, 200, response.content)
        post = Post.objects.get(pk=data['id'])
        self.assertEqual((post.title, post.featured), ('Mới', True))
        self.assertEqual(post.status, Post.Status.DRAFT)

    def test_patch_cannot_change_status(self):
        data = self.create_post()
        self.client.patch(reverse('api:post-detail', args=[data['id']]), {'status': 'published'}, format='json')
        self.assertEqual(Post.objects.get(pk=data['id']).status, Post.Status.DRAFT)

    def test_writer_cannot_edit_published_post(self):
        data = self.create_post()
        self.assertEqual(self.publish(data['id']).status_code, 200)
        url = reverse('api:post-detail', args=[data['id']])
        self.assertEqual(self.client.patch(url, {'title': 'Sửa lén'}, format='json').status_code, 403)
        self.assertEqual(self.put_content(data['id'], content_html='<p>x</p>').status_code, 403)
        # người có quyền xuất bản vẫn sửa được
        self.assertEqual(self.manager.patch(url, {'title': 'Sửa đúng'}, format='json').status_code, 200)


class PostContentTests(BlogApiTestCase):
    def assert_clean(self, html):
        soup = BeautifulSoup(html, 'html.parser')
        self.assertFalse(soup.find_all('script'), html)
        for tag in soup.find_all(True):
            self.assertFalse([a for a in tag.attrs if a.lower().startswith('on')], html)
            self.assertFalse(str(tag.get('href', '')).lower().startswith('javascript:'), html)

    def test_html_is_sanitized(self):
        data = self.create_post()
        response = self.put_content(
            data['id'],
            content_html='<p onclick="alert(1)">Xin chào</p><script>alert(2)</script>'
                         '<a href="javascript:alert(3)">x</a><img src="/media/a.webp" onerror="alert(4)">')
        self.assertEqual(response.status_code, 200, response.content)
        stored = PostContent.objects.get(post_id=data['id']).content
        self.assert_clean(stored)
        self.assertIn('Xin chào', stored)
        self.assertNotIn('alert(2)', stored)
        self.assertEqual(response.json()['content'], stored)

    def test_markdown_is_rendered_and_sanitized(self):
        data = self.create_post()
        markdown = (
            '# Tiêu đề\n\n**đậm** và [link](https://example.com)\n\n'
            '<script>alert(1)</script>\n\n<p onclick="alert(2)">raw</p>\n\n[xấu](javascript:alert(3))\n'
        )
        response = self.put_content(data['id'], content_markdown=markdown)
        self.assertEqual(response.status_code, 200, response.content)
        content = PostContent.objects.get(post_id=data['id']).content
        self.assert_clean(content)
        self.assertIn('<h1>Tiêu đề</h1>', content)
        self.assertIn('<strong>đậm</strong>', content)
        self.assertIn('href="https://example.com"', content)

    def test_markdown_blocks_code_callout_video(self):
        data = self.create_post()
        markdown = (
            '```python\nprint("<b>")\n```\n\n> [!WARNING]\n> Cẩn thận\n\n'
            'https://www.youtube.com/watch?v=dQw4w9WgXcQ\n'
        )
        self.put_content(data['id'], content_markdown=markdown)
        content = PostContent.objects.get(post_id=data['id']).content
        self.assertIn('<code class="language-python">', content)
        self.assertIn('<blockquote class="callout callout-warning">', content)
        self.assertIn('src="https://www.youtube-nocookie.com/embed/dQw4w9WgXcQ"', content)

    def test_create_markdown_is_sanitized(self):
        data = self.create_post(content_markdown='hi <script>alert(1)</script> <b onclick="x()">b</b>')
        self.assert_clean(PostContent.objects.get(post_id=data['id']).content)

    def test_content_validation(self):
        data = self.create_post()
        self.assertEqual(self.put_content(data['id']).status_code, 400)
        self.assertEqual(self.put_content(data['id'], content_html='a', content_markdown='b').status_code, 400)

    def test_content_update_bumps_post_updated_at(self):
        data = self.create_post()
        Post.objects.filter(pk=data['id']).update(updated_at=datetime(2020, 1, 1))
        self.put_content(data['id'], content_html='<p>x</p>')
        self.assertGreater(Post.objects.get(pk=data['id']).updated_at, datetime(2020, 1, 2))

    def test_body_image_deleted_when_removed_from_content(self):
        data = self.create_post()
        url = self.upload_media().json()['url']
        path = self.media_path(url)
        self.assertTrue(os.path.isfile(path))

        self.put_content(data['id'], content_html=f'<p>Ảnh</p><img src="{url}" alt="a">')
        self.assertIn(url, PostContent.objects.get(post_id=data['id']).content)
        self.assertTrue(os.path.isfile(path))

        self.put_content(data['id'], content_html='<p>Hết ảnh</p>')
        self.assertFalse(os.path.exists(path))

    def test_image_cleanup_cannot_escape_media_root(self):
        secret = os.path.join(self.tmp, 'secret.txt')
        with open(secret, 'w') as fh:
            fh.write('do not delete')
        content = PostContent.objects.get(post_id=self.create_post()['id'])
        content._delete_uploaded_images(['../secret.txt', '/' + secret.lstrip('/'), '.'])
        self.assertTrue(os.path.isfile(secret))
        self.assertTrue(os.path.isdir(self.media_root))


class PublishTests(BlogApiTestCase):
    def test_writer_cannot_publish_or_unpublish(self):
        data = self.create_post()
        self.assertEqual(self.publish(data['id'], client=self.client).status_code, 403)
        self.assertEqual(Post.objects.get(pk=data['id']).status, Post.Status.DRAFT)
        self.publish(data['id'])
        response = self.client.post(reverse('api:post-unpublish', args=[data['id']]))
        self.assertEqual(response.status_code, 403)
        self.assertEqual(Post.objects.get(pk=data['id']).status, Post.Status.PUBLISHED)

    def test_agent_with_publish_permission_can_publish(self):
        data = self.create_post()
        self.writer.user_permissions.add(Permission.objects.get(codename='publish_post'))
        self.assertEqual(self.publish(data['id'], client=self.client).status_code, 200)

    def test_draft_hidden_publish_shows_on_public_pages_and_sitemap(self):
        # Đủ 400 từ: bài mỏng bị loại khỏi sitemap (SEO-11).
        data = self.create_post(title='Bài sắp đăng', content_html='<p>' + 'chữ ' * 450 + '</p>')
        post = Post.objects.get(pk=data['id'])
        guest = APIClient()
        self.assertEqual(guest.get(post.get_absolute_url()).status_code, 404)
        self.assertNotIn(post.slug, guest.get('/sitemap.xml').content.decode())
        self.assertNotIn(post.title, guest.get(reverse('post:post_all')).content.decode())

        response = self.publish(data['id'])
        self.assertEqual(response.status_code, 200, response.content)
        body = response.json()
        self.assertEqual((body['status'], body['state']), ('published', 'published'))
        self.assertEqual(body['url'], 'http://testserver' + post.get_absolute_url())
        self.assertIsNotNone(body['published_at'])

        self.assertEqual(guest.get(post.get_absolute_url()).status_code, 200)
        self.assertIn(post.slug, guest.get('/sitemap.xml').content.decode())
        self.assertIn(post.title, guest.get(reverse('post:post_all')).content.decode())

    def test_scheduled_post_stays_hidden_until_due(self):
        data = self.create_post(title='Bài hẹn giờ')
        future = (timezone.now() + timedelta(days=3)).replace(microsecond=0)
        response = self.publish(data['id'], published_at=future.isoformat())
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response.json()['state'], 'scheduled')
        self.assertIsNone(response.json()['url'])
        post = Post.objects.get(pk=data['id'])
        self.assertEqual(post.published_at, future)
        guest = APIClient()
        self.assertEqual(guest.get(post.get_absolute_url()).status_code, 404)
        self.assertNotIn(post.slug, guest.get('/sitemap.xml').content.decode())

        Post.objects.filter(pk=post.pk).update(published_at=timezone.now() - timedelta(minutes=1))
        self.assertEqual(guest.get(post.get_absolute_url()).status_code, 200)

    def test_published_at_with_timezone_converted_to_vietnam_time(self):
        data = self.create_post()
        self.publish(data['id'], published_at='2030-01-01T01:00:00Z')
        self.assertEqual(Post.objects.get(pk=data['id']).published_at, datetime(2030, 1, 1, 8, 0))

    def test_publish_keeps_existing_date_and_unpublish_returns_to_draft(self):
        data = self.create_post()
        past = datetime(2024, 5, 1, 9, 30)
        self.publish(data['id'], published_at=past.isoformat())
        response = self.manager.post(reverse('api:post-unpublish', args=[data['id']]))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['state'], 'draft')
        post = Post.objects.get(pk=data['id'])
        self.assertEqual((post.status, post.published_at), (Post.Status.DRAFT, past))
        self.publish(data['id'])
        self.assertEqual(Post.objects.get(pk=data['id']).published_at, past)

    def test_publish_requires_subject(self):
        post = Post.objects.create(title='Không chủ đề')
        self.assertEqual(self.publish(post.id).status_code, 400)


class PostListTests(BlogApiTestCase):
    def test_filters(self):
        draft = self.create_post(title='Nháp về mèo', description='mèo con')
        live = self.create_post(title='Đã đăng về chó', description='Dog news')
        scheduled = self.create_post(title='Hẹn giờ')
        self.publish(live['id'])
        self.publish(scheduled['id'], published_at=(timezone.now() + timedelta(days=1)).isoformat())
        other_subject = Subject.objects.create(title='Khác')
        other = self.create_post(title='Bài chủ đề khác', subject_id=other_subject.id)

        def ids(**params):
            response = self.client.get(reverse('api:post-list'), params)
            self.assertEqual(response.status_code, 200, response.content)
            return {p['id'] for p in response.json()['results']}

        self.assertEqual(ids(status='draft'), {draft['id'], other['id']})
        self.assertEqual(ids(status='published'), {live['id']})
        self.assertEqual(ids(status='scheduled'), {scheduled['id']})
        self.assertEqual(ids(subject=other_subject.id), {other['id']})
        self.assertEqual(ids(q='mèo con'), {draft['id']})
        self.assertEqual(ids(q='dog'), {live['id']})
        Post.objects.filter(pk=draft['id']).update(updated_at=datetime(2020, 1, 1))
        self.assertNotIn(draft['id'], ids(updated_after='2021-01-01'))
        self.assertIn(draft['id'], ids(updated_after='2019-12-31T23:00:00+07:00'))
        self.assertEqual(self.client.get(reverse('api:post-list'), {'status': 'xyz'}).status_code, 400)
        self.assertEqual(self.client.get(reverse('api:post-list'), {'updated_after': 'hôm qua'}).status_code, 400)

    def test_subjects_list_with_subsubjects(self):
        response = self.client.get(reverse('api:subject-list'))
        self.assertEqual(response.status_code, 200)
        subject = response.json()['results'][0]
        self.assertEqual(subject['title'], 'Tin tức')
        self.assertEqual([s['id'] for s in subject['subsubjects']], [self.subsubject.id])
        response = self.client.get(reverse('api:subject-subsubjects', args=[self.subject.id]))
        self.assertEqual([s['title'] for s in response.json()], ['Công nghệ'])


class PhotoTests(BlogApiTestCase):
    def test_add_and_delete_photo(self):
        data = self.create_post()
        response = self.client.post(reverse('api:post-photos', args=[data['id']]),
                                    {'photos': [image_upload('a.png'), image_upload('b.png')]}, format='multipart')
        self.assertEqual(response.status_code, 201, response.content)
        self.assertEqual(len(response.json()), 2)
        photo = PostPhoto.objects.filter(post_id=data['id']).first()
        self.assertTrue(photo.photo.name.startswith(f'{self.writer.id}/postphotos/'))
        path = photo.photo.path
        self.assertTrue(os.path.isfile(path))

        url = reverse('api:post-photo-detail', args=[data['id'], photo.id])
        self.assertEqual(self.client.delete(url).status_code, 204)
        self.assertFalse(PostPhoto.objects.filter(pk=photo.id).exists())
        self.assertFalse(os.path.exists(path))
        self.assertTrue(Post.objects.filter(pk=data['id']).exists())
        self.assertEqual(self.client.delete(url).status_code, 404)

    def test_photo_of_other_post_not_deletable(self):
        a = self.create_post(title='A')
        b = self.create_post(title='B')
        self.client.post(reverse('api:post-photos', args=[a['id']]), {'photos': [image_upload()]}, format='multipart')
        photo = PostPhoto.objects.get(post_id=a['id'])
        self.assertEqual(self.client.delete(reverse('api:post-photo-detail', args=[b['id'], photo.id])).status_code, 404)
        self.assertTrue(PostPhoto.objects.filter(pk=photo.id).exists())

    def test_requires_photos(self):
        data = self.create_post()
        self.assertEqual(self.client.post(reverse('api:post-photos', args=[data['id']]), {}, format='multipart').status_code, 400)


class MediaUploadTests(BlogApiTestCase):
    def test_upload_returns_media_url(self):
        response = self.upload_media(file=image_upload('anh.png', size=(2000, 1000)))
        self.assertEqual(response.status_code, 201, response.content)
        data = response.json()
        self.assertTrue(data['url'].startswith(f'{settings.MEDIA_URL}{self.writer.id}/django_ckeditor_5/'))
        self.assertTrue(data['url'].endswith('.webp'))
        self.assertEqual(data['absolute_url'], 'http://testserver' + data['url'])
        self.assertLessEqual(data['width'], 1200)  # đã nén/thu nhỏ
        self.assertTrue(os.path.isfile(self.media_path(data['url'])))

    def test_rejects_non_image_and_unsupported_format(self):
        text = SimpleUploadedFile('a.png', b'not an image', content_type='image/png')
        self.assertEqual(self.upload_media(file=text).status_code, 400)
        self.assertEqual(self.upload_media(file=image_upload('a.bmp', fmt='BMP')).status_code, 400)
        self.assertEqual(self.client.post(reverse('api:media'), {}, format='multipart').status_code, 400)

    @override_settings(API_MAX_IMAGE_BYTES=200)
    def test_rejects_too_large(self):
        self.assertEqual(self.upload_media(file=image_upload(size=(300, 300))).status_code, 400)

    def test_agent_without_permission_forbidden(self):
        token = Token.objects.create(user=User.objects.create_user(username='agent-none')).key
        client = APIClient()
        client.credentials(HTTP_AUTHORIZATION=f'Token {token}')
        self.assertEqual(client.post(reverse('api:media'), {'file': image_upload()}, format='multipart').status_code, 403)


class ImageUrlTests(BlogApiTestCase):
    def assert_blocked(self, url, *ips):
        with patch('App_Core.remote_image.socket.getaddrinfo', side_effect=fake_getaddrinfo(*ips)), \
                patch('App_Core.remote_image.socket.create_connection') as connect:
            with self.assertRaises(RemoteImageError):
                validate_image_url(url)
            response = self.upload_media(image_url=url)
            self.assertEqual(response.status_code, 400, response.content)
            connect.assert_not_called()

    def test_blocks_internal_addresses(self):
        for ip in ['127.0.0.1', '10.0.0.5', '192.168.1.1', '172.16.0.1', '169.254.169.254', '::1',
                   'fe80::1', 'fd00::1', '::ffff:127.0.0.1', '0.0.0.0', '100.64.0.1']:
            with self.subTest(ip=ip):
                self.assert_blocked('https://images.example.com/a.png', ip)

    def test_blocks_if_any_resolved_address_is_internal(self):
        self.assert_blocked('https://images.example.com/a.png', '93.184.216.34', '10.0.0.1')

    def test_blocks_http_ip_literal_port_and_credentials(self):
        for url in ['http://images.example.com/a.png', 'https://127.0.0.1/a.png', 'https://[::1]/a.png',
                    'https://images.example.com:8443/a.png', 'https://user:pw@images.example.com/a.png',
                    'ftp://images.example.com/a.png']:
            with self.subTest(url=url):
                self.assert_blocked(url, '93.184.216.34')

    def test_public_address_is_allowed(self):
        with patch('App_Core.remote_image.socket.getaddrinfo', side_effect=fake_getaddrinfo('93.184.216.34')):
            self.assertEqual(validate_image_url('https://images.example.com/a.png?x=1'),
                             ('images.example.com', '/a.png?x=1', '93.184.216.34'))

    def test_downloaded_image_used_for_post(self):
        with patch('App_Core.remote_image._download', return_value=('https://cdn.example.com/cover.png', png_bytes())):
            data = self.create_post(image_url='https://cdn.example.com/cover.png')
        post = Post.objects.get(pk=data['id'])
        self.assertTrue(post.image)
        self.assertTrue(os.path.isfile(post.image.path))

    def test_downloaded_non_image_rejected(self):
        with patch('App_Core.remote_image._download', return_value=('https://cdn.example.com/x.png', b'<html>')):
            self.assertEqual(self.create(image_url='https://cdn.example.com/x.png').status_code, 400)
        self.assertFalse(Post.objects.exists())


class AuditTests(BlogApiTestCase):
    def test_audit_log_records_object(self):
        data = self.create_post()
        self.put_content(data['id'], content_html='<p>x</p>')
        self.publish(data['id'])
        url = self.upload_media().json()['url']
        logs = list(ApiAuditLog.objects.order_by('id').values_list('method', 'path', 'object_type', 'object_id', 'status_code'))
        self.assertEqual(logs[0], ('POST', '/api/v1/posts/', 'post', str(data['id']), 201))
        self.assertEqual(logs[1][2:], ('post', str(data['id']), 200))
        self.assertEqual(logs[2][2:], ('post', str(data['id']), 200))
        self.assertEqual(logs[3][2:], ('media', os.path.basename(url), 201))
        self.assertEqual(ApiAuditLog.objects.filter(path__endswith='/publish/').get().username, 'quanly')

    def test_denied_write_is_logged_with_object(self):
        data = self.create_post()
        self.publish(data['id'], client=self.client)
        log = ApiAuditLog.objects.get(path__endswith='/publish/')
        self.assertEqual((log.object_type, log.object_id, log.status_code), ('post', str(data['id']), 403))

class QuanlyPostViewTests(TempMediaMixin, TestCase):
    """Trang quản lý thêm/sửa bài: ảnh phụ, trạng thái Nháp/Xuất bản."""

    def setUp(self):
        super().setUp()
        self.user = User.objects.create_user(username='quanly', password='secret-test')
        self.client.force_login(self.user)
        self.subject = Subject.objects.create(title='Tin tức')

    def test_add_and_edit_post_photos(self):
        response = self.client.post(reverse('quanly:add_post'), {
            'title': 'Bài quản lý', 'subject': self.subject.id,
            'photo': [image_upload('a.png'), image_upload('b.png')],
        }, HTTP_HX_REQUEST='true')
        self.assertEqual(response.status_code, 204, response.content)
        post = Post.objects.get(title='Bài quản lý')
        self.assertEqual(post.status, Post.Status.DRAFT)  # bài mới mặc định là nháp
        photos = list(PostPhoto.objects.filter(post=post))
        self.assertEqual(len(photos), 2)
        self.assertTrue(all(p.photo.name.startswith(f'{self.user.id}/postphotos/') for p in photos))
        old_paths = [p.photo.path for p in photos]

        response = self.client.post(reverse('quanly:edit_post', args=[post.id]), {
            'title': 'Bài quản lý', 'subject': self.subject.id, 'photo': [image_upload('c.png')],
            'status': 'published',
        }, HTTP_HX_REQUEST='true')
        self.assertEqual(response.status_code, 204, response.content)
        self.assertEqual(PostPhoto.objects.filter(post=post).count(), 1)
        self.assertFalse(any(os.path.exists(p) for p in old_paths))
        self.assertEqual(Post.objects.get(pk=post.pk).status, Post.Status.PUBLISHED)
