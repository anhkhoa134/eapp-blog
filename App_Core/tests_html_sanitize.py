from django.test import SimpleTestCase, TestCase

from App_Core.html_sanitize import media_embed_src, sanitize_rich_html
from App_Core.markdown import markdown_to_html
from App_Core.publishing import PublishStatus
from App_Post.models import Post, PostContent, Subject

# HTML giống CKEditor 5 sinh ra với toolbar 'default' trong settings.
CKEDITOR_HTML = (
    '<h2 style="text-align:center;">Tiêu đề</h2>'
    '<p style="text-align:justify;"><span style="background-color:hsl(60,75%,60%);color:hsl(0,75%,60%);'
    "font-family:'Courier New', Courier, monospace;font-size:18px;\">Chữ màu</span> "
    '<strong>đậm</strong> <i>nghiêng</i> <u>gạch dưới</u> <s>gạch ngang</s> '
    '<a target="_blank" rel="noopener noreferrer" href="https://example.com/">link</a></p>'
    '<ul><li>một</li></ul><ol><li>hai</li></ol><blockquote><p>trích dẫn</p></blockquote>'
    '<figure class="image image_resized image-style-align-left" style="width:50%;">'
    '<img style="aspect-ratio:800/600;" src="/media/1/photo.webp" alt="ảnh" width="800" height="600">'
    '<figcaption>chú thích</figcaption></figure>'
    '<figure class="table" style="width:80%;"><table class="ck-table-resized" style="background-color:#eeeeee;border:1px solid #000000;">'
    '<colgroup><col style="width:30%;"><col style="width:70%;"></colgroup>'
    '<thead><tr><th colspan="2" style="text-align:center;">Đầu bảng</th></tr></thead>'
    '<tbody><tr><td rowspan="2" style="vertical-align:top;">1</td><td>2</td></tr></tbody></table></figure>'
)

XSS_HTML = (
    '<p onclick="alert(1)">a</p><script>alert(1)</script><iframe src="https://evil"></iframe>'
    '<a href="javascript:alert(1)">x</a><img src="x" onerror="alert(1)">'
    '<span style="position:fixed;color:red;background-image:url(https://evil)">y</span>'
    '<span style="color:expression(alert(1))">z</span><div class="evil">w</div>'
)


class SanitizeRichHtmlTests(SimpleTestCase):
    def test_keeps_ckeditor_formatting_unchanged(self):
        self.assertEqual(sanitize_rich_html(CKEDITOR_HTML), CKEDITOR_HTML)

    def test_removes_scripts_handlers_and_unsafe_urls(self):
        cleaned = sanitize_rich_html(XSS_HTML)
        for needle in ('onclick', 'onerror', '<script', 'alert(1)</', '<iframe', 'javascript:', 'position', 'url(', 'expression', 'evil'):
            self.assertNotIn(needle, cleaned)
        self.assertIn('<div>w</div>', cleaned)  # div được giữ (để mang video) nhưng mất class lạ
        self.assertIn('<span style="color:red;">y</span>', cleaned)
        self.assertIn('<a>x</a>', cleaned)
        self.assertIn('w', cleaned)

    def test_size_styles_only_on_images_and_tables(self):
        cleaned = sanitize_rich_html('<p style="width:10px;text-align:right;">a</p>')
        self.assertEqual(cleaned, '<p style="text-align:right;">a</p>')

    def test_is_idempotent_and_handles_empty(self):
        once = sanitize_rich_html(XSS_HTML)
        self.assertEqual(sanitize_rich_html(once), once)
        self.assertEqual(sanitize_rich_html(''), '')
        self.assertIsNone(sanitize_rich_html(None))



YOUTUBE_SRC = 'https://www.youtube-nocookie.com/embed/dQw4w9WgXcQ'


