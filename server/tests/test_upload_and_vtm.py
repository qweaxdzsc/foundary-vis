"""OSS 独立前缀流式上传、全格式校验与 VTM 多文件联动识别/展开的真实 VTK 与 HTTP 测试。"""
from pathlib import Path
import numpy as np
import pytest
import vtk
from fastapi.testclient import TestClient

from ai4e_viz.modules.dataAssets import upload_storage
from ai4e_viz.modules.dataAssets.access import task_policy
from ai4e_viz.service.api import app
from ai4e_viz.service.runtime import Runtime


def _write_vti(path: Path, dims=(3, 3, 3)) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    grid = vtk.vtkImageData()
    grid.SetDimensions(*dims)
    writer = vtk.vtkXMLImageDataWriter()
    writer.SetInputData(grid)
    writer.SetFileName(str(path))
    assert writer.Write()


def _write_stl(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    sphere = vtk.vtkSphereSource()
    sphere.SetThetaResolution(8)
    sphere.SetPhiResolution(8)
    sphere.Update()
    writer = vtk.vtkSTLWriter()
    writer.SetInputData(sphere.GetOutput())
    writer.SetFileName(str(path))
    assert writer.Write()


def _write_vtm_bundle(root: Path, block_names=('inlet', 'outlet')) -> tuple[Path, list[Path]]:
    """生成带真实命名子块 .vti 的复合 .vtm 目录。"""
    sub_dir = root / 'cases'
    sub_dir.mkdir(parents=True, exist_ok=True)
    parts: list[Path] = []
    entries = []
    for index, name in enumerate(block_names):
        part = sub_dir / f'block_{index}.vti'
        _write_vti(part, dims=(3 + index, 3, 3))
        parts.append(part)
        entries.append(f'    <DataSet index="{index}" name="{name}" file="cases/block_{index}.vti"/>')
    vtm = root / 'cases.vtm'
    vtm.write_text(
        '<?xml version="1.0"?>\n'
        '<VTKFile type="vtkMultiBlockDataSet" version="1.0" byte_order="LittleEndian">\n'
        '  <vtkMultiBlockDataSet>\n'
        + '\n'.join(entries)
        + '\n  </vtkMultiBlockDataSet>\n'
        '</VTKFile>\n',
        encoding='utf-8',
    )
    return vtm, parts


def test_oss_independent_prefix_streaming_upload_all_formats_and_vtm(tmp_path, monkeypatch):
    """上传写入 OSS 科学制品桶独立前缀 ai4e/vis/uploads/{project}/{task}/{user}/{upload_id}/...，支持全格式与 VTM 文件夹联动。"""
    oss_mount = tmp_path / 'oss-bucket'
    oss_mount.mkdir()
    monkeypatch.setenv('OSS_MOUNT_PATH', str(oss_mount))
    monkeypatch.delenv('AI4E_VIS_UPLOAD_ROOT', raising=False)
    monkeypatch.delenv('AI4E_VIS_UPLOAD_OSS_ENDPOINT', raising=False)
    monkeypatch.setenv('AI4E_VIS_RUNTIME_DIR', str(tmp_path / 'runtime'))

    runtime, previous = Runtime(), app.state.runtime
    app.state.runtime = runtime
    try:
        cid = runtime.register({
            'username': 'jin',
            'file_roots': {},
            'sources': [],
            'bindings': [],
            'scope': {'project_id': 'prj_cae', 'task_id': 'tsk_lbm', 'scope_id': 'prj_cae:tsk_lbm', 'root': str(tmp_path / 'saved'), 'writable': True},
        })['context_id']
        headers = {'X-VIS-Context': cid}

        with TestClient(app) as client:
            sid = client.post('/api/phys/sessions', json={'context_id': cid, 'renderer': 'local'}, headers=headers).json()['session_id']

            # 1. 不支持的格式返回 422 中文提示
            bad = client.post('/api/artifacts', files=[('files', ('dump.bin', b'binary'))], headers=headers)
            assert bad.status_code == 422
            assert '暂不支持' in bad.json()['detail']

            # 2. STL 网格上传并落盘在独立 OSS 前缀，能够真实追加到三维场景
            stl_src = tmp_path / 'src' / 'wing.stl'
            _write_stl(stl_src)
            up_stl = client.post('/api/artifacts', files=[('files', ('wing.stl', stl_src.read_bytes()))], headers=headers)
            assert up_stl.status_code == 201, up_stl.text
            stl_item = up_stl.json()['items'][0]
            assert stl_item['view'] == 'mesh'
            assert stl_item['oss_key'].startswith('ai4e/vis/uploads/prj_cae/tsk_lbm/jin/up_')
            assert (oss_mount / stl_item['oss_key']).is_file()
            appended_stl = client.post(f'/api/phys/sessions/{sid}/sources', json={'context_id': cid, 'asset_id': stl_item['artifact_id']}, headers=headers)
            assert appended_stl.status_code == 200, appended_stl.text
            assert len(appended_stl.json()['spec']['sources']) == 1

            # 3. CSV 与 NPY 数据文件上传写入独立 OSS 前缀，并通过 _uploads 根预览/切片
            up_csv = client.post('/api/artifacts', files=[('files', ('forces.csv', b'step,cl\n1,0.12\n2,0.18\n'))], headers=headers)
            assert up_csv.status_code == 201, up_csv.text
            csv_item = up_csv.json()['items'][0]
            assert csv_item['view'] == 'table' and csv_item['root_id'] == '_uploads' and csv_item['path'] == csv_item['artifact_id']
            assert (oss_mount / csv_item['oss_key']).is_file()
            preview = client.get('/api/server-files/preview', params={'context_id': cid, 'root_id': '_uploads', 'path': csv_item['path']}, headers=headers)
            assert preview.status_code == 200 and preview.json()['columns'] == ['step', 'cl']

            npy_src = tmp_path / 'src' / 'pressure.npy'
            np.save(npy_src, np.arange(12.0).reshape(3, 4))
            up_npy = client.post('/api/artifacts', files=[('files', ('pressure.npy', npy_src.read_bytes()))], headers=headers)
            assert up_npy.status_code == 201, up_npy.text
            npy_item = up_npy.json()['items'][0]
            assert npy_item['view'] == 'tensor' and npy_item['root_id'] == '_uploads'
            ts = client.get('/api/server-files/tensor', params={'context_id': cid, 'root_id': '_uploads', 'path': npy_item['path']}, headers=headers)
            assert ts.status_code == 200 and ts.json()['shape'] == [3, 4]

            # 4. 孤立 .vtm 上传被拒绝并列出缺失子块
            vtm_dir = tmp_path / 'vtm_src'
            vtm_path, part_paths = _write_vtm_bundle(vtm_dir, ('inlet', 'outlet', 'wall'))
            lone_vtm = client.post('/api/artifacts', files=[('files', ('cases.vtm', vtm_path.read_bytes()))], headers=headers)
            assert lone_vtm.status_code == 422
            assert 'cases/block_0.vti' in lone_vtm.json()['detail']

            # 5. 带相对路径的 .vtm 文件夹整批上传：合并为 1 个主资产，打开时自动展开 3 个命名块
            batch_files = [('files', ('cases.vtm', vtm_path.read_bytes()))] + [
                ('files', (p.name, p.read_bytes())) for p in part_paths
            ]
            rel_paths = ['run_out/cases.vtm'] + [f'run_out/cases/{p.name}' for p in part_paths]
            up_vtm = client.post('/api/artifacts', files=batch_files, data={'relative_paths': rel_paths}, headers=headers)
            assert up_vtm.status_code == 201, up_vtm.text
            assert len(up_vtm.json()['items']) == 1
            vtm_item = up_vtm.json()['items'][0]
            assert vtm_item['blocks'] == 3 and vtm_item['companion_count'] == 3
            appended_vtm = client.post(f'/api/phys/sessions/{sid}/sources', json={'context_id': cid, 'asset_id': vtm_item['artifact_id']}, headers=headers)
            assert appended_vtm.status_code == 200, appended_vtm.text
            names = [s['name'] for s in appended_vtm.json()['spec']['sources']]
            assert 'cases.vtm · inlet' in names and 'cases.vtm · outlet' in names and 'cases.vtm · wall' in names

            client.delete(f'/api/phys/sessions/{sid}', params={'context_id': cid}, headers=headers)
    finally:
        runtime.shutdown()
        app.state.runtime = previous


def test_job_scan_deduplicates_vtm_companions_and_imports_blocks_as_one_quota(tmp_path, monkeypatch):
    """作业目录扫描折叠 .vtm 引用的附属 .vti，导入 .vtm 自动展开有效子块且仅计 1 个会话配额。"""
    runs = tmp_path / 'runs'
    attempt = runs / 'p/t/v1-r1/job-vtm/outputs/Execute_CAE/attempts/001'
    _write_vtm_bundle(attempt, ('fluid', 'solid', 'boundary'))
    (runs / 'p/t/v1-r1/job-vtm/run_report.json').write_text('{"ok":true}')
    monkeypatch.setenv('AI4E_VIS_RUNS_ROOT', str(runs))
    monkeypatch.delenv('AI4E_VIS_WORK_ROOT', raising=False)
    monkeypatch.setenv('AI4E_VIZ_MAX_SESSION_ASSETS', '2')

    policy = task_policy({'project_id': 'p', 'task_id': 't'})
    runtime, previous = Runtime(), app.state.runtime
    app.state.runtime = runtime
    try:
        cid = runtime.register({
            'username': 'tester', 'sources': [], 'bindings': [], 'job_results': [],
            'file_roots': policy['file_roots'], 'job_root': policy['job_root'],
            'scope': {'project_id': 'p', 'task_id': 't', 'scope_id': 'p:t', 'root': str(tmp_path / 'saved'), 'writable': True},
        })['context_id']
        with TestClient(app) as client:
            listed = client.get('/api/job-results', params={'context_id': cid}).json()['items']
            # 只露出主文件 cases.vtm，3 个附属 .vti 自动折叠
            assert len(listed) == 1
            assert listed[0]['name'] == 'cases.vtm'
            assert listed[0]['companion_count'] == 3

            sid = client.post('/api/phys/sessions', json={'context_id': cid, 'renderer': 'local'}).json()['session_id']
            # 配额上限仅为 2，但 3 块 .vtm 作为 1 个逻辑资产仍可顺利导入全部 3 块
            imported = client.post(f'/api/phys/sessions/{sid}/job-imports', json={
                'context_id': cid, 'request_id': 'import-vtm', 'artifact_ids': [listed[0]['artifact_id']],
            })
            assert imported.status_code == 200, imported.text
            sources = imported.json()['snapshot']['spec']['sources']
            assert len(sources) == 3
            assert [s['origin']['file_name'] for s in sources] == [
                'cases.vtm · fluid', 'cases.vtm · solid', 'cases.vtm · boundary',
            ]
            client.delete(f'/api/phys/sessions/{sid}', params={'context_id': cid})
    finally:
        runtime.shutdown()
        app.state.runtime = previous
