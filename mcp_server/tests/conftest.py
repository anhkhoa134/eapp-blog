import json
import os
from typing import Any

import pytest
import respx
from mcp import Client

from blog_mcp import server

# Giữ lại env thật trước khi fixture ghi đè, cho test tích hợp tuỳ chọn.
REAL_ENV = {key: os.environ.get(key) for key in ('BLOG_API_BASE_URL', 'BLOG_API_TOKEN')}

BASE = 'http://testserver/api/v1'
TOKEN = 'test-token-123'


@pytest.fixture(autouse=True)
def api_env(monkeypatch):
    monkeypatch.setenv('BLOG_API_BASE_URL', 'http://testserver')
    monkeypatch.setenv('BLOG_API_TOKEN', TOKEN)
    server.set_client(None)
    yield
    server.set_client(None)


@pytest.fixture
def api():
    """respx router cho API; route nào không khai báo mà bị gọi -> lỗi."""
    with respx.mock(base_url=BASE, assert_all_called=False, assert_all_mocked=True) as router:
        yield router


async def call(name: str, arguments: dict[str, Any] | None = None):
    async with Client(server.mcp) as client:
        return await client.call_tool(name, arguments or {})


async def call_ok(name: str, arguments: dict[str, Any] | None = None) -> Any:
    result = await call(name, arguments)
    assert not result.is_error, error_text(result)
    return result.structured_content


async def call_error(name: str, arguments: dict[str, Any] | None = None) -> str:
    result = await call(name, arguments)
    assert result.is_error, f'expected an error, got {result.structured_content}'
    return error_text(result)


def error_text(result) -> str:
    return ' '.join(getattr(block, 'text', '') for block in result.content)


def json_body(route, index: int = -1) -> Any:
    return json.loads(route.calls[index].request.content)


def page(results, count=None, next_page=None, previous_page=None, path='/x/'):
    """Response phân trang kiểu DRF."""
    def url(n):
        if n is None:
            return None
        return f'{BASE}{path}' + (f'?page={n}' if n != 1 else '')
    return {
        'count': len(results) if count is None else count,
        'next': url(next_page),
        'previous': url(previous_page),
        'results': results,
    }
