"""Làm sạch HTML soạn bằng CKEditor 5 trước khi lưu vào DB.

Template render các trường này bằng ``|safe`` (``post.postcontent.content``,
``product.productspecification*.specification``), nên mọi HTML lưu vào DB phải
được làm sạch trước. Whitelist bám theo toolbar ``CKEDITOR_5_CONFIGS['default']``
trong ``Project/settings.py``: heading, căn lề, đậm/nghiêng/gạch, link, font
(family/size/màu/nền), danh sách, trích dẫn, ảnh upload, bảng (kèm thuộc tính
bảng/ô), khối code, hộp callout (blockquote.callout-*), video nhúng YouTube/Vimeo.

Video: iframe gửi lên KHÔNG được tin. Chỉ đọc URL (``<oembed url>`` hoặc
``div[data-oembed-url]`` do CKEditor mediaEmbed sinh ra), nhận diện YouTube/Vimeo
và tự dựng iframe chuẩn (xem ``_render_media``). URL khác thành link thường.

Dùng:
    sanitize_rich_html(html)                          # 1 chuỗi
    sanitize_model_rich_fields(instance, ['content']) # mọi cột ngôn ngữ của trường
"""
import re
from html import escape
from urllib.parse import parse_qs, urlparse

import nh3
from bs4 import BeautifulSoup

ALLOWED_TAGS = {
    'h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'p', 'br',
    'strong', 'b', 'em', 'i', 'u', 's', 'span',
    'a', 'ul', 'ol', 'li', 'blockquote',
    'img', 'figure', 'figcaption',
    'table', 'caption', 'colgroup', 'col', 'thead', 'tbody', 'tfoot', 'tr', 'th', 'td',
    'pre', 'code',               # khối code / code inline
    'div', 'oembed',             # video nhúng: chỉ để mang URL, iframe được dựng lại sau
}

# Thẻ bị xoá luôn cả nội dung bên trong (thay vì chỉ bỏ thẻ, giữ chữ).
CLEAN_CONTENT_TAGS = {'script', 'style', 'iframe', 'object', 'embed', 'noscript', 'template', 'svg', 'math'}

ALLOWED_ATTRIBUTES = {
    '*': {'style', 'class'},
    'a': {'href', 'target', 'rel'},
    'img': {'src', 'alt', 'width', 'height'},
    'ol': {'start'},
    'col': {'span'},
    'th': {'colspan', 'rowspan', 'scope'},
    'td': {'colspan', 'rowspan'},
    'div': {'data-oembed-url'},
    'oembed': {'url'},
}

# Chỉ các scheme này được giữ trong href/src; URL tương đối (/media/...) vẫn hợp lệ.
# javascript:, data:, vbscript: ... bị loại.
URL_SCHEMES = {'http', 'https', 'mailto', 'tel'}

# Thuộc tính CSS dùng chung cho mọi thẻ (căn lề, font, màu do toolbar sinh ra).
TEXT_STYLE_PROPERTIES = {'text-align', 'color', 'background-color', 'font-size', 'font-family'}

# Kích thước ảnh/bảng (resize ảnh, tableProperties, tableCellProperties, độ rộng cột).
SIZE_STYLE_PROPERTIES = {'width', 'height'}
TABLE_STYLE_PROPERTIES = {
    'border', 'border-style', 'border-color', 'border-width',
    'padding', 'vertical-align', 'float',
}
SIZED_TAGS = {'img', 'figure', 'table', 'col', 'td', 'th'}
TABLE_TAGS = {'figure', 'table', 'td', 'th'}

# Màu/font/size của dấu đầu dòng (CKEditor list item formatting).
LIST_MARKER_STYLE_PROPERTIES = {
    '--ck-content-list-marker-color',
    '--ck-content-list-marker-font-family',
    '--ck-content-list-marker-font-size',
}

ALLOWED_CLASS_PATTERNS = [
    re.compile(p) for p in (
        r'image', r'image-inline', r'image_resized', r'image-style-[a-z0-9-]+',
        r'table', r'ck-table-resized',
        r'text-(tiny|small|big|huge)',
        r'marker-[a-z0-9-]+', r'pen-[a-z0-9-]+',
        r'ck-list-marker-[a-z0-9-]+',
        r'media',                                  # figure.media (video)
        r'language-[a-z0-9+#-]{1,30}',             # <code class="language-python">
        r'callout', r'callout-(info|tip|warning|danger)',
    )
]