class ContentBlockTests(SimpleTestCase):
    """Khối code, hộp callout, video nhúng (nút codeBlock / style / mediaEmbed của CKEditor)."""

    def test_code_block_keeps_language_and_text(self):
        html = '<pre><code class="language-python">if a &lt; b:\n    print("&lt;b&gt;")</code></pre><p><code>x</code></p>'
        self.assertEqual(sanitize_rich_html(html), html)
        cleaned = sanitize_rich_html('<pre class="x"><code class="language-python evil">a</code></pre>')
        self.assertEqual(cleaned, '<pre><code class="language-python">a</code></pre>')

    def test_callout_classes_only_known_kinds(self):
        html = '<blockquote class="callout callout-warning"><p>Chú ý</p></blockquote>'
        self.assertEqual(sanitize_rich_html(html), html)
        cleaned = sanitize_rich_html('<blockquote class="callout callout-purple x"><p>a</p></blockquote>')
        self.assertEqual(cleaned, '<blockquote class="callout"><p>a</p></blockquote>')

    def test_ckeditor_media_output_is_rebuilt_from_url(self):
        # CKEditor previewsInData: iframe gửi lên bị bỏ, iframe mới dựng từ data-oembed-url.
        html = (
            '<figure class="media"><div data-oembed-url="https://www.youtube.com/watch?v=dQw4w9WgXcQ&amp;t=1m30s">'
            '<div style="position: relative; padding-bottom: 56%; height: 0;">'
            '<iframe src="https://evil.example/x" style="position:absolute" onload="alert(1)" allowfullscreen=""></iframe>'
            '</div></div></figure>'
        )
        cleaned = sanitize_rich_html(html)
        self.assertIn(f'src="{YOUTUBE_SRC}?start=90"', cleaned)
        self.assertIn('referrerpolicy="strict-origin-when-cross-origin"', cleaned)
        self.assertIn('data-oembed-url="https://www.youtube.com/watch?v=dQw4w9WgXcQ&amp;t=1m30s"', cleaned)
        for needle in ('evil', 'onload', 'position'):
            self.assertNotIn(needle, cleaned)
        self.assertEqual(cleaned.count('<iframe'), 1)
        self.assertEqual(sanitize_rich_html(cleaned), cleaned)

    def test_oembed_tag_and_vimeo(self):
        cleaned = sanitize_rich_html('<figure class="media"><oembed url="https://vimeo.com/76979871"></oembed></figure>')
        self.assertIn('src="https://player.vimeo.com/video/76979871?dnt=1"', cleaned)
        self.assertNotIn('<oembed', cleaned)

    def test_untrusted_iframes_and_urls_are_dropped(self):
        cleaned = sanitize_rich_html(
            f'<iframe src="{YOUTUBE_SRC}"></iframe>'
            '<figure class="media"><oembed url="javascript:alert(1)"></oembed></figure>'
            '<figure class="media"><oembed url="https://example.com/v?a=1&amp;b=2"></oembed></figure>'
        )
        self.assertNotIn('<iframe', cleaned)
        self.assertNotIn('javascript', cleaned)
        self.assertIn('<a href="https://example.com/v?a=1&amp;b=2" rel="noopener noreferrer" target="_blank">', cleaned)

    def test_media_embed_src_variants(self):
        for url in ('https://youtu.be/dQw4w9WgXcQ', 'https://m.youtube.com/watch?v=dQw4w9WgXcQ&list=x',
                    'https://www.youtube.com/shorts/dQw4w9WgXcQ', 'https://www.youtube.com/embed/dQw4w9WgXcQ'):
            self.assertEqual(media_embed_src(url), (YOUTUBE_SRC, 'YouTube'), url)
        self.assertEqual(media_embed_src('https://youtu.be/dQw4w9WgXcQ?t=42')[0], f'{YOUTUBE_SRC}?start=42')
        for url in ('https://www.youtube.com/watch?v=bad', 'https://evil.com/watch?v=dQw4w9WgXcQ',
                    'ftp://youtu.be/dQw4w9WgXcQ', 'https://vimeo.com/abc', ''):
            self.assertIsNone(media_embed_src(url), url)


class MarkdownBlockTests(SimpleTestCase):
    def test_fenced_code(self):
        html = markdown_to_html('```python\nx = "<b>"\n```')
        self.assertEqual(html, '<pre><code class="language-python">x = "&lt;b&gt;"\n</code></pre>\n')

    def test_github_style_callouts(self):
        html = markdown_to_html('> [!WARNING]\n> Tắt nguồn **trước**.\n\n> [!tip] Một dòng\n\n> Trích dẫn')
        self.assertIn('<blockquote class="callout callout-warning">\n<p>Tắt nguồn <strong>trước</strong>.</p>', html)
        self.assertIn('<blockquote class="callout callout-tip">\n<p>Một dòng</p>', html)
        self.assertIn('<blockquote>\n<p>Trích dẫn</p>', html)
        self.assertNotIn('[!', html)

    def test_video_link_paragraph_becomes_embed(self):
        html = markdown_to_html('Xem:\n\nhttps://youtu.be/dQw4w9WgXcQ\n\n<https://vimeo.com/76979871>\n\nhttps://example.com/x')
        self.assertIn(f'src="{YOUTUBE_SRC}"', html)
        self.assertIn('src="https://player.vimeo.com/video/76979871?dnt=1"', html)
        self.assertIn('<p>https://example.com/x</p>', html)
        # link video nằm giữa câu thì giữ là chữ/link, không nhúng
        self.assertNotIn('<iframe', markdown_to_html('Xem https://youtu.be/dQw4w9WgXcQ nhé'))

class RichContentSaveTests(TestCase):
    def setUp(self):
        self.subject = Subject.objects.create(title='Tin tức')
        self.post = Post.objects.create(
            title='Bài viết', subject=self.subject, status=PublishStatus.PUBLISHED,
        )

    def test_postcontent_save_sanitizes_html(self):
        content = self.post.postcontent
        content.content = CKEDITOR_HTML + XSS_HTML
        content.save()

        stored = PostContent.objects.values_list('content', flat=True).get(pk=content.pk)
        self.assertEqual(stored, CKEDITOR_HTML + sanitize_rich_html(XSS_HTML))

    def test_post_detail_renders_sanitized_content(self):
        content = self.post.postcontent
        content.content = CKEDITOR_HTML + '<script>alert("xss")</script>'
        content.save()

        response = self.client.get(self.post.get_absolute_url())

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'image-style-align-left')
        self.assertNotContains(response, 'alert("xss")')
