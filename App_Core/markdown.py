"""Chuyển Markdown (agent/LLM viết) thành HTML cho CKEditor, rồi làm sạch như HTML thường.

HTML thô trong Markdown bị tắt (``html=False``: ``<script>`` thành chữ thường), link ``javascript:`` bị
markdown-it loại; kết quả vẫn đi qua ``sanitize_rich_html`` cho chắc.

Thêm so với CommonMark:
- bảng, gạch ngang (GFM); khối code ```python ... ``` thành <pre><code class="language-python">;
- callout kiểu GitHub: ``> [!NOTE]`` / ``[!TIP]`` / ``[!IMPORTANT]`` / ``[!WARNING]`` / ``[!CAUTION]``
  thành ``<blockquote class="callout callout-...">``;
- video: một đoạn chỉ gồm link YouTube/Vimeo thành video nhúng.
"""
import re
from html import escape, unescape

from markdown_it import MarkdownIt

from App_Core.html_sanitize import media_embed_src, sanitize_rich_html

_md = MarkdownIt('commonmark', {'html': False, 'linkify': False, 'typographer': False}).enable(['table', 'strikethrough'])

CALLOUT_KINDS = {
    'NOTE': 'info',
    'IMPORTANT': 'info',
    'TIP': 'tip',
    'WARNING': 'warning',
    'CAUTION': 'danger',
}
_CALLOUT = re.compile(r'<blockquote>\s*<p>\[!(' + '|'.join(CALLOUT_KINDS) + r')\][ \t]*(?:<br\s*/?>)?\n?', re.I)
_EMPTY_P = re.compile(r'<p>\s*</p>\n?')
_VIDEO_PARAGRAPH = re.compile(r'<p>(?:<a href="([^"]+)">[^<]*</a>|(https?://[^\s<]+))</p>')


def _callout(match):
    kind = CALLOUT_KINDS[match.group(1).upper()]
    return f'<blockquote class="callout callout-{kind}">\n<p>'


def _video(match):
    url = unescape(match.group(1) or match.group(2))
    if media_embed_src(url) is None:
        return match.group(0)
    return f'<figure class="media"><oembed url="{escape(url, quote=True)}"></oembed></figure>'


def markdown_to_html(text):
    if not text:
        return ''
    html = _md.render(text)
    html = _EMPTY_P.sub('', _CALLOUT.sub(_callout, html))
    html = _VIDEO_PARAGRAPH.sub(_video, html)
    return sanitize_rich_html(html)
