"""HTTP client cho REST API của cửa hàng (`/api/v1/`).

Mọi lỗi HTTP/mạng được đổi thành `ApiError` với thông điệp dễ hiểu cho agent (kèm gợi ý xử lý).
"""
from __future__ import annotations

import json
import mimetypes
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

import httpx
from mcp.server.mcpserver.exceptions import ToolError

API_PREFIX = '/api/v1'
DEFAULT_TIMEOUT = 30.0
UPLOAD_TIMEOUT = 120.0
MAX_UPLOAD_BYTES = 10 * 1024 * 1024  # ảnh tải về từ URL / đọc từ file cục bộ: tối đa 10 MB
MAX_LIST_PAGES = 20  # list_subjects/list_categories/list_attributes đi theo `next` tối đa chừng này trang
ALLOWED_UPLOAD_SUFFIXES = {'.jpg', '.jpeg', '.png', '.gif', '.webp', '.avif', '.svg'}

TOKEN_HINT = (
    "Set BLOG_API_TOKEN to an agent token. Create one on the server with "
    "`python manage.py create_agent_token <username> --groups <group>` "
    "(or `--rotate` if it was lost/leaked)."
)


class ApiError(ToolError):
    """Lỗi gọi API, `str(err)` là thông điệp đưa thẳng cho agent đọc.

    Là `ToolError` nên MCP trả `is_error=True` kèm thông điệp này (lỗi "lường trước", không phải crash).
    """

    def __init__(self, message: str, status_code: int | None = None, data: Any = None):
        super().__init__(message)
        self.status_code = status_code
        self.data = data


@dataclass(frozen=True)
class Settings:
    base_url: str  # đã chuẩn hoá, kết thúc bằng /api/v1
    token: str

    @classmethod
    def from_env(cls) -> 'Settings':
        raw = os.environ.get('BLOG_API_BASE_URL', '').strip()
        token = os.environ.get('BLOG_API_TOKEN', '').strip()
        if not raw:
            raise ApiError("BLOG_API_BASE_URL is not set (e.g. https://shop.example.com or http://127.0.0.1:8000).")
        if not token:
            raise ApiError(f"BLOG_API_TOKEN is not set. {TOKEN_HINT}")
        return cls(base_url=normalize_base_url(raw), token=token)


def normalize_base_url(raw: str) -> str:
    """`https://x.vn`, `https://x.vn/`, `https://x.vn/api/v1/` -> `https://x.vn/api/v1`."""
    url = raw.strip().rstrip('/')
    parsed = urlparse(url)
    if parsed.scheme not in ('http', 'https') or not parsed.netloc:
        raise ApiError(f"BLOG_API_BASE_URL must be an http(s) URL, got {raw!r}.")
    if not url.endswith(API_PREFIX):
        url += API_PREFIX
    return url


def _detail_text(data: Any) -> str:
    """Rút thông điệp từ body lỗi kiểu DRF: {"detail": "..."} hoặc {"field": ["msg"]} hoặc ["msg"]."""
    if data is None:
        return ''
    if isinstance(data, str):
        return data.strip()[:500]
    if isinstance(data, list):
        return '; '.join(_detail_text(item) for item in data)
    if isinstance(data, dict):
        if set(data) == {'detail'} or ('detail' in data and len(data) <= 2):
            return _detail_text(data['detail'])
        parts = []
        for key, value in data.items():
            text = _detail_text(value)
            parts.append(f"{key}: {text}" if key != 'non_field_errors' else text)
        return '; '.join(parts)
    return str(data)


def error_message(method: str, path: str, status: int, data: Any, headers: httpx.Headers | None = None) -> str:
    detail = _detail_text(data)
    where = f"{method} {path}"
    suffix = f" Server said: {detail}" if detail else ''
    if status == 400:
        return f"Validation error (400) on {where}.{suffix} Fix the listed fields and call again."
    if status == 401:
        return f"Authentication failed (401) on {where}: token missing, invalid or revoked.{suffix} {TOKEN_HINT}"
    if status == 403:
        return (
            f"Permission denied (403) on {where}.{suffix} The agent user lacks the required group/permission "
            "(api_blog_writer, api_shop_writer or api_moderator; publishing needs App_Post.publish_post / "
            "App_Product.publish_product granted by a human). Do not retry: tell the human what is missing. "
            "Call whoami to see current permissions."
        )
    if status == 404:
        if any(part.isdigit() for part in path.split('/')):
            return (
                f"Not found (404): {where}.{suffix} Check the id with the matching list_* tool. If the id is "
                "right, this endpoint may not be deployed on this server yet."
            )
        return f"Not found (404): {where}.{suffix} This endpoint is not deployed on this server (check_contract.py)."
    if status == 405:
        return f"Method not allowed (405) on {where}.{suffix} The server does not support this operation."
    if status == 409:
        return f"Conflict (409) on {where}.{suffix} The object may already exist (e.g. same external_id)."
    if status == 413:
        return f"File too large (413) on {where}.{suffix} Use a smaller/compressed image."
    if status == 415:
        return f"Unsupported media type (415) on {where}.{suffix}"
    if status == 429:
        retry = headers.get('Retry-After') if headers is not None else None
        wait = f" Wait {retry} seconds before retrying." if retry else " Wait a minute before retrying."
        return f"Rate limited (429) on {where}.{wait} Slow down; the default limit is about 120 requests/minute."
    if status >= 500:
        return (
            f"Server error ({status}) on {where}.{suffix} Retry later; if it persists, report it to a human. "
            "Before retrying a create call, check with a list_* tool that the object was not already created."
        )
    return f"HTTP {status} on {where}.{suffix}"


