"""PVD 与 VTKHDF 多时间步识别、轻量按帧校验、单资产配额与多窗口联动真实 VTK 与 HTTP 测试。"""
from __future__ import annotations

from pathlib import Path
import vtk
from vtkmodules.util.vtkAlgorithm import VTKPythonAlgorithmBase
from fastapi.testclient import TestClient

from ai4e_viz.modules.dataAssets import externalSources
from ai4e_viz.modules.dataAssets.access import task_policy
from ai4e_viz.service.api import app
from ai4e_viz.service.runtime import Runtime


def _write_vti(path: Path, value: float, dims=(4, 3, 1)) -> None:
    """写入带标量场 truth_u 与 prediction_u 的二维 ImageData。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    grid = vtk.vtkImageData()
    grid.SetDimensions(*dims)
    grid.SetSpacing(0.1, 0.1, 1.0)
    n = dims[0] * dims[1] * dims[2]
    for name, factor in (('truth_u', 1.0), ('prediction_u', 0.95), ('error_u', 0.05)):
        arr = vtk.vtkFloatArray()
        arr.SetName(name)
        arr.SetNumberOfTuples(n)
        arr.Fill(float(value) * factor)
        grid.GetPointData().AddArray(arr)
    writer = vtk.vtkXMLImageDataWriter()
    writer.SetInputData(grid)
    writer.SetFileName(str(path))
    assert writer.Write()


def _write_pvd_vti_series(root: Path, times: list[float], name: str = 'solution.pvd') -> tuple[Path, list[Path]]:
    """生成标准 PVD + frames/step_xxxx.vti 多时间步算例。"""
    frames_dir = root / 'frames'
    frames_dir.mkdir(parents=True, exist_ok=True)
    frame_paths: list[Path] = []
    entries = []
    for idx, t in enumerate(times):
        frame = frames_dir / f'step_{idx:04d}.vti'
        _write_vti(frame, value=t * 10.0 + 1.0)
        frame_paths.append(frame)
        entries.append(f'    <DataSet timestep="{t}" part="0" file="frames/{frame.name}"/>')
    pvd = root / name
    pvd.write_text(
        '<?xml version="1.0"?>\n'
        '<VTKFile type="Collection" version="0.1" byte_order="LittleEndian">\n'
        '  <Collection>\n'
        + '\n'.join(entries)
        + '\n  </Collection>\n'
        '</VTKFile>\n',
        encoding='utf-8',
    )
    return pvd, frame_paths


def _write_pvd_of_vtm_series(root: Path, times: list[float], name: str = 'multiblock.pvd') -> Path:
    """生成每帧指向多块 .vtm（每块含独立 .vti）的瞬态 PVD。"""
    entries = []
    for idx, t in enumerate(times):
        step_dir = root / f'step_{idx:04d}'
        step_dir.mkdir(parents=True, exist_ok=True)
        vtm_parts = []
        for b_idx, b_name in enumerate(('fluid', 'wake')):
            part = step_dir / f'{b_name}.vti'
            _write_vti(part, value=t * 10.0 + b_idx)
            vtm_parts.append(f'    <DataSet index="{b_idx}" name="{b_name}" file="{b_name}.vti"/>')
        vtm = step_dir / f'frame_{idx:04d}.vtm'
        vtm.write_text(
            '<?xml version="1.0"?>\n'
            '<VTKFile type="vtkMultiBlockDataSet" version="1.0" byte_order="LittleEndian">\n'
            '  <vtkMultiBlockDataSet>\n'
            + '\n'.join(vtm_parts)
            + '\n  </vtkMultiBlockDataSet>\n'
            '</VTKFile>\n',
            encoding='utf-8',
        )
        entries.append(f'    <DataSet timestep="{t}" part="0" file="step_{idx:04d}/{vtm.name}"/>')
    pvd = root / name
    pvd.write_text(
        '<?xml version="1.0"?>\n'
        '<VTKFile type="Collection" version="0.1" byte_order="LittleEndian">\n'
        '  <Collection>\n'
        + '\n'.join(entries)
        + '\n  </Collection>\n'
        '</VTKFile>\n',
        encoding='utf-8',
    )
    return pvd


class _TemporalPolySource(VTKPythonAlgorithmBase):
    """生成真实带时间步的 PolyData 供 vtkHDFWriter 写出标准时序 VTKHDF。"""

    def __init__(self, times: list[float]):
        super().__init__(nInputPorts=0, nOutputPorts=1, outputType='vtkPolyData')
        self._times = list(times)

    def RequestInformation(self, request, inInfo, outInfo):
        info = outInfo.GetInformationObject(0)
        if len(self._times) > 1:
            info.Set(vtk.vtkStreamingDemandDrivenPipeline.TIME_STEPS(), self._times, len(self._times))
            info.Set(vtk.vtkStreamingDemandDrivenPipeline.TIME_RANGE(), [self._times[0], self._times[-1]], 2)
        return 1

    def RequestData(self, request, inInfo, outInfo):
        info = outInfo.GetInformationObject(0)
        t = (
            info.Get(vtk.vtkStreamingDemandDrivenPipeline.UPDATE_TIME_STEP())
            if info.Has(vtk.vtkStreamingDemandDrivenPipeline.UPDATE_TIME_STEP())
            else self._times[0]
        )
        plane = vtk.vtkPlaneSource()
        plane.SetXResolution(3)
        plane.SetYResolution(2)
        plane.Update()
        poly = vtk.vtkPolyData.GetData(outInfo)
        poly.ShallowCopy(plane.GetOutput())
        arr = vtk.vtkFloatArray()
        arr.SetName('u')
        arr.SetNumberOfTuples(poly.GetNumberOfPoints())
        arr.Fill(float(t) * 100.0 + 2.0)
        poly.GetPointData().AddArray(arr)
        return 1


def _write_vtkhdf(path: Path, times: list[float]) -> Path:
    """使用 VTK 9.7 vtkHDFWriter 写出真实静态或时序 .vtkhdf 文件。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    src = _TemporalPolySource(times)
    writer = vtk.vtkHDFWriter()
    writer.SetInputConnection(src.GetOutputPort())
    writer.SetFileName(str(path))
    if len(times) > 1:
        writer.SetWriteAllTimeSteps(True)
    assert writer.Write() == 1
    return path


