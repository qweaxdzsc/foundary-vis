"""内置小案例：十大类齐全、每种支持的后缀都有案例、每个不超过 10KB；三维类能导入三维场景，数据与媒体类经只读案例根打开。"""
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from ai4e_viz.modules.dataAssets.formats import DATA_SUFFIXES
from ai4e_viz.modules.dataAssets.serverFiles import CASES, EXAMPLE_ROOT_ID, MESH_SUFFIXES, _case_size, example_binding, list_examples, list_server_files
from ai4e_viz.service.api import app
from ai4e_viz.service.runtime import Runtime

SMALL = [item for item in list_examples() if item['id'] in CASES]


@pytest.fixture(scope='module')
def client():
    """没有任何部署目录授权的上下文：案例根不依赖 file_roots。"""
    app.state.runtime = Runtime()
    context = app.state.runtime.register({'username': 'demo', 'scope': {'scope_id': 'p:t', 'project_id': 'p', 'task_id': 't', 'root': '/tmp/ai4e-vis-example-test', 'writable': False},
                                          'sources': [], 'bindings': [], 'file_roots': {}})['context_id']
    with TestClient(app) as http:
        yield http, context


def test_every_category_and_suffix_has_a_small_case():
    """十大类都有案例；每种后缀至少一个案例；每个案例连同附属文件不超过 10KB。"""
    assert {item['category'] for item in SMALL} == {
        'mesh', 'transient', 'model3d', 'pointcloud', 'tensor', 'table', 'chart', 'text', 'image', 'video',
    }
    assert {'.' + item['format'] for item in SMALL} == MESH_SUFFIXES | DATA_SUFFIXES
    assert all(_case_size(CASES[item['id']]) == item['size'] <= 10 * 1024 for item in SMALL)
    # 网格、瞬态、三维模型与点云进三维视口；数据与媒体类给出案例根和路径，打开方式与类别一致。
    for item in SMALL:
        if item['view'] == 'mesh':
            assert item['category'] in ('mesh', 'transient', 'model3d', 'pointcloud') and 'path' not in item
            if item['category'] == 'transient':
                assert item.get('time_steps', 0) > 1
        else:
            assert (item['view'], item['root_id']) == (item['category'], EXAMPLE_ROOT_ID)


@pytest.mark.parametrize('item', [i for i in SMALL if i['view'] != 'mesh'], ids=lambda i: i['id'])
def test_data_case_opens_in_its_view(client, item):
    """张量走切片接口；表格/折线得到数字表；文本得到文本；图片/视频经媒体元信息与分片流打开。"""
    http, context = client
    params = {'context_id': context, 'root_id': item['root_id'], 'path': item['path']}
    if item['view'] == 'tensor':
        body = http.get('/api/server-files/tensor', params=params)
        assert body.status_code == 200, body.text
        assert len(body.json()['shape']) >= 2
        return
    if item['view'] in ('image', 'video'):
        meta_resp = http.get('/api/server-files/media-meta', params=params)
        assert meta_resp.status_code == 200, meta_resp.text
        meta = meta_resp.json()
        assert meta['kind'] == item['view']
        assert meta['width'] and meta['height']
        media_resp = http.get('/api/server-files/media', params=params, headers={'Range': 'bytes=0-255'} if item['view'] == 'video' else None)
        assert media_resp.status_code in (200, 206), media_resp.text
        assert len(media_resp.content) > 0
        if item['view'] == 'image' and item['format'] in ('tif', 'tiff'):
            assert media_resp.headers['content-type'].startswith('image/png')
            assert media_resp.content[:8] == b'\x89PNG\r\n\x1a\n'
        return
    body = http.get('/api/server-files/preview', params=params)
    assert body.status_code == 200, body.text
    data = body.json()
    if item['view'] == 'text':
        assert data['kind'] == 'text' and len(data['text']) > 200
    else:
        assert data['kind'] == 'table' and data['total_rows'] >= 4 and len(data['columns']) >= 2
    if item['view'] == 'chart':
        # 折线：首列横轴单调递增，至少一列数值曲线。
        xs = [row[0] for row in data['rows']]
        assert all(isinstance(v, (int, float)) for v in xs) and xs == sorted(xs)


@pytest.mark.parametrize('item', [i for i in SMALL if i['view'] == 'mesh'], ids=lambda i: i['id'])
def test_mesh_case_imports_into_scene(client, item):
    """每个三维网格、瞬态、三维模型与点云案例按案例身份导入三维场景，读出有效点与拓扑单元。"""
    http, context = client
    session = http.post('/api/phys/sessions', json={'context_id': context}).json()
    base = '/api/phys/sessions/' + session['session_id']
    try:
        result = http.post(base + '/examples', json={'context_id': context, 'example_id': item['id']})
        assert result.status_code == 200, result.text
        snapshot = result.json()
        sources = snapshot['spec']['sources']
        blocks = CASES[item['id']].get('blocks', [])
        assert [s['name'] for s in sources] == ([f"{item['name']} · {b['name']}" for b in blocks] or [item['name']])
        assert all(snapshot['datasets'][s['id']]['points'] > 0 for s in sources)
        assert all(snapshot['datasets'][s['id']]['cells'] > 0 for s in sources)
        expected_steps = CASES[item['id']].get('time_steps')
        if expected_steps and expected_steps > 1:
            assert len(sources) == 1
            assert len(snapshot['times']) == expected_steps
            stepped = http.post(base + '/commands', json={'context_id': context, 'command': {'operation': 'playback', 'action': 'step', 'direction': 1}})
            assert stepped.status_code == 200, stepped.text
            step_snap = stepped.json()
            assert step_snap['missing'] == []
            assert step_snap['spec']['time']['value'] == pytest.approx(snapshot['times'][1])
    finally:
        http.delete(base, params={'context_id': context})


def test_example_root_only_serves_listed_case_files(client):
    """案例根只读且只开放清单内文件：不能浏览目录、读清单本身或越出目录；数据案例不能进三维场景。"""
    http, context = client
    base = {'context_id': context, 'root_id': EXAMPLE_ROOT_ID}
    listing = http.get('/api/server-files', params=base)
    assert listing.status_code in (404, 422) or (listing.json()['items'] == [] and listing.json()['roots'] == [])
    for path in ('index.json', '../turbine_blade_mesh.vtu', 'table/../text/job_config.json'):
        assert http.get('/api/server-files/preview', params={**base, 'path': path}).status_code in (404, 422)
    with pytest.raises(ValueError, match='未知案例'):
        list_server_files({'file_roots': {'jobs': {'name': '作业', 'path': str(Path(__file__).parent)}}}, EXAMPLE_ROOT_ID)
    with pytest.raises(ValueError, match='数据视图'):
        example_binding('table-csv-cases')
    assert Path(CASES['text-json-config']['path']).suffix == '.json'
