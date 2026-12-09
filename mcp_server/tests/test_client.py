"""Cấu hình, phân trang và thông điệp lỗi chung (qua tool whoami/list_posts/list_subjects)."""
import httpx
import pytest

from conftest import BASE, TOKEN, call_error, call_ok, page
from blog_mcp.client import ApiError, normalize_base_url, page_number, simplify_page


@pytest.mark.parametrize('raw, expected', [
    ('https://blog.vn', 'https://blog.vn/api/v1'),
    ('https://blog.vn/', 'https://blog.vn/api/v1'),
    ('https://blog.vn/api/v1', 'https://blog.vn/api/v1'),
    ('https://blog.vn/api/v1/', 'https://blog.vn/api/v1'),
    ('http://127.0.0.1:8000', 'http://127.0.0.1:8000/api/v1'),
])
def test_normalize_base_url(raw, expected):
    assert normalize_base_url(raw) == expected


def test_normalize_base_url_rejects_non_http():
    with pytest.raises(ApiError):
        normalize_base_url('blog.vn')


def test_page_number_from_drf_links():
    assert page_number(None) is None
    assert page_number(f'{BASE}/posts/') == 1  # DRF bỏ ?page=1 ở link previous
    assert page_number(f'{BASE}/posts/?page=3&page_size=5') == 3


def test_simplify_page_accepts_plain_list():
    assert simplify_page([{'id': 1}], 1) == {
        'count': 1, 'page': 1, 'next_page': None, 'previous_page': None, 'results': [{'id': 1}],
    }


async def test_whoami_sends_token_and_returns_me(api):
    route = api.get('/me/').respond(200, json={'id': 7, 'username': 'agent-blog', 'can_publish_post': False})
    data = await call_ok('whoami')
    assert data['username'] == 'agent-blog'
    assert data['api_base_url'] == BASE
    request = route.calls.last.request
    assert request.headers['Authorization'] == f'Token {TOKEN}'
    assert request.headers['Accept'] == 'application/json'


async def test_missing_token_gives_setup_hint(monkeypatch):
    monkeypatch.delenv('BLOG_API_TOKEN')
    message = await call_error('whoami')
    assert 'BLOG_API_TOKEN is not set' in message
    assert 'create_agent_token' in message


async def test_missing_base_url(monkeypatch):
    monkeypatch.delenv('BLOG_API_BASE_URL')
    assert 'BLOG_API_BASE_URL is not set' in await call_error('whoami')


@pytest.mark.parametrize('status, body, expected', [
    (401, {'detail': 'Invalid token.'}, ['Authentication failed (401)', 'Invalid token.', 'create_agent_token']),
    (403, {'detail': 'You do not have permission to perform this action.'},
     ['Permission denied (403)', 'Do not retry', 'whoami']),
    (404, {'detail': 'Not found.'}, ['Not found (404)', 'not deployed']),
    (500, None, ['Server error (500)', 'Retry later']),
])
async def test_http_errors_are_explained(api, status, body, expected):
    api.get('/me/').respond(status, json=body) if body else api.get('/me/').respond(status, text='')
    message = await call_error('whoami')
    for fragment in expected:
        assert fragment in message, message


async def test_429_mentions_retry_after(api):
    api.get('/me/').respond(429, json={'detail': 'Request was throttled.'}, headers={'Retry-After': '17'})
    message = await call_error('whoami')
    assert 'Rate limited (429)' in message
    assert 'Wait 17 seconds' in message


async def test_validation_error_lists_fields(api):
    api.post('/posts/').respond(400, json={'title': ['Bài viết với Title đã tồn tại.'], 'subject': ['Invalid pk.']})
    message = await call_error('create_post_draft', {'title': 'Trùng', 'subject': 1})
    assert 'Validation error (400)' in message
    assert 'title: Bài viết với Title đã tồn tại.' in message
    assert 'subject: Invalid pk.' in message


async def test_html_error_page_is_not_dumped(api):
    api.get('/posts/99/').respond(404, html='<!doctype html><html>…big page…</html>')
    message = await call_error('get_post', {'post_id': 99})
    assert 'Not found (404): GET /posts/99/' in message
    assert '<html' not in message


async def test_connection_error(api):
    api.get('/me/').mock(side_effect=httpx.ConnectError('refused'))
    message = await call_error('whoami')
    assert 'Cannot reach the API' in message
    assert 'BLOG_API_BASE_URL' in message


async def test_timeout_warns_about_duplicates(api):
    api.post('/posts/').mock(side_effect=httpx.ReadTimeout('slow'))
    message = await call_error('create_post_draft', {'title': 'Bài mới', 'subject': 1})
    assert 'Timed out' in message
    assert 'before retrying a create call' in message


async def test_redirect_is_reported(api):
    api.get('/me/').respond(301, headers={'Location': 'https://testserver/api/v1/me/'})
    assert 'Unexpected redirect (301)' in await call_error('whoami')


async def test_list_pagination_returns_page_numbers(api):
    route = api.get('/posts/').respond(200, json=page(
        [{'id': 3}], count=41, next_page=3, previous_page=1, path='/posts/',
    ))
    data = await call_ok('list_posts', {'page': 2, 'page_size': 20})
    assert data == {'count': 41, 'page': 2, 'next_page': 3, 'previous_page': 1, 'results': [{'id': 3}]}
    assert dict(route.calls.last.request.url.params) == {'page': '2', 'page_size': '20'}


async def test_page_size_is_capped_by_schema(api):
    message = await call_error('list_posts', {'page_size': 500})
    assert 'page_size' in message


async def test_lookup_lists_follow_all_pages(api):
    route = api.get('/subjects/')
    route.side_effect = [
        httpx.Response(200, json=page([{'id': 1}, {'id': 2}], count=3, next_page=2, path='/subjects/')),
        httpx.Response(200, json=page([{'id': 3}], count=3, previous_page=1, path='/subjects/')),
    ]
    data = await call_ok('list_subjects')
    assert data == {'count': 3, 'results': [{'id': 1}, {'id': 2}, {'id': 3}]}
    assert [dict(c.request.url.params) for c in route.calls] == [
        {'page': '1', 'page_size': '100'}, {'page': '2', 'page_size': '100'},
    ]


async def test_unknown_argument_is_rejected(api):
    message = await call_error('get_post', {'post_id': 1, 'bogus': True})
    assert 'bogus' in message or 'Extra' in message or 'extra' in message
