"""resources/formats.json 是格式唯一来源：配置有效，且每个“大类+后缀”都有对应案例。"""
import json
from pathlib import Path

import pytest
import vtk
from fastapi.testclient import TestClient

from ai4e_viz.modules.dataAssets import formats
from ai4e_viz.modules.dataAssets.serverFiles import CASES, EXAMPLES, list_examples
from ai4e_viz.service.api import app
from ai4e_viz.service.runtime import Runtime


def _examples():
    """(大类, 后缀) → 案例标识；大网格案例归三维网格。"""
    pairs = {}
    for key, (_, path) in EXAMPLES.items():
        pairs.setdefault(('mesh', path.suffix.lower()), []).append(key)
    for item in CASES.values():
        pairs.setdefault((item['category'], Path(item['path']).suffix.lower()), []).append(item['id'])
    return pairs


def test_every_category_and_suffix_has_an_example():
    pairs = _examples()
    missing = [(c['id'], s) for c in formats.FORMATS['categories'] for s in c['suffixes'] if (c['id'], s) not in pairs]
    assert not missing, f'这些格式没有对应案例，先补案例再写进 formats.json：{missing}'


def test_every_example_is_a_configured_format():
    configured = {(c['id'], s) for c in formats.FORMATS['categories'] for s in c['suffixes']}
    views = {c['id']: c['view'] for c in formats.FORMATS['categories']}
    for (category, suffix), ids in _examples().items():
        assert (category, suffix) in configured, f'案例 {ids} 的格式 {category}{suffix} 不在 formats.json'
    for item in CASES.values():
        assert item['view'] == views[item['category']], f"案例 {item['id']} 的打开方式与大类不一致"
    assert [c['id'] for c in formats.FORMATS['categories']] == list(dict.fromkeys(e['category'] for e in list_examples()))


def test_suffix_sets_follow_config():
    assert formats.MESH_SUFFIXES == {
        '.vtk', '.vtu', '.vtp', '.vti', '.vts', '.vtr', '.vtkhdf', '.vtkh5', '.vtm', '.pvd',
        '.stl', '.obj', '.ply', '.glb', '.gltf', '.off', '.step', '.stp', '.iges', '.igs',
        '.pcd', '.xyz', '.pts', '.las',
    }
    assert formats.TENSOR_SUFFIXES == {'.npy', '.npz', '.pt', '.pth'}
    assert formats.IMAGE_SUFFIXES == {'.png', '.jpg', '.jpeg', '.webp', '.gif', '.bmp', '.svg', '.tif', '.tiff'}
    assert formats.VIDEO_SUFFIXES == {'.mp4', '.webm', '.mov', '.avi', '.mkv', '.wmv'}
    assert not formats.MESH_SUFFIXES & formats.DATA_SUFFIXES
    # 同一后缀属于多个大类时，默认打开取配置里最先出现的大类。
    assert formats.format_fields('logs/solver.TXT') == {'suffix': '.txt', 'categories': ['table', 'chart', 'text'], 'view': 'table'}
    assert formats.format_fields('runs/solution.pvd') == {'suffix': '.pvd', 'categories': ['mesh', 'transient'], 'view': 'mesh'}
    assert formats.format_fields('runs/field.vtkhdf') == {'suffix': '.vtkhdf', 'categories': ['mesh', 'transient'], 'view': 'mesh'}
    assert formats.format_fields('cad/part.STEP') == {'suffix': '.step', 'categories': ['model3d'], 'view': 'mesh'}
    assert formats.format_fields('scan/cloud.PLY') == {'suffix': '.ply', 'categories': ['model3d', 'pointcloud'], 'view': 'mesh'}
    assert formats.format_fields('scan/cloud.pcd') == {'suffix': '.pcd', 'categories': ['pointcloud'], 'view': 'mesh'}
    assert formats.format_fields('plots/heatmap.PNG') == {'suffix': '.png', 'categories': ['image'], 'view': 'image'}
    assert formats.format_fields('movies/sim.AVI') == {'suffix': '.avi', 'categories': ['video'], 'view': 'video'}
    assert formats.format_fields('config/job.json')['view'] == 'text'
    assert formats.format_fields('model.ckpt') == {}