ALLOWED_LINK_TARGETS = {'_blank', '_self'}
ALLOWED_LINK_RELS = {'noopener', 'noreferrer', 'nofollow', 'ugc', 'sponsored'}

# Giá trị CSS không được chứa các chuỗi có thể nạp tài nguyên/thực thi.
_UNSAFE_CSS_VALUE = re.compile(r'url\s*\(|expression\s*\(|javascript:|vbscript:|@import|\\|/\*|[<>{}]', re.I)
_DIMENSION = re.compile(r'^\d+(\.\d+)?(px|%)?$')


def _allowed_style_properties(tag):
    allowed = set(TEXT_STYLE_PROPERTIES)
    if tag in SIZED_TAGS:
        allowed |= SIZE_STYLE_PROPERTIES
    if tag in TABLE_TAGS:
        allowed |= TABLE_STYLE_PROPERTIES
    if tag == 'img':
        allowed.add('aspect-ratio')
    if tag == 'li':
        allowed |= LIST_MARKER_STYLE_PROPERTIES
    return allowed


def _filter_style(tag, value):
    allowed = _allowed_style_properties(tag)
    kept = []
    for declaration in value.split(';'):
        if ':' not in declaration:
            continue
        prop, val = declaration.split(':', 1)
        prop = prop.strip().lower()
        val = val.strip()
        if not val or prop not in allowed or _UNSAFE_CSS_VALUE.search(val):
            continue
        kept.append(f'{prop}:{val}')
    return ';'.join(kept) + ';' if kept else None


def _filter_class(value):
    kept = [c for c in value.split() if any(p.fullmatch(c) for p in ALLOWED_CLASS_PATTERNS)]
    return ' '.join(kept) or None


def _attribute_filter(tag, attr, value):
    if attr == 'style':
        return _filter_style(tag, value)
    if attr == 'class':
        return _filter_class(value)
    if tag == 'a' and attr == 'target':
        return value if value in ALLOWED_LINK_TARGETS else None
    if tag == 'a' and attr == 'rel':
        rels = [r for r in value.lower().split() if r in ALLOWED_LINK_RELS]
        return ' '.join(rels) or None
    if attr in {'width', 'height'}:
        return value if _DIMENSION.match(value.strip()) else None
    if attr in {'colspan', 'rowspan', 'span', 'start'}:
        return value if value.strip().isdigit() else None
    return value


def sanitize_rich_html(html):
    """Trả về HTML đã làm sạch theo whitelist của toolbar CKEditor."""
    if not html:
        return html
    cleaned = nh3.clean(
        html,
        tags=ALLOWED_TAGS,
        clean_content_tags=CLEAN_CONTENT_TAGS,
        attributes=ALLOWED_ATTRIBUTES,
        attribute_filter=_attribute_filter,
        url_schemes=URL_SCHEMES,
        link_rel=None,
        strip_comments=True,
    )
    if 'oembed' in cleaned:  # <oembed url> hoặc data-oembed-url
        cleaned = _rebuild_media(cleaned)
    return cleaned


# ---------------------------------------------------------------- video nhúng

_YOUTUBE_HOSTS = {'youtube.com', 'www.youtube.com', 'm.youtube.com', 'music.youtube.com',
                  'youtube-nocookie.com', 'www.youtube-nocookie.com'}
_YOUTUBE_ID = re.compile(r'^[A-Za-z0-9_-]{11}$')
_VIMEO_HOSTS = {'vimeo.com', 'www.vimeo.com', 'player.vimeo.com'}
_TIME = re.compile(r'^(?:(\d+)h)?(?:(\d+)m)?(?:(\d+)s?)?$')


def _seconds(value):
    match = _TIME.match((value or '').strip())
    if not match or not any(match.groups()):
        return 0
    h, m, sec = (int(g or 0) for g in match.groups())
    return h * 3600 + m * 60 + sec


