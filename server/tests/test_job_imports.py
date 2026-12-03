"""作业索引和批量追加的真实HTTP/VTK契约。"""
from pathlib import Path
import pytest
import vtk
from fastapi.testclient import TestClient
from ai4e_viz.service.api import app
from ai4e_viz.service.runtime import Runtime


@pytest.fixture()
def catalog(tmp_path):
    """两个版本的真实网格和受控根，使用独立后端实例。"""
    grid = vtk.vtkImageData()
    grid.SetDimensions(4, 4, 4)
    writer = vtk.vtkXMLImageDataWriter()
    writer.SetInputData(grid)
    writer.SetFileName(str(tmp_path / 'volume.vti'))
    assert writer.Write()
    rows = [dict(artifact_id=f'a-{i}', project_id='p', task_id='t', version_id=f'v{i}',
                 job_id=f'job-{i}', submitted_at='2026-11-26T00:00:00Z', status='succeeded',
                 name='volume.vti', relative_path='volume.vti', root_id='task') for i in (1, 2)]
    runtime = Runtime()
    app.state.runtime = runtime
    context = runtime.register({'username':'tester', 'file_roots':{'task':{'name':'task','path':str(tmp_path)}},
        'scope':{'project_id':'p','task_id':'t','scope_id':'p:t','root':str(tmp_path/'saved'),'writable':True},
        'sources':[], 'bindings':[], 'job_results':rows})['context_id']
    try:
        yield TestClient(app), context
    finally:
        runtime.shutdown()


def test_batch_append_replay_and_scope(catalog):
    """跨版本一次导入、重放不重复、拒绝伪造身份并保留原对象和相机。"""
    client, ctx = catalog
    listing = client.get('/api/job-results', params={'context_id':ctx})
    assert listing.status_code == 200
    assert {row['version_id'] for row in listing.json()['items']} == {'v1','v2'}
    assert all('root_id' not in row for row in listing.json()['items'])
    created = client.post('/api/phys/sessions', json={'context_id':ctx,'renderer':'local'})
    assert created.status_code == 200, created.text
    sid = created.json()['session_id']
    base = f'/api/phys/sessions/{sid}'
    body = {'context_id':ctx,'request_id':'first','artifact_ids':['a-1']}
    opened = client.post(base+'/job-imports', json=body)
    assert opened.status_code == 200, opened.text
    assert len(opened.json()['snapshot']['spec']['sources']) == 1
    again = client.post(base+'/job-imports', json=body)
    assert again.json() == opened.json()
    conflict = client.post(base+'/job-imports', json={**body,'artifact_ids':['a-2']})
    assert conflict.status_code >= 400
    failed = client.post(base+'/job-imports', json={**body,'request_id':'bad','artifact_ids':['a-2','forged']})
    assert failed.status_code >= 400
    state = client.get(base, params={'context_id':ctx}).json()
    original = state['snapshot']['spec']
    appended = client.post(base+'/job-imports', json={**body,'request_id':'second','artifact_ids':['a-2']})
    assert appended.status_code == 200, appended.text
    spec = appended.json()['snapshot']['spec']
    assert len(spec['sources']) == 2
    assert spec['sources'][0] == original['sources'][0]
    assert spec['pipeline'][:len(original['pipeline'])] == original['pipeline']
    assert spec['views'] == original['views']
    receipt = client.get(base+'/job-imports/second', params={'context_id':ctx})
    assert receipt.json() == appended.json()
    client.delete(base, params={'context_id':ctx})
