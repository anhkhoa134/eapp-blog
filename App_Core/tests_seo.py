"""Kiểm tra sửa SEO/AEO/GEO cho blog.eapp.vn (báo cáo QA 20/11/2026)."""
import html
import json
import re

from django.test import TestCase, override_settings

from App_Post.models import Post, Subject

PLAIN_STORAGES = {
    'default': {'BACKEND': 'django.core.files.storage.FileSystemStorage'},
    'staticfiles': {'BACKEND': 'django.contrib.staticfiles.storage.StaticFilesStorage'},
}


def _json_ld(content):
    return [json.loads(b) for b in re.findall(r'<script type="application/ld\+json">(.*?)</script>', content, re.S)]


@override_settings(STORAGES=PLAIN_STORAGES, SECURE_PROXY_SSL_HEADER=('HTTP_X_FORWARDED_PROTO', 'https'))
class BlogSeoTests(TestCase):
    def setUp(self):
        self.subject = Subject.objects.create(title='Thủ thuật bán hàng')
        self.post = Post.objects.create(
            title='Cách chọn phần mềm bán hàng cho quán cafe',
            subject=self.subject,
            description='Hướng dẫn chọn phần mềm "POS" phù hợp. ' * 10,
            status=Post.Status.PUBLISHED,
        )

    def get(self, path):
        resp = self.client.get(path, HTTP_X_FORWARDED_PROTO='https', SERVER_PORT='443')
        self.assertEqual(resp.status_code, 200, path)
        return resp.content.decode()

    def test_canonical_and_og_url_use_https_behind_proxy(self):
        content = self.get(self.post.get_absolute_url())
        self.assertIn(f'<link rel="canonical" href="https://testserver{self.post.get_absolute_url()}">', content)
        self.assertIn('property="og:url" content="https://testserver', content)
        self.assertIn('Sitemap: https://testserver/sitemap.xml', self.get('/robots.txt'))
        self.assertIn('<loc>https://testserver', self.get('/sitemap.xml'))

    def test_post_has_breadcrumb_and_short_description(self):
        content = self.get(self.post.get_absolute_url())
        data = _json_ld(content)
        crumbs = next(d for d in data if d.get('@type') == 'BreadcrumbList')
        names = [i['name'] for i in crumbs['itemListElement']]
        self.assertEqual(names, ['Trang Chủ', 'Tất Cả Bài Viết', self.subject.title, self.post.title])
        self.assertEqual([i['position'] for i in crumbs['itemListElement']], [1, 2, 3, 4])
        desc = html.unescape(re.search(r'<meta name="description" content="([^"]*)"', content).group(1))
        self.assertLessEqual(len(desc), 155)

    def test_title_is_short_and_footer_links_to_eapp(self):
        content = self.get('/')
        title = re.search(r'<title>(.*?)</title>', content, re.S).group(1).strip()
        self.assertLessEqual(len(title), 60, title)
        self.assertIn('href="https://eapp.vn/price/"', content)
        self.assertNotIn('@gmail.com', content)

    def test_llms_txt_lists_posts(self):
        resp = self.client.get('/llms.txt')
        self.assertEqual(resp.status_code, 200)
        self.assertTrue(resp['Content-Type'].startswith('text/plain'))
        body = resp.content.decode()
        self.assertIn(self.post.title, body)
        self.assertIn('https://eapp.vn/app/', body)


@override_settings(STORAGES=PLAIN_STORAGES)
class BlogAuthorTests(TestCase):
    """SEO-12: bài viết đứng tên thương hiệu "Đội ngũ eApp.vn", có hộp tác giả và JSON-LD Organization."""

    def setUp(self):
        self.subject = Subject.objects.create(title='Hướng dẫn')

    def _article_ld(self, post):
        content = self.client.get(post.get_absolute_url()).content.decode()
        article = next(b for b in _json_ld(content) if b.get('@type') == 'Article')
        return content, article

    def test_blank_or_legacy_author_shows_brand(self):
        for value in ('', 'eApp Blog'):
            post = Post.objects.create(title=f'Bài {value or "trống"}', subject=self.subject, author=value,
                                       status=Post.Status.PUBLISHED)
            content, article = self._article_ld(post)
            self.assertEqual(article['author']['@type'], 'Organization')
            self.assertEqual(article['author']['name'], 'Đội ngũ eApp.vn')
            self.assertEqual(article['author']['url'], 'https://eapp.vn/')
            self.assertIn('<meta name="author" content="Đội ngũ eApp.vn">', content)
            self.assertIn('class="article-author"', content)

    def test_named_author_stays_person(self):
        post = Post.objects.create(title='Bài có tên người', subject=self.subject, author='Nguyễn Văn A',
                                   status=Post.Status.PUBLISHED)
        content, article = self._article_ld(post)
        self.assertEqual(article['author'], {'@type': 'Person', 'name': 'Nguyễn Văn A'})
        self.assertNotIn('class="article-author"', content)
