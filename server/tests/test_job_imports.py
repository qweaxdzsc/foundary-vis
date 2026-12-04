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


def test_generated_policy_turns_finished_job_into_importable_results(tmp_path, monkeypatch):
    """复现空索引，并经部署扫描器、授权策略和真实 VTK 导入验证修复。"""
    import json
    import os
    import subprocess
    import sys
    from ai4e_viz.modules.dataAssets.access import task_policy

    runs = tmp_path / 'runs'
    job = runs / 'p/t/v1-r2/job-1'
    attempt = job / 'outputs/Execute_CAE/attempts/10'
    attempt.mkdir(parents=True)
    earlier = attempt.with_name('9')
    earlier.mkdir()
    (earlier / 'obsolete.vti').write_text('not current')
    (job / 'run_report.json').write_text('{"ok":true}')
    unfinished = job.with_name('running') / 'outputs/node/attempts/1'
    unfinished.mkdir(parents=True)
    (unfinished / 'incomplete.vti').write_text('not finished')
    grid = vtk.vtkImageData()
    grid.SetDimensions(4, 4, 4)
    writer = vtk.vtkXMLImageDataWriter()
    writer.SetInputData(grid)
    writer.SetFileName(str(attempt / 'fields.vti'))
    assert writer.Write()
    (attempt / 'linked.vti').symlink_to(attempt / 'fields.vti')
    policy = tmp_path / 'access-policy.json'
    policy.write_text(json.dumps({'tasks':[{'project_id':'p','task_id':'t',
        'file_roots':{'runs':{'name':'作业结果','path':str(runs/'p/t')}},'job_results':[]}]}))
    monkeypatch.setenv('AI4E_VIS_ACCESS_POLICY', str(policy))
    assert task_policy({'project_id':'p','task_id':'t'})['job_results'] == []
    script = Path(__file__).resolve().parents[2] / 'deploy/gen-access-policy.py'
    env = os.environ | {'VIS_RUNS_HOST':str(runs),'VIS_RUNS_CONTAINER':str(runs),'VIS_POLICY_OUT':str(policy)}
    subprocess.run([sys.executable, str(script)], env=env, check=True, capture_output=True)
    published = policy.read_bytes()
    stamp = policy.stat().st_mtime_ns
    subprocess.run([sys.executable, str(script)], env=env, check=True, capture_output=True)
    assert policy.read_bytes() == published and policy.stat().st_mtime_ns == stamp
    selected = task_policy({'project_id':'p','task_id':'t'})
    assert len(selected['job_results']) == 1
    row = selected['job_results'][0]
    assert (row['version_id'], row['job_id']) == ('v1', 'job-1')
    assert row['relative_path'].endswith('/attempts/10/fields.vti')
    runtime = Runtime()
    previous = app.state.runtime
    app.state.runtime = runtime
    try:
        cid = runtime.register({'username':'tester','sources':[], 'bindings':[],
            'file_roots':selected['file_roots'], 'job_results':selected['job_results'],
            'scope':{'project_id':'p','task_id':'t','scope_id':'p:t','root':str(tmp_path/'saved'),'writable':True}})['context_id']
        with TestClient(app) as client:
            listed = client.get('/api/job-results', params={'context_id':cid}).json()['items']
            assert len(listed) == 1
            sid = client.post('/api/phys/sessions', json={'context_id':cid,'renderer':'local'}).json()['session_id']
            result = client.post(f'/api/phys/sessions/{sid}/job-imports', json={
                'context_id':cid,'request_id':'indexed','artifact_ids':[listed[0]['artifact_id']]})
            assert result.status_code == 200, result.text
            assert len(result.json()['snapshot']['spec']['sources']) == 1
    finally:
        runtime.shutdown()
        app.state.runtime = previous
