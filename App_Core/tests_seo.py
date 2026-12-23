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

    def test_home_faq_matches_structured_data(self):
        content = self.get('/')
        nodes = {n['@type']: n for d in _json_ld(content) for n in d.get('@graph', [d])}
        self.assertEqual(nodes['CollectionPage']['dateModified'][:10], self.post.published_at.date().isoformat())
        self.assertTrue(nodes['WebSite']['publisher']['sameAs'])
        visible = html.unescape(content.split('home-faq')[1])
        self.assertEqual(len(nodes['FAQPage']['mainEntity']), 4)
        for item in nodes['FAQPage']['mainEntity']:
            self.assertIn(item['name'], visible)
            self.assertIn(item['acceptedAnswer']['text'], visible)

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


@override_settings(STORAGES=PLAIN_STORAGES, SECURE_PROXY_SSL_HEADER=('HTTP_X_FORWARDED_PROTO', 'https'))
class ThinPostNoindexTests(TestCase):
    """SEO-11 (quyết định 21/12/2026): bài dưới 400 từ có noindex và không vào sitemap."""

    def setUp(self):
        from App_Post.models import PostContent
        self.subject = Subject.objects.create(title='Tin tức công nghệ')
        self.thin = Post.objects.create(title='Bài ngắn', subject=self.subject, status=Post.Status.PUBLISHED)
        PostContent.objects.update_or_create(post=self.thin, defaults={'content': '<p>' + 'chữ ' * 120 + '</p>'})
        self.long = Post.objects.create(title='Bài dài', subject=self.subject, status=Post.Status.PUBLISHED)
        PostContent.objects.update_or_create(post=self.long, defaults={'content': '<p>' + 'chữ ' * 450 + '</p>'})

    def test_thin_post_is_noindex(self):
        content = self.client.get(self.thin.get_absolute_url()).content.decode()
        self.assertIn('<meta name="robots" content="noindex, follow">', content)

    def test_long_post_is_indexed(self):
        content = self.client.get(self.long.get_absolute_url()).content.decode()
        self.assertIn('<meta name="robots" content="index, follow">', content)

    def test_sitemap_skips_thin_post(self):
        content = self.client.get('/sitemap.xml').content.decode()
        self.assertIn(self.long.get_absolute_url(), content)
        self.assertNotIn(self.thin.get_absolute_url(), content)


class SeoTitleMigrationTests(TestCase):
    def test_fill_only_empty_seo_titles(self):
        import importlib
        from django.apps import apps
        mig = importlib.import_module('App_Post.migrations.0005_fill_seo_titles')
        slug, title = next(iter(mig.SEO_TITLES.items()))
        post = Post.objects.create(title='Bài landing page 7 khối')
        Post.objects.filter(pk=post.pk).update(slug=slug)
        kept = Post.objects.create(title='Bài Google Ads', seo_title='Tự đặt')
        slug2 = list(mig.SEO_TITLES)[1]
        Post.objects.filter(pk=kept.pk).update(slug=slug2)
        mig.fill(apps, None)
        self.assertEqual(Post.objects.get(pk=post.pk).seo_title, title)
        self.assertEqual(Post.objects.get(pk=kept.pk).seo_title, 'Tự đặt')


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