def test_pvd_and_vtkhdf_job_scan_single_asset_quota_and_multiview_sync(tmp_path, monkeypatch):
    """作业扫描折叠 PVD 帧与子块并输出 time_steps；PVD 与 VTKHDF 导入均保持单资产、各占 1/20 配额且多窗口同步切帧。"""
    runs = tmp_path / 'runs'
    attempt = runs / 'p/t/v1-r1/job-transient/outputs/Visualize/attempts/001'
    # 1. PVD 指向多块 VTM（3 帧 × 2 块）——导入后左侧仍须收敛为 1 个资产！
    _write_pvd_of_vtm_series(attempt / 'pvd_vtm', [0.0, 0.30000000000000004, 0.6], name='cae.pvd')
    # 2. 时序 VTKHDF（4 帧，含公共帧 0.0 / 0.3 / 0.6 与独有帧 0.9）
    _write_vtkhdf(attempt / 'fno_pred.vtkhdf', [0.0, 0.3, 0.6, 0.9])
    # 3. 静态 VTKHDF（单步，不虚构时间轴）
    _write_vtkhdf(attempt / 'static_mesh.vtkhdf', [0.0])
    (runs / 'p/t/v1-r1/job-transient/run_report.json').write_text('{"ok":true}')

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
            by_name = {item['name']: item for item in listed}
            # 附属 .vtm 与 .vti 全部折叠，只露出 3 个主资产
            assert set(by_name.keys()) == {'cae.pvd', 'fno_pred.vtkhdf', 'static_mesh.vtkhdf'}
            assert by_name['cae.pvd']['time_steps'] == 3
            assert by_name['cae.pvd']['companion_count'] == 9  # 3 .vtm + 6 .vti
            assert 'transient' in by_name['cae.pvd']['categories']
            assert by_name['fno_pred.vtkhdf']['time_steps'] == 4
            assert 'transient' in by_name['fno_pred.vtkhdf']['categories']
            assert 'time_steps' not in by_name['static_mesh.vtkhdf']
            assert by_name['static_mesh.vtkhdf']['categories'] == ['mesh']

            sid = client.post('/api/phys/sessions', json={'context_id': cid, 'renderer': 'local'}).json()['session_id']
            # 配额上限仅为 2：同时导入 1 个多块瞬态 PVD + 1 个 4 帧 VTKHDF 须成功，且各自只产生 1 个 source
            imported = client.post(f'/api/phys/sessions/{sid}/job-imports', json={
                'context_id': cid,
                'request_id': 'import-transient-pair',
                'artifact_ids': [by_name['cae.pvd']['artifact_id'], by_name['fno_pred.vtkhdf']['artifact_id']],
            })
            assert imported.status_code == 200, imported.text
            snap = imported.json()['snapshot']
            sources = snap['spec']['sources']
            assert len(sources) == 2
            # 浮点精度（PVD float64 vs VTKHDF float32）自动容差去重，不出现重复时间点
            assert len(snap['times']) == 4
            assert abs(snap['times'][1] - 0.3) < 1e-6

            # 再尝试导入第 3 个资产必须触发 2/2 配额上限拒绝
            over = client.post(f'/api/phys/sessions/{sid}/job-imports', json={
                'context_id': cid,
                'request_id': 'import-over-quota',
                'artifact_ids': [by_name['static_mesh.vtkhdf']['artifact_id']],
            })
            assert over.status_code == 422

            # 创建第 2 个三维渲染窗口，测试多窗口时间步联动推进
            v2 = client.post(f'/api/phys/sessions/{sid}/commands', json={
                'context_id': cid,
                'command': {'operation': 'view_create', 'view': 0},
            })
            assert v2.status_code == 200, v2.text
            assert len(v2.json()['spec']['views']) == 2

            # 步进到第 2 帧（t=0.3）：两个资产均成功匹配无缺帧，且 VTKHDF 标量场范围精确更新为 0.3*100+2 = 32.0
            stepped = client.post(f'/api/phys/sessions/{sid}/commands', json={
                'context_id': cid,
                'command': {'operation': 'playback', 'action': 'step', 'direction': 1},
            })
            assert stepped.status_code == 200, stepped.text
            step_snap = stepped.json()
            assert step_snap['missing'] == []
            assert abs(step_snap['spec']['time']['value'] - 0.3) < 1e-6
            vtkhdf_src = next(s for s in step_snap['spec']['sources'] if 'fno_pred.vtkhdf' in s['name'])
            u_field = next(f for f in step_snap['datasets'][vtkhdf_src['id']]['fields'] if f['name'] == 'u')
            assert abs(u_field['range'][0] - 32.0) < 1e-4

            # 切到仅 VTKHDF 拥有的 t=0.9：VTKHDF 更新到 92.0，PVD 明确标为缺帧（绝不插值）
            last_t = client.post(f'/api/phys/sessions/{sid}/commands', json={
                'context_id': cid,
                'command': {'operation': 'time', 'value': 0.9},
            })
            assert last_t.status_code == 200, last_t.text
            last_snap = last_t.json()
            pvd_src = next(s for s in last_snap['spec']['sources'] if 'cae.pvd' in s['name'])
            assert pvd_src['id'] in last_snap['missing']
            u_last = next(f for f in last_snap['datasets'][vtkhdf_src['id']]['fields'] if f['name'] == 'u')
            assert abs(u_last['range'][0] - 92.0) < 1e-4

            client.delete(f'/api/phys/sessions/{sid}', params={'context_id': cid})
    finally:
        runtime.shutdown()
        app.state.runtime = previous


