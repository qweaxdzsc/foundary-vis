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


def test_task_directory_scan_turns_finished_job_into_importable_results(tmp_path, monkeypatch):
    """作业根下的已结束作业现场进入清单，版本与Control对齐，并经真实VTK导入。"""
    import hashlib
    from ai4e_viz.modules.dataAssets import access, jobResults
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
    monkeypatch.setenv('AI4E_VIS_RUNS_ROOT', str(runs))
    monkeypatch.delenv('AI4E_VIS_WORK_ROOT', raising=False)

    policy = task_policy({'project_id':'p','task_id':'t'})
    assert policy['job_root'] == 'runs'
    runtime = Runtime()
    previous = app.state.runtime
    app.state.runtime = runtime
    try:
        cid = runtime.register({'username':'tester','sources':[], 'bindings':[],
            'file_roots':policy['file_roots'], 'job_root':policy['job_root'], 'job_results':[],
            'scope':{'project_id':'p','task_id':'t','scope_id':'p:t','root':str(tmp_path/'saved'),'writable':True}})['context_id']
        with TestClient(app) as client:
            listed = client.get('/api/job-results', params={'context_id':cid}).json()['items']
            assert len(listed) == 1
            row = listed[0]
            assert (row['version_id'], row['job_id'], row['status'], row['name']) == ('v1', 'job-1', 'succeeded', 'fields.vti')
            assert row['relative_path'] == 'v1-r2/job-1/outputs/Execute_CAE/attempts/10/fields.vti'
            # 产物身份与原生成脚本一致，已保存场景的来源可以恢复。
            assert row['artifact_id'] == 'jr_' + hashlib.sha256(f"p/t/{row['relative_path']}".encode()).hexdigest()[:32]
            calls = []
            original = jobResults._job_files
            monkeypatch.setattr(jobResults, '_job_files', lambda path: calls.append(path) or original(path))
            assert client.get('/api/job-results', params={'context_id':cid}).json()['items'] == listed
            assert calls == []
            # 新作业结束后无需任何生成步骤即可出现。
            second = runs / 'p/t/v1-r2/job-2/outputs/n/attempts/1'
            second.mkdir(parents=True)
            writer.SetFileName(str(second / 'more.vti'))
            assert writer.Write()
            (second.parents[3] / 'run_report.json').write_text('{"ok":false}')
            again = client.get('/api/job-results', params={'context_id':cid}).json()['items']
            assert [(r['job_id'], r['status']) for r in again] == [('job-1', 'succeeded'), ('job-2', 'failed')]
            sid = client.post('/api/phys/sessions', json={'context_id':cid,'renderer':'local'}).json()['session_id']
            result = client.post(f'/api/phys/sessions/{sid}/job-imports', json={
                'context_id':cid,'request_id':'indexed','artifact_ids':[row['artifact_id']]})
            assert result.status_code == 200, result.text
            assert len(result.json()['snapshot']['spec']['sources']) == 1
            assert result.json()['snapshot']['spec']['sources'][0]['name'] == 'v1 / job-1 / fields.vti'
    finally:
        runtime.shutdown()
        app.state.runtime = previous


def test_structured_grid_job_imports_without_selection_limit(tmp_path, monkeypatch):
    """Compute 常见的旧格式结构网格可导入；一次选择超过 100 个产物也不被拒绝。"""
    from ai4e_viz.modules.dataAssets.access import task_policy

    runs = tmp_path / 'runs'
    attempt = runs / 'p/t/v2-r1/job-1/outputs/Execute_CAE/attempts/001/cae'
    for case in range(101):
        folder = attempt / f'case-{case:03d}'
        folder.mkdir(parents=True)
        grid = vtk.vtkStructuredGrid()
        grid.SetDimensions(3, 2, 1)
        points = vtk.vtkPoints()
        for j in range(2):
            for i in range(3):
                points.InsertNextPoint(i, j + case, 0)
        grid.SetPoints(points)
        writer = vtk.vtkStructuredGridWriter()
        writer.SetFileTypeToBinary()
        writer.SetInputData(grid)
        writer.SetFileName(str(folder / 'fields.vtk'))
        assert writer.Write()
    (runs / 'p/t/v2-r1/job-1/run_report.json').write_text('{"ok":true}')
    monkeypatch.setenv('AI4E_VIS_RUNS_ROOT', str(runs))
    monkeypatch.delenv('AI4E_VIS_WORK_ROOT', raising=False)

    policy = task_policy({'project_id':'p','task_id':'t'})
    runtime = Runtime()
    previous = app.state.runtime
    app.state.runtime = runtime
    try:
        cid = runtime.register({'username':'tester','sources':[], 'bindings':[],
            'file_roots':policy['file_roots'], 'job_root':policy['job_root'], 'job_results':[],
            'scope':{'project_id':'p','task_id':'t','scope_id':'p:t','root':str(tmp_path/'saved'),'writable':True}})['context_id']
        with TestClient(app) as client:
            listed = client.get('/api/job-results', params={'context_id':cid}).json()['items']
            assert len(listed) == 101
            sid = client.post('/api/phys/sessions', json={'context_id':cid,'renderer':'local'}).json()['session_id']
            result = client.post(f'/api/phys/sessions/{sid}/job-imports', json={
                'context_id':cid,'request_id':'all','artifact_ids':[row['artifact_id'] for row in listed]})
            assert result.status_code == 200, result.text
            assert len(result.json()['snapshot']['spec']['sources']) == 101
    finally:
        runtime.shutdown()
        app.state.runtime = previous
