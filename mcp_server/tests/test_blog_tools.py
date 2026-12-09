"""Tool blog: đúng method/path/body theo hợp đồng Phase 2."""
import pytest

from conftest import call_error, call_ok, json_body, page

PNG = b'\x89PNG\r\n\x1a\n' + b'0' * 32
POST = {'id': 5, 'slug': 'bai-moi', 'status': 'draft', 'state': 'draft', 'preview_url': '/p/5'}


@pytest.fixture
def image_file(tmp_path):
    path = tmp_path / 'cover.png'
    path.write_bytes(PNG)
    return path


async def test_list_posts_filters(api):
    route = api.get('/posts/').respond(200, json=page([POST], path='/posts/'))
    data = await call_ok('list_posts', {
        'status': 'draft', 'subject': 2, 'q': 'cà phê', 'updated_after': '2026-12-01T08:00:00',
    })
    assert data['results'] == [POST]
    assert dict(route.calls.last.request.url.params) == {
        'status': 'draft', 'subject': '2', 'q': 'cà phê', 'updated_after': '2026-12-01T08:00:00',
        'page': '1', 'page_size': '20',
    }


async def test_list_posts_scheduled(api):
    route = api.get('/posts/').respond(200, json=page([], path='/posts/'))
    await call_ok('list_posts', {'status': 'scheduled'})
    assert route.calls.last.request.url.params['status'] == 'scheduled'


async def test_list_posts_rejects_unknown_status(api):
    assert 'status' in await call_error('list_posts', {'status': 'live'})


async def test_get_post(api):
    api.get('/posts/5/').respond(200, json=POST)
    assert await call_ok('get_post', {'post_id': 5}) == POST


async def test_create_post_draft_json(api):
    route = api.post('/posts/').respond(201, json=POST)
    data = await call_ok('create_post_draft', {
        'title': 'Bài mới',
        'description': 'Tóm tắt',
        'subject': 1,
        'subsubject': 3,
        'external_id': 'blog-2026-001',
        'content_markdown': '# Xin chào',
        'image': 'https://cdn.example.com/a.jpg',
    })
    assert data == POST
    assert json_body(route) == {
        'title': 'Bài mới',
        'description': 'Tóm tắt',
        'subject_id': 1,
        'subsubject_id': 3,
        'external_id': 'blog-2026-001',
        'content_markdown': '# Xin chào',
        'image_url': 'https://cdn.example.com/a.jpg',
    }
    assert 'status' not in json_body(route)  # luôn để server tạo draft


async def test_create_post_draft_with_local_image_patches_multipart(api, image_file):
    create = api.post('/posts/').respond(201, json=POST)
    patch = api.patch('/posts/5/').respond(200, json={**POST, 'image': '/media/cover.png'})
    data = await call_ok('create_post_draft', {'title': 'Bài mới', 'subject': 1, 'image': str(image_file)})
    assert data['image'] == '/media/cover.png'
    assert json_body(create) == {'title': 'Bài mới', 'subject_id': 1}
    request = patch.calls.last.request
    assert request.headers['Content-Type'].startswith('multipart/form-data')
    assert b'name="image"; filename="cover.png"' in request.content
    assert PNG in request.content


async def test_create_post_draft_missing_file_creates_nothing(api, tmp_path):
    create = api.post('/posts/').respond(201, json=POST)
    message = await call_error('create_post_draft', {'title': 'Bài', 'subject': 1, 'image': str(tmp_path / 'nope.png')})
    assert 'File not found' in message
    assert not create.called


async def test_create_post_draft_image_failure_says_draft_exists(api, image_file):
    api.post('/posts/').respond(201, json=POST)
    api.patch('/posts/5/').respond(413, json={'detail': 'too big'})
    message = await call_error('create_post_draft', {'title': 'Bài mới', 'subject': 1, 'image': str(image_file)})
    assert 'WAS created (id=5)' in message
    assert 'Do not create it again' in message


async def test_create_post_draft_requires_subject(api):
    route = api.post('/posts/').respond(201, json=POST)
    assert 'subject' in await call_error('create_post_draft', {'title': 'x'})
    assert not route.called


async def test_create_post_draft_rejects_both_content_formats(api):
    route = api.post('/posts/').respond(201, json=POST)
    message = await call_error('create_post_draft', {
        'title': 'x', 'subject': 1, 'content_html': '<p>a</p>', 'content_markdown': 'a',
    })
    assert 'not both' in message
    assert not route.called


async def test_create_post_draft_rejects_translations(api):
    assert 'translations' in await call_error('create_post_draft', {
        'title': 'x', 'subject': 1, 'translations': {'en': {'title': 'x'}},
    })