def test_large_pvd_lightweight_per_frame_verification_and_tamper_detection(tmp_path, monkeypatch):
    """50 帧 PVD 注册与切帧走轻量 stat 校验，切帧不重算全部帧 SHA-256；篡改当前帧仍严格拦截。"""
    times = [round(i * 0.1, 3) for i in range(50)]
    pvd, frame_paths = _write_pvd_vti_series(tmp_path / 'big', times, name='wave50.pvd')

    hash_calls: list[str] = []
    real_fp = externalSources.fingerprint

    def counting_fp(path: Path) -> str:
        hash_calls.append(Path(path).name)
        return real_fp(path)

    monkeypatch.setattr(externalSources, 'fingerprint', counting_fp)

    from ai4e_viz.modules.dataAssets import serverFiles
    monkeypatch.setattr(serverFiles, 'fingerprint', counting_fp)
    from ai4e_viz.service import runtime as runtime_mod
    monkeypatch.setattr(runtime_mod, 'source_fingerprint', counting_fp)

    runtime = Runtime()
    try:
        binding = serverFiles.source_binding(pvd, pvd.name)
        registered = runtime.register(binding)
        context = runtime.context(registered['context_id'])
        # 注册 50 帧 PVD 仅对主 .pvd 计算哈希，不逐帧全量 SHA-256
        assert all(name == 'wave50.pvd' for name in hash_calls), f'unexpected frame hashing: {hash_calls}'
        assert len(context['bindings'][0]['dependencies']) == 50
        assert context['bindings'][0]['dependencies'][0]['mode'] == 'stat'

        hash_calls.clear()
        from ai4e_viz.modules.visDatasets import load_physical
        mesh, loaded_times = load_physical(context['sources'][0], context['bindings'], time=2.5)
        assert len(loaded_times) == 50
        assert abs(mesh.GetPointData().GetArray('truth_u').GetTuple1(0) - 26.0) < 1e-4
        # 切到第 25 帧只校验主 .pvd 哈希，不哈希任何子帧
        assert all(name == 'wave50.pvd' for name in hash_calls)

        # 篡改当前第 25 帧文件，再读取必须报 source_revision_mismatch
        frame_paths[25].write_bytes(frame_paths[25].read_bytes() + b'tampered')
        import pytest
        with pytest.raises(ValueError, match='source_revision_mismatch'):
            load_physical(context['sources'][0], context['bindings'], time=2.5)
    finally:
        runtime.shutdown()