def page_number(url: str | None) -> int | None:
    """Lấy số trang từ URL `next`/`previous` của DRF (`?page=3`); trang 1 thì DRF bỏ hẳn tham số `page`."""
    if not url:
        return None
    values = parse_qs(urlparse(url).query).get('page')
    try:
        return int(values[0]) if values else 1
    except (TypeError, ValueError):
        return None


def simplify_page(data: Any, page: int) -> dict[str, Any]:
    """`{count, next, previous, results}` -> `{count, page, next_page, previous_page, results}`.

    Số trang dễ dùng cho agent hơn URL. Response không phân trang (list thô) vẫn được bọc lại cho đồng nhất.
    """
    if isinstance(data, list):
        return {'count': len(data), 'page': 1, 'next_page': None, 'previous_page': None, 'results': data}
    if isinstance(data, dict) and 'results' in data:
        return {
            'count': data.get('count', len(data['results'])),
            'page': page,
            'next_page': page_number(data.get('next')),
            'previous_page': page_number(data.get('previous')),
            'results': data['results'],
        }
    raise ApiError(f"Unexpected list response shape: {str(data)[:200]}")


def clean_params(params: dict[str, Any]) -> dict[str, Any]:
    """Bỏ giá trị None; bool -> 'true'/'false' (django-filter BooleanFilter)."""
    out = {}
    for key, value in params.items():
        if value is None:
            continue
        out[key] = ('true' if value else 'false') if isinstance(value, bool) else value
    return out


@dataclass
class UploadFile:
    filename: str
    content: bytes
    content_type: str

    def as_httpx(self) -> tuple[str, bytes, str]:
        return (self.filename, self.content, self.content_type)