def media_embed_src(url):
    """URL video (YouTube/Vimeo) -> (src iframe, tên nhà cung cấp); URL khác -> None."""
    try:
        parsed = urlparse((url or '').strip())
    except ValueError:
        return None
    if parsed.scheme not in ('http', 'https'):
        return None
    host = (parsed.hostname or '').lower()
    parts = [p for p in parsed.path.split('/') if p]
    query = parse_qs(parsed.query)

    if host in _YOUTUBE_HOSTS or host == 'youtu.be':
        video_id = None
        if host == 'youtu.be' and parts:
            video_id = parts[0]
        elif parts[:1] == ['watch']:
            video_id = (query.get('v') or [None])[0]
        elif len(parts) >= 2 and parts[0] in ('embed', 'shorts', 'live', 'v'):
            video_id = parts[1]
        if not video_id or not _YOUTUBE_ID.match(video_id):
            return None
        start = _seconds((query.get('t') or query.get('start') or [''])[0])
        src = f'https://www.youtube-nocookie.com/embed/{video_id}'
        return (f'{src}?start={start}' if start else src), 'YouTube'

    if host in _VIMEO_HOSTS:
        ids = [p for p in parts if p.isdigit()]
        if not ids:
            return None
        video_id = ids[0]
        after = parts[parts.index(video_id) + 1:] if video_id in parts else []
        private_hash = (query.get('h') or [after[0] if after and re.fullmatch(r'[0-9a-f]{6,20}', after[0]) else ''])[0]
        src = f'https://player.vimeo.com/video/{video_id}?dnt=1'
        if private_hash and re.fullmatch(r'[0-9a-f]{6,20}', private_hash):
            src += f'&h={private_hash}'
        return src, 'Vimeo'
    return None


def _render_media(url):
    """HTML chuẩn cho một video; CKEditor đọc lại được (div[data-oembed-url])."""
    embed = media_embed_src(url)
    if embed is None:
        if urlparse(url or '').scheme in ('http', 'https'):
            safe = escape(url, quote=True)
            return f'<p><a href="{safe}" target="_blank" rel="noopener noreferrer">{safe}</a></p>'
        return ''
    src, provider = embed
    return (
        f'<figure class="media"><div data-oembed-url="{escape(url, quote=True)}" class="media-embed">'
        f'<iframe src="{escape(src, quote=True)}" title="{provider} video" loading="lazy" '
        'referrerpolicy="strict-origin-when-cross-origin" '
        'allow="accelerometer; clipboard-write; encrypted-media; gyroscope; picture-in-picture; fullscreen" '
        'allowfullscreen></iframe></div></figure>'
    )


def _rebuild_media(html):
    soup = BeautifulSoup(html, 'html.parser')
    nodes = soup.select('[data-oembed-url], oembed')
    if not nodes:
        return html
    for node in nodes:
        if node.decomposed or node.parent is None:
            continue
        url = node.get('data-oembed-url') or node.get('url') or ''
        target = node
        figure = node.find_parent('figure')
        if figure is not None and 'media' in (figure.get('class') or []):
            target = figure
        target.replace_with(BeautifulSoup(_render_media(url), 'html.parser'))
    return str(soup)


def rich_field_columns(model, field_name):
    """Tên các cột lưu trường ``field_name``: cột gốc + mọi cột dịch (content_vi, content_en...)."""
    columns = []
    for field in model._meta.concrete_fields:
        if field.name == field_name or getattr(field, 'translated_field', None) is not None and field.translated_field.name == field_name:
            columns.append(field.attname)
    return columns


def sanitize_model_rich_fields(instance, field_names):
    """Làm sạch tại chỗ mọi cột ngôn ngữ của các trường rich text trên ``instance``.

    Ghi thẳng vào ``instance.__dict__`` để không đi qua descriptor của
    modeltranslation (descriptor chỉ đọc/ghi cột của ngôn ngữ đang kích hoạt).
    Trả về danh sách cột đã thay đổi.
    """
    changed = []
    for field_name in field_names:
        for column in rich_field_columns(type(instance), field_name):
            value = instance.__dict__.get(column)
            if not value:
                continue
            cleaned = sanitize_rich_html(value)
            if cleaned != value:
                instance.__dict__[column] = cleaned
                changed.append(column)
    return changed