def test_upload_pvd_folder_and_vtkhdf_temporal_validation(tmp_path, monkeypatch):
    """上传 PVD 文件夹自动折叠帧文件并返回 time_steps；缺帧被拒绝；上传多步 VTKHDF 返回 time_steps。"""
    oss_mount = tmp_path / 'oss-bucket'
    oss_mount.mkdir()
    monkeypatch.setenv('OSS_MOUNT_PATH', str(oss_mount))
    monkeypatch.delenv('AI4E_VIS_UPLOAD_ROOT', raising=False)
    monkeypatch.delenv('AI4E_VIS_UPLOAD_OSS_ENDPOINT', raising=False)
    monkeypatch.setenv('AI4E_VIS_RUNTIME_DIR', str(tmp_path / 'runtime'))

    pvd_dir = tmp_path / 'src_pvd'
    pvd_path, frame_paths = _write_pvd_vti_series(pvd_dir, [0.0, 0.5, 1.0], name='flow.pvd')
    hdf_path = _write_vtkhdf(tmp_path / 'src_hdf' / 'flow.vtkhdf', [0.0, 0.2, 0.4])

    runtime, previous = Runtime(), app.state.runtime
    app.state.runtime = runtime
    try:
        cid = runtime.register({
            'username': 'jin',
            'file_roots': {},
            'sources': [],
            'bindings': [],
            'scope': {'project_id': 'prj_t', 'task_id': 'tsk_t', 'scope_id': 'prj_t:tsk_t', 'root': str(tmp_path / 'saved'), 'writable': True},
        })['context_id']
        headers = {'X-VIS-Context': cid}

        with TestClient(app) as client:
            # 1. 孤立 PVD 缺帧被 422 拒绝并列出缺失帧
            lone = client.post('/api/artifacts', files=[('files', ('flow.pvd', pvd_path.read_bytes()))], headers=headers)
            assert lone.status_code == 422
            assert 'frames/step_0000.vti' in lone.json()['detail']

            # 2. PVD 完整文件夹上传：合并成 1 条资产且带 time_steps=3
            batch_files = [('files', ('flow.pvd', pvd_path.read_bytes()))] + [
                ('files', (p.name, p.read_bytes())) for p in frame_paths
            ]
            rel_paths = ['run/flow.pvd'] + [f'run/frames/{p.name}' for p in frame_paths]
            up_pvd = client.post('/api/artifacts', files=batch_files, data={'relative_paths': rel_paths}, headers=headers)
            assert up_pvd.status_code == 201, up_pvd.text
            assert len(up_pvd.json()['items']) == 1
            assert up_pvd.json()['items'][0]['time_steps'] == 3
            assert up_pvd.json()['items'][0]['companion_count'] == 3

            # 3. 多时间步 VTKHDF 单文件上传：带 time_steps=3 且能直接打开驱动时间轴
            up_hdf = client.post('/api/artifacts', files=[('files', ('flow.vtkhdf', hdf_path.read_bytes()))], headers=headers)
            assert up_hdf.status_code == 201, up_hdf.text
            hdf_item = up_hdf.json()['items'][0]
            assert hdf_item['time_steps'] == 3

            sid = client.post('/api/phys/sessions', json={'context_id': cid, 'renderer': 'local'}, headers=headers).json()['session_id']
            opened = client.post(f'/api/phys/sessions/{sid}/sources', json={'context_id': cid, 'asset_id': hdf_item['artifact_id']}, headers=headers)
            assert opened.status_code == 200, opened.text
            import pytest
            assert opened.json()['times'] == pytest.approx([0.0, 0.2, 0.4], rel=1e-6)
            client.delete(f'/api/phys/sessions/{sid}', params={'context_id': cid}, headers=headers)
    finally:
        runtime.shutdown()
        app.state.runtime = previous


