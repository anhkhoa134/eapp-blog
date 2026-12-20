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


@override_settings(STORAGES=PLAIN_STORAGES, SECURE_PROXY_SSL_HEADER=('HTTP_X_FORWARDED_PROTO', 'https'))
class BlogTitleLengthTests(TestCase):
    """SEO-06 (QA 16/12/2026): thẻ <title> bài viết không vượt 60 ký tự khi đã có tiêu đề SEO."""

    def setUp(self):
        self.subject = Subject.objects.create(title='Giải pháp cho doanh nghiệp')

    def _title(self, post):
        content = self.client.get(post.get_absolute_url()).content.decode()
        return html.unescape(re.search(r'<title>(.*?)</title>', content, re.S).group(1).strip()), content

    def test_short_title_keeps_brand_suffix(self):
        post = Post.objects.create(title='Chọn máy POS cho quán', subject=self.subject, status=Post.Status.PUBLISHED)
        title, _ = self._title(post)
        self.assertEqual(title, 'Chọn máy POS cho quán | eApp Blog')

    def test_seo_title_replaces_long_title_and_drops_suffix_when_needed(self):
        post = Post.objects.create(
            title='Thiết kế landing page chuyển đổi cao cho dịch vụ và cửa hàng nhỏ năm 2026: Cấu trúc 7 khối',
            seo_title='Landing page chuyển đổi cao: cấu trúc 7 khối cho shop nhỏ',
            subject=self.subject, status=Post.Status.PUBLISHED,
        )
        title, content = self._title(post)
        self.assertEqual(title, 'Landing page chuyển đổi cao: cấu trúc 7 khối cho shop nhỏ')
        self.assertLessEqual(len(title), 60)
        self.assertIn('<meta property="og:title" content="Landing page chuyển đổi cao: cấu trúc 7 khối cho shop nhỏ">', content)
        # H1 vẫn giữ tiêu đề đầy đủ
        self.assertIn(post.title, html.unescape(content))

    def test_long_title_without_seo_title_drops_suffix(self):
        post = Post.objects.create(title='A' * 80, subject=self.subject, status=Post.Status.PUBLISHED)
        title, _ = self._title(post)
        self.assertEqual(title, 'A' * 80)