async def test_update_post_sends_only_given_fields(api):
    route = api.patch('/posts/5/').respond(200, json=POST)
    await call_ok('update_post', {'post_id': 5, 'description': 'Mới'})
    assert json_body(route) == {'description': 'Mới'}


async def test_update_post_requires_a_field(api):
    assert 'Nothing to update' in await call_error('update_post', {'post_id': 5})


async def test_update_post_cannot_change_status(api):
    route = api.patch('/posts/5/').respond(200, json=POST)
    assert 'status' in await call_error('update_post', {'post_id': 5, 'status': 'published'})
    assert not route.called


async def test_set_post_content_markdown(api):
    route = api.put('/posts/5/content/').respond(200, json=POST)
    await call_ok('set_post_content', {'post_id': 5, 'content_markdown': '# Xin chào'})
    assert json_body(route) == {'content_markdown': '# Xin chào'}


async def test_set_post_content_html(api):
    route = api.put('/posts/5/content/').respond(200, json=POST)
    await call_ok('set_post_content', {'post_id': 5, 'content_html': '<p>Hi</p>'})
    assert json_body(route) == {'content_html': '<p>Hi</p>'}


@pytest.mark.parametrize('arguments, fragment', [
    ({'content_html': '<p>a</p>', 'content_markdown': 'a'}, 'not both'),
    ({}, 'Nothing to save'),
    ({'language': 'en'}, 'language'),
])
async def test_set_post_content_validation(api, arguments, fragment):
    route = api.put('/posts/5/content/').respond(200, json=POST)
    assert fragment in await call_error('set_post_content', {'post_id': 5, **arguments})
    assert not route.called


async def test_upload_media_local_file(api, image_file):
    route = api.post('/media/').respond(201, json={'url': '/media/uploads/cover.png'})
    assert await call_ok('upload_media', {'source': str(image_file)}) == {'url': '/media/uploads/cover.png'}
    request = route.calls.last.request
    assert b'name="file"; filename="cover.png"' in request.content
    assert b'Content-Type: image/png' in request.content


async def test_upload_media_from_url_downloads_then_uploads(api):
    api.route(method='GET', url='https://images.example.com/pic.jpg').respond(
        200, content=b'JPEGDATA', headers={'Content-Type': 'image/jpeg'},
    )
    route = api.post('/media/').respond(201, json={'url': '/media/uploads/pic.jpg'})
    await call_ok('upload_media', {'source': 'https://images.example.com/pic.jpg'})
    content = route.calls.last.request.content
    assert b'filename="pic.jpg"' in content and b'JPEGDATA' in content
    # Token của blog không bị gửi tới host ảnh bên ngoài.
    download = api.calls[0].request
    assert download.url.host == 'images.example.com'
    assert 'Authorization' not in download.headers


async def test_upload_media_rejects_non_image_url(api):
    api.route(method='GET', url='https://example.com/page').respond(200, html='<html></html>')
    route = api.post('/media/')
    assert 'is not an image' in await call_error('upload_media', {'source': 'https://example.com/page'})
    assert not route.called


async def test_upload_media_rejects_non_image_file(api, tmp_path):
    path = tmp_path / 'secrets.env'
    path.write_text('KEY=1')
    assert 'is not an image' in await call_error('upload_media', {'source': str(path)})


async def test_upload_media_size_limit(api, tmp_path, monkeypatch):
    monkeypatch.setattr('blog_mcp.client.MAX_UPLOAD_BYTES', 10)
    path = tmp_path / 'big.png'
    path.write_bytes(PNG)
    assert 'the limit is' in await call_error('upload_media', {'source': str(path)})


async def test_publish_post_now(api):
    route = api.post('/posts/5/publish/').respond(200, json={**POST, 'status': 'published'})
    data = await call_ok('publish_post', {'post_id': 5})
    assert data['status'] == 'published'
    assert json_body(route) == {}


async def test_publish_post_scheduled(api):
    route = api.post('/posts/5/publish/').respond(200, json={**POST, 'state': 'scheduled'})
    await call_ok('publish_post', {'post_id': 5, 'published_at': '2026-12-24T09:00:00'})
    assert json_body(route) == {'published_at': '2026-12-24T09:00:00'}


async def test_publish_post_without_permission(api):
    api.post('/posts/5/publish/').respond(403, json={'detail': 'Bạn không có quyền xuất bản bài viết.'})
    message = await call_error('publish_post', {'post_id': 5})
    assert 'Permission denied (403)' in message and 'publish_post' in message


async def test_unpublish_post(api):
    route = api.post('/posts/5/unpublish/').respond(200, json=POST)
    await call_ok('unpublish_post', {'post_id': 5})
    assert route.called

