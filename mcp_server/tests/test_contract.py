"""contract.py khớp với tool đã đăng ký; check_contract.py phát hiện endpoint thiếu/lệch."""
import json

import respx

import check_contract
from conftest import BASE, TOKEN
from blog_mcp import server
from blog_mcp.contract import ENDPOINTS, tools_in_contract
from blog_mcp.contract_check import check_schema, path_key


async def test_every_tool_is_in_the_contract():
    registered = {tool.name for tool in await server.mcp.list_tools()}
    assert registered - {'whoami'} <= tools_in_contract()
    assert tools_in_contract() <= registered


async def test_tool_descriptions_and_publish_warnings():
    tools = {tool.name: tool for tool in await server.mcp.list_tools()}
    for tool in tools.values():
        assert tool.description and len(tool.description) > 20, tool.name
    for name in ('publish_post', 'publish_product'):
        assert 'human' in tools[name].description and 'permission' in tools[name].description
        assert tools[name].annotations.destructive_hint is True
    for name in ('list_posts', 'get_product', 'whoami'):
        assert tools[name].annotations.read_only_hint is True


def test_path_key():
    assert path_key('/api/v1/posts/{pk}/') == path_key('/posts/{id}/') == '/posts/{}/'
    assert path_key('/api/v1/me') == '/me/'


def full_schema():
    """Schema giả có đủ mọi endpoint trong hợp đồng."""
    paths, components = {}, {}
    for i, endpoint in enumerate(ENDPOINTS):
        params = list(endpoint.query) + (['page', 'page_size'] if endpoint.paginated else [])
        op = {'parameters': [{'name': n, 'in': 'query'} for n in params]}
        if endpoint.body:
            name = f'Body{i}'
            components[name] = {'type': 'object', 'properties': {f: {'type': 'string'} for f in endpoint.body}}
            op['requestBody'] = {'content': {
                ct: {'schema': {'$ref': f'#/components/schemas/{name}'}}
                for ct in ('application/json', 'multipart/form-data')
            }}
        path = '/api/v1' + endpoint.path.replace('{id}', '{pk}')
        paths.setdefault(path, {})[endpoint.method.lower()] = op
    return {'openapi': '3.0.3', 'paths': paths, 'components': {'schemas': components}}


def test_full_schema_is_ok():
    report = check_schema(full_schema())
    assert report.ok, [(r.endpoint.path, r.problems) for r in report.endpoints if not r.ok]


def test_phase1_only_schema_reports_missing():
    schema = {'paths': {'/api/v1/me/': {'get': {}}, '/api/v1/schema/': {'get': {}}}}
    report = check_schema(schema)
    assert not report.ok
    assert [r.endpoint.path for r in report.endpoints if r.found] == ['/me/']
    assert len(report.missing) == len(ENDPOINTS) - 1
    assert report.unused == ['GET /api/v1/schema/']


def test_mismatched_params_and_fields():
    schema = full_schema()
    posts = schema['paths']['/api/v1/posts/']
    posts['get']['parameters'] = [p for p in posts['get']['parameters'] if p['name'] != 'updated_after']
    body_ref = posts['post']['requestBody']['content']['application/json']['schema']['$ref'].split('/')[-1]
    schema['components']['schemas'][body_ref]['properties'].pop('external_id')
    schema['components']['schemas'][body_ref]['properties']['subject_id'] = {'type': 'integer', 'readOnly': True}
    photos = schema['paths']['/api/v1/products/{pk}/photos/']['post']['requestBody']['content']
    photos.pop('multipart/form-data')

    problems = {(r.endpoint.method, r.endpoint.path): r.problems for r in check_schema(schema).mismatched}
    assert problems[('GET', '/posts/')] == ['query params not in schema: updated_after']
    assert 'body fields not in schema: external_id' in problems[('POST', '/posts/')]
    assert 'body fields are read-only: subject_id' in problems[('POST', '/posts/')]
    assert any('multipart/form-data not accepted' in p for p in problems[('POST', '/products/{id}/photos/')])


def test_script_downloads_schema_with_token(capsys):
    with respx.mock(base_url=BASE) as router:
        route = router.get('/schema/').respond(200, json=full_schema())
        code = check_contract.main(['--base-url', 'http://testserver/', '--token', TOKEN])
    assert code == 0
    assert route.calls.last.request.headers['Authorization'] == f'Token {TOKEN}'
    assert dict(route.calls.last.request.url.params) == {'format': 'json'}
    assert f'{len(ENDPOINTS)}/{len(ENDPOINTS)} ok' in capsys.readouterr().out


def test_script_reports_missing_and_exit_code(tmp_path, capsys):
    path = tmp_path / 'openapi.json'
    path.write_text(json.dumps({'paths': {'/api/v1/me/': {'get': {}}}}))
    assert check_contract.main(['--schema-file', str(path), '--json']) == 1
    data = json.loads(capsys.readouterr().out)
    assert data['ok'] is False
    assert {e['path'] for e in data['endpoints'] if not e['found']} >= {'/api/v1/posts/', '/api/v1/media/'}


def test_script_auth_error(capsys):
    with respx.mock(base_url=BASE) as router:
        router.get('/schema/').respond(401, json={'detail': 'Invalid token.'})
        assert check_contract.main(['--base-url', 'http://testserver', '--token', 'bad']) == 2
    assert 'Authentication failed (401)' in capsys.readouterr().err
