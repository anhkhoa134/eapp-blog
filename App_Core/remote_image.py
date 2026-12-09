"""Tải ảnh từ URL do agent gửi (``image_url``) mà không mở đường SSRF.

- Chỉ ``https``, cổng 443.
- Phân giải DNS rồi từ chối nếu BẤT KỲ địa chỉ nào không phải IP công cộng (loopback, private, link-local
  như 169.254.169.254, multicast, reserved...). Kết nối thẳng tới đúng IP đã kiểm tra (chống DNS rebinding),
  vẫn kiểm chứng chỉ TLS theo tên miền.
- Theo tối đa 3 lần chuyển hướng, mỗi lần kiểm tra lại từ đầu.
- Timeout, giới hạn dung lượng, và phải mở được bằng Pillow (đúng là ảnh).
"""
import http.client
import ipaddress
import io
import os
import socket
import ssl
from urllib.parse import urljoin, urlsplit

from django.conf import settings
from django.core.files.uploadedfile import SimpleUploadedFile
from PIL import Image, UnidentifiedImageError

MAX_REMOTE_IMAGE_BYTES = 10 * 1024 * 1024
TIMEOUT_SECONDS = 10
MAX_REDIRECTS = 3
ALLOWED_FORMATS = {'JPEG': 'jpg', 'PNG': 'png', 'WEBP': 'webp', 'GIF': 'gif'}


class RemoteImageError(ValueError):
    pass


def _public_ips(host):
    try:
        infos = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
    except (socket.gaierror, UnicodeError):
        raise RemoteImageError(f'Không phân giải được tên miền {host}.')
    ips = []
    for info in infos:
        ip = ipaddress.ip_address(info[4][0].split('%', 1)[0])
        if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
            ip = ip.ipv4_mapped
        if not ip.is_global or ip.is_multicast:
            raise RemoteImageError('image_url trỏ tới địa chỉ nội bộ/không công khai, không được phép.')
        ips.append(str(ip))
    if not ips:
        raise RemoteImageError(f'Không phân giải được tên miền {host}.')
    return ips


def validate_image_url(url):
    """Kiểm tra URL, trả về (host, path, ip). Ném RemoteImageError nếu không hợp lệ."""
    parts = urlsplit(url or '')
    if parts.scheme != 'https':
        raise RemoteImageError('image_url phải dùng https.')
    if not parts.hostname or parts.username or parts.password:
        raise RemoteImageError('image_url không hợp lệ.')
    if parts.port not in (None, 443):
        raise RemoteImageError('image_url chỉ được dùng cổng 443.')
    try:
        ipaddress.ip_address(parts.hostname)
    except ValueError:
        pass
    else:
        raise RemoteImageError('image_url phải dùng tên miền, không dùng địa chỉ IP.')
    ip = _public_ips(parts.hostname)[0]
    path = parts.path or '/'
    if parts.query:
        path += '?' + parts.query
    return parts.hostname, path, ip


class _PinnedHTTPSConnection(http.client.HTTPSConnection):
    """Kết nối tới IP đã kiểm tra nhưng SNI/chứng chỉ/Host theo tên miền."""

    def __init__(self, host, ip, **kwargs):
        super().__init__(host, 443, context=ssl.create_default_context(), **kwargs)
        self._pinned_ip = ip

    def connect(self):
        sock = socket.create_connection((self._pinned_ip, 443), self.timeout)
        self.sock = self._context.wrap_socket(sock, server_hostname=self.host)


def max_image_bytes():
    return getattr(settings, 'API_MAX_IMAGE_BYTES', MAX_REMOTE_IMAGE_BYTES)


def _download(url):
    limit = max_image_bytes()
    for _ in range(MAX_REDIRECTS + 1):
        host, path, ip = validate_image_url(url)
        conn = _PinnedHTTPSConnection(host, ip, timeout=TIMEOUT_SECONDS)
        try:
            conn.request('GET', path, headers={'User-Agent': 'eAppBlog-API/1.0', 'Accept': 'image/*'})
            response = conn.getresponse()
            if response.status in (301, 302, 303, 307, 308):
                location = response.getheader('Location')
                if not location:
                    raise RemoteImageError('Chuyển hướng không có Location.')
                url = urljoin(url, location)
                continue
            if response.status != 200:
                raise RemoteImageError(f'Tải ảnh thất bại (HTTP {response.status}).')
            length = response.getheader('Content-Length')
            if length and length.isdigit() and int(length) > limit:
                raise RemoteImageError('Ảnh vượt quá dung lượng cho phép.')
            data = response.read(limit + 1)
            if len(data) > limit:
                raise RemoteImageError('Ảnh vượt quá dung lượng cho phép.')
            return url, data
        except (OSError, http.client.HTTPException) as exc:
            raise RemoteImageError(f'Không tải được ảnh: {exc.__class__.__name__}.')
        finally:
            conn.close()
    raise RemoteImageError('Quá nhiều lần chuyển hướng.')


def image_file_from_bytes(data, name_hint='image'):
    """Kiểm tra bytes là ảnh hợp lệ, trả về file upload để gán vào ImageField/FileField."""
    try:
        with Image.open(io.BytesIO(data)) as img:
            fmt = img.format
            img.verify()
    except (UnidentifiedImageError, Image.DecompressionBombError, OSError, ValueError, SyntaxError):
        raise RemoteImageError('Tệp không phải ảnh hợp lệ.')
    if fmt not in ALLOWED_FORMATS:
        raise RemoteImageError('Chỉ nhận ảnh JPEG, PNG, WebP hoặc GIF.')
    base = os.path.splitext(os.path.basename(name_hint))[0][:80] or 'image'
    return SimpleUploadedFile(f'{base}.{ALLOWED_FORMATS[fmt]}', data, content_type=f'image/{ALLOWED_FORMATS[fmt]}')


def fetch_remote_image(url):
    """Tải ``url`` và trả về file upload (ảnh đã kiểm tra). Ném RemoteImageError nếu không được."""
    final_url, data = _download(url)
    return image_file_from_bytes(data, urlsplit(final_url).path or 'image')