@pytest.mark.parametrize('broken, message', [
    ({'categories': []}, 'categories'),
    ({'categories': [{'id': 'a', 'label': 'A', 'icon': 'box', 'view': 'nope', 'opens': 'x', 'suffixes': ['.a']}]}, 'view'),
    ({'categories': [{'id': 'a', 'label': 'A', 'icon': 'box', 'view': 'mesh', 'opens': 'x', 'suffixes': ['VTK']}]}, '后缀'),
])
def test_invalid_config_is_rejected(tmp_path, broken, message):
    path = tmp_path / 'formats.json'
    path.write_text(json.dumps(broken), encoding='utf-8')
    with pytest.raises(ValueError, match=message):
        formats.load_formats(path)


def test_job_scan_lists_all_supported_formats_and_imports_data_files(tmp_path, monkeypatch):
    """作业目录里的网格、张量、表格、文本都进清单；导入时网格进场景，数据文件交给数据视图。"""
    import numpy as np
    from ai4e_viz.modules.dataAssets.access import task_policy

    runs = tmp_path / 'runs'
    job = runs / 'p/t/v1-r1/job-1'
    attempt = job / 'outputs/Solve/attempts/1'
    attempt.mkdir(parents=True)
    (job / 'run_report.json').write_text('{"ok":true}')
    grid = vtk.vtkImageData()
    grid.SetDimensions(3, 3, 3)
    writer = vtk.vtkXMLImageDataWriter()
    writer.SetInputData(grid)
    writer.SetFileName(str(attempt / 'fields.vti'))
    assert writer.Write()
    np.save(attempt / 'prediction.npy', np.arange(12.0).reshape(3, 4))
    (attempt / 'forces.csv').write_text('step,cl\n1,0.1\n2,0.2\n')
    (attempt / 'solver.txt').write_text('iteration 1\n')
    (attempt / 'job_config.json').write_text('{"a":1}')
    (attempt / 'model.ckpt').write_text('not supported')
    monkeypatch.setenv('AI4E_VIS_RUNS_ROOT', str(runs))
    monkeypatch.delenv('AI4E_VIS_WORK_ROOT', raising=False)
    policy = task_policy({'project_id': 'p', 'task_id': 't'})
    runtime, previous = Runtime(), app.state.runtime
    app.state.runtime = runtime
    try:
        cid = runtime.register({'username': 'tester', 'sources': [], 'bindings': [], 'job_results': [],
                                'file_roots': policy['file_roots'], 'job_root': policy['job_root'],
                                'scope': {'project_id': 'p', 'task_id': 't', 'scope_id': 'p:t', 'root': str(tmp_path / 'saved'), 'writable': True}})['context_id']
        with TestClient(app) as client:
            assert client.get('/api/formats').json() == formats.public_formats()
            items = {row['name']: row for row in client.get('/api/job-results', params={'context_id': cid}).json()['items']}
            assert set(items) == {'fields.vti', 'prediction.npy', 'forces.csv', 'solver.txt', 'job_config.json'}
            assert items['forces.csv']['categories'] == ['table', 'chart'] and items['forces.csv']['view'] == 'table'
            assert items['fields.vti']['view'] == 'mesh' and items['prediction.npy']['view'] == 'tensor'
            sid = client.post('/api/phys/sessions', json={'context_id': cid, 'renderer': 'local'}).json()['session_id']
            base = f'/api/phys/sessions/{sid}/job-imports'
            only_data = client.post(base, json={'context_id': cid, 'request_id': 'data', 'artifact_ids': [items['forces.csv']['artifact_id']]})
            assert only_data.status_code == 200, only_data.text
            assert only_data.json()['source_ids'] == [] and only_data.json()['snapshot'] is None
            [opened] = only_data.json()['data_files']
            assert (opened['view'], opened['path'], opened['file_name'], opened['version_id'], opened['job_id']) == (
                'table', items['forces.csv']['relative_path'], 'forces.csv', 'v1', 'job-1'
            )
            preview = client.get('/api/server-files/preview', params={'context_id': cid, 'root_id': opened['root_id'], 'path': opened['path']})
            assert preview.status_code == 200 and preview.json()['columns'] == ['step', 'cl']
            mixed = client.post(base, json={'context_id': cid, 'request_id': 'mixed', 'artifact_ids': [
                items['fields.vti']['artifact_id'], items['prediction.npy']['artifact_id'], items['job_config.json']['artifact_id']]})
            assert mixed.status_code == 200, mixed.text
            assert len(mixed.json()['source_ids']) == 1 and len(mixed.json()['snapshot']['spec']['sources']) == 1
            assert [f['view'] for f in mixed.json()['data_files']] == ['tensor', 'text']
            client.delete(f'/api/phys/sessions/{sid}', params={'context_id': cid})
    finally:
        runtime.shutdown()
        app.state.runtime = previous