def test_importing_shorter_transient_case_after_later_frame_or_delete_aligns_time(tmp_path):
    """在较长瞬态案例停留在末尾帧（如 t=0.7）时再导入较短案例（0.0~0.5），或删空后重导，不应出现假缺帧。"""
    import pytest

    runtime, previous = Runtime(), app.state.runtime
    app.state.runtime = runtime
    try:
        cid = runtime.register({
            'username': 'tester',
            'file_roots': {},
            'sources': [],
            'bindings': [],
            'scope': {'project_id': 'p', 'task_id': 't', 'scope_id': 'p:t', 'root': str(tmp_path / 'saved'), 'writable': False},
        })['context_id']
        with TestClient(app) as client:
            sid = client.post('/api/phys/sessions', json={'context_id': cid, 'renderer': 'local'}).json()['session_id']
            base = f'/api/phys/sessions/{sid}'

            # 1. 导入 8 帧圆柱绕流（0.0 ~ 0.7）并切到末尾帧 t=0.7
            r1 = client.post(f'{base}/examples', json={'context_id': cid, 'example_id': 'transient-pvd-wake'})
            assert r1.status_code == 200, r1.text
            t_end = client.post(f'{base}/commands', json={'context_id': cid, 'command': {'operation': 'time', 'value': 0.7}})
            assert t_end.status_code == 200, t_end.text
            assert t_end.json()['spec']['time']['value'] == pytest.approx(0.7)

            # 2. 此时导入 6 帧三维热传导（0.0 ~ 0.5）：自动对齐到共同有效时刻 t=0.5，两个来源均无缺帧且完整读出物理量
            r2 = client.post(f'{base}/examples', json={'context_id': cid, 'example_id': 'transient-pvd-heat'})
            assert r2.status_code == 200, r2.text
            snap2 = r2.json()
            assert snap2['missing'] == []
            assert snap2['spec']['time']['value'] == pytest.approx(0.5)
            heat_src = next(s for s in snap2['spec']['sources'] if '热传导' in s['name'])
            assert any(f['name'] == 'temperature' for f in snap2['datasets'][heat_src['id']]['fields'])

            # 3. 显式切到 t=0.7：较短的热传导案例仍如实报告缺帧，不做伪插值
            t_miss = client.post(f'{base}/commands', json={'context_id': cid, 'command': {'operation': 'time', 'value': 0.7}})
            assert t_miss.status_code == 200, t_miss.text
            assert heat_src['id'] in t_miss.json()['missing']

            # 4. 删掉所有来源后，残留的 t=0.7 被清空；再重新导入 6 帧热传导应从 t=0.0 正常加载且无缺帧
            for s in list(snap2['spec']['sources']):
                rm = client.post(f'{base}/commands', json={'context_id': cid, 'command': {'operation': 'source_remove', 'id': s['id'], 'cascade': True}})
                assert rm.status_code == 200, rm.text
            empty_snap = client.get(base, params={'context_id': cid}).json()['snapshot']
            assert empty_snap['times'] == []
            assert empty_snap['spec']['time'].get('value') is None

            r3 = client.post(f'{base}/examples', json={'context_id': cid, 'example_id': 'transient-pvd-heat'})
            assert r3.status_code == 200, r3.text
            snap3 = r3.json()
            assert snap3['missing'] == []
            assert snap3['spec']['time']['value'] == pytest.approx(0.0)
            assert any(f['name'] == 'temperature' for f in snap3['datasets'][snap3['spec']['sources'][0]['id']]['fields'])

            client.delete(base, params={'context_id': cid})
    finally:
        runtime.shutdown()
        app.state.runtime = previous