class BlogApiClient:
    def __init__(self, settings: Settings, transport: httpx.AsyncBaseTransport | None = None):
        self.settings = settings
        self._http = httpx.AsyncClient(
            base_url=settings.base_url,
            headers={
                'Authorization': f'Token {settings.token}',
                'Accept': 'application/json',
                'User-Agent': 'blog-mcp/0.1',
            },
            timeout=DEFAULT_TIMEOUT,
            transport=transport,
            follow_redirects=False,
        )

    async def aclose(self) -> None:
        await self._http.aclose()

    # ---- HTTP cơ bản -------------------------------------------------------------------------------------------

    async def request(
        self,
        method: str,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        json_body: Any = None,
        data: dict[str, Any] | None = None,
        files: list[tuple[str, tuple[str, bytes, str]]] | None = None,
        timeout: float | None = None,
    ) -> Any:
        """Gọi `{base_url}{path}`; trả JSON đã parse (hoặc None khi 204). Lỗi -> ApiError."""
        kwargs: dict[str, Any] = {}
        if params:
            kwargs['params'] = clean_params(params)
        if json_body is not None:
            kwargs['json'] = json_body
        if data is not None:
            kwargs['data'] = data
        if files is not None:
            kwargs['files'] = files
        if timeout is not None:
            kwargs['timeout'] = timeout
        try:
            response = await self._http.request(method, path, **kwargs)
        except httpx.TimeoutException as exc:
            raise ApiError(
                f"Timed out calling {method} {path} ({exc.__class__.__name__}). The server may still have applied "
                "the change: check with a get/list tool before retrying a create call."
            ) from exc
        except httpx.HTTPError as exc:
            raise ApiError(
                f"Cannot reach the API at {self.settings.base_url} ({exc.__class__.__name__}: {exc}). "
                "Check BLOG_API_BASE_URL and that the server is running."
            ) from exc

        body = self._parse_body(response)
        if response.status_code in (301, 302, 303, 307, 308):
            raise ApiError(
                f"Unexpected redirect ({response.status_code}) on {method} {path} to "
                f"{response.headers.get('Location')}. Check BLOG_API_BASE_URL (http vs https, trailing path).",
                response.status_code,
            )
        if response.status_code >= 400:
            raise ApiError(
                error_message(method, path, response.status_code, body, response.headers),
                response.status_code,
                body,
            )
        return body

    @staticmethod
    def _parse_body(response: httpx.Response) -> Any:
        if response.status_code == 204 or not response.content:
            return None
        if 'json' in response.headers.get('Content-Type', ''):
            try:
                return response.json()
            except json.JSONDecodeError:
                pass
        # HTML trang lỗi của Django (vd. 404/500 khi chưa có route) -> không đưa cả trang cho agent.
        text = response.text.strip()
        if text.startswith('<'):
            return None
        return text[:500]

    async def get(self, path: str, params: dict[str, Any] | None = None) -> Any:
        return await self.request('GET', path, params=params)

    async def get_page(self, path: str, params: dict[str, Any], page: int, page_size: int) -> dict[str, Any]:
        data = await self.get(path, {**params, 'page': page, 'page_size': page_size})
        return simplify_page(data, page)

    async def get_all(self, path: str, params: dict[str, Any] | None = None, page_size: int = 100) -> list[Any]:
        """Đi hết các trang (tối đa MAX_LIST_PAGES) và gộp `results` — cho các bảng tra cứu nhỏ."""
        results: list[Any] = []
        page = 1
        for _ in range(MAX_LIST_PAGES):
            data = await self.get(path, {**(params or {}), 'page': page, 'page_size': page_size})
            chunk = simplify_page(data, page)
            results.extend(chunk['results'])
            if not chunk['next_page']:
                return results
            page = chunk['next_page']
        return results

    # ---- Upload -------------------------------------------------------------------------------------------------

    async def load_upload(self, source: str) -> UploadFile:
        """Đọc ảnh từ đường dẫn cục bộ hoặc tải từ URL http(s); kiểm tra loại và dung lượng."""
        source = source.strip()
        parsed = urlparse(source)
        if parsed.scheme in ('http', 'https'):
            return await self._download(source)
        if parsed.scheme and parsed.scheme != 'file' and len(parsed.scheme) > 1:  # len>1: bỏ qua ổ đĩa Windows C:
            raise ApiError(f"Unsupported source {source!r}: use a local file path or an http(s) URL.")
        path = Path(parsed.path if parsed.scheme == 'file' else source).expanduser()
        if not path.is_file():
            raise ApiError(f"File not found: {path}")
        size = path.stat().st_size
        if size > MAX_UPLOAD_BYTES:
            raise ApiError(f"File {path} is {size // 1024} KB; the limit is {MAX_UPLOAD_BYTES // (1024 * 1024)} MB.")
        if path.suffix.lower() not in ALLOWED_UPLOAD_SUFFIXES:
            raise ApiError(f"File {path.name} is not an image ({', '.join(sorted(ALLOWED_UPLOAD_SUFFIXES))}).")
        content_type = mimetypes.guess_type(path.name)[0] or 'application/octet-stream'
        return UploadFile(path.name, path.read_bytes(), content_type)

    async def _download(self, url: str) -> UploadFile:
        try:
            async with httpx.AsyncClient(timeout=DEFAULT_TIMEOUT, follow_redirects=True) as http:
                async with http.stream('GET', url) as response:
                    if response.status_code >= 400:
                        raise ApiError(f"Could not download {url}: HTTP {response.status_code}.")
                    content_type = response.headers.get('Content-Type', '').split(';')[0].strip().lower()
                    if not content_type.startswith('image/'):
                        raise ApiError(f"{url} is not an image (Content-Type: {content_type or 'unknown'}).")
                    chunks, total = [], 0
                    async for chunk in response.aiter_bytes():
                        total += len(chunk)
                        if total > MAX_UPLOAD_BYTES:
                            raise ApiError(f"{url} is larger than {MAX_UPLOAD_BYTES // (1024 * 1024)} MB.")
                        chunks.append(chunk)
        except httpx.HTTPError as exc:
            raise ApiError(f"Could not download {url} ({exc.__class__.__name__}: {exc}).") from exc
        name = Path(urlparse(url).path).name or 'image'
        if '.' not in name:
            name += mimetypes.guess_extension(content_type) or ''
        return UploadFile(name, b''.join(chunks), content_type)

    async def upload(
        self, method: str, path: str, field: str, upload: UploadFile, data: dict[str, Any] | None = None,
    ) -> Any:
        form = {k: str(v) for k, v in clean_params(data or {}).items()}
        return await self.request(
            method, path, data=form, files=[(field, upload.as_httpx())], timeout=UPLOAD_TIMEOUT,
        )
