"""Test tích hợp tuỳ chọn: gọi `/api/v1/me/` thật qua tool whoami.

Chạy khi có BLOG_API_BASE_URL và BLOG_API_TOKEN thật trong môi trường, vd.:
    BLOG_API_BASE_URL=http://127.0.0.1:8000 BLOG_API_TOKEN=<key> pytest tests/test_integration.py
"""
import pytest

from conftest import REAL_ENV, call

pytestmark = pytest.mark.skipif(
    not all(REAL_ENV.values()), reason='set BLOG_API_BASE_URL and BLOG_API_TOKEN to run against a real server',
)


async def test_whoami_against_real_server(monkeypatch):
    for key, value in REAL_ENV.items():
        monkeypatch.setenv(key, value)
    result = await call('whoami')
    assert not result.is_error, result.content
    data = result.structured_content
    assert data['username']
    assert isinstance(data['groups'], list)
    assert {'can_publish_post', 'can_publish_product', 'permissions'} <= set(data)
