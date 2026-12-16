"""VIS 任务共享存储、旧个人目录兼容、工作区纳管、三维表面导出与内部中转接口验收测试。"""
import hashlib
import json
import time
from pathlib import Path

from fastapi.testclient import TestClient
import pytest
import vtk

from ai4e_viz.modules.dataAssets import source_fingerprint, task_visualization_scope
from ai4e_viz.modules.visIO import save_asset
from ai4e_viz.modules.visPhysField.producer import produce
from ai4e_viz.modules.visTaskManage import save_task_workspace
from ai4e_viz.service.api import app


def _make_sphere_vtp(path: Path, *, theta_res: int = 12, phi_res: int = 12) -> Path:
    """生成带点标量字段的合法 VTP 网格供无头导出与三维表面导出验证。"""
    src = vtk.vtkSphereSource()
    src.SetThetaResolution(theta_res)
    src.SetPhiResolution(phi_res)
    src.Update()
    poly = src.GetOutput()
    arr = vtk.vtkFloatArray()
    arr.SetName("pressure")
    for idx in range(poly.GetNumberOfPoints()):
        arr.InsertNextValue(float(idx) * 0.1)
    poly.GetPointData().AddArray(arr)
    writer = vtk.vtkXMLPolyDataWriter()
    writer.SetFileName(str(path))
    writer.SetInputData(poly)
    writer.SetDataModeToAscii()
    writer.SetCompressorTypeToNone()
    assert writer.Write() == 1
    return path


def _make_spec(mesh_path: Path, rel_path: str, *, job_id: str = "run_001", version_id: str = "v1") -> dict:
    sha = source_fingerprint(mesh_path)
    return {
        "schema_version": 1,
        "kind": "phys_field",
        "sources": [
            {
                "id": "src-sphere",
                "name": mesh_path.name,
                "ref": {"asset_id": "job-sphere", "revision": sha},
                "origin": {
                    "kind": "job",
                    "version_id": version_id,
                    "job_id": job_id,
                    "relative_path": rel_path,
                },
            }
        ],
        "pipeline": [],
        "layers": [
            {
                "id": "layer-sphere",
                "input": "src-sphere",
                "visible": True,
                "view": 0,
                "field": {"name": "pressure", "association": "point"},
                "style": {"opacity": 0.9},
            }
        ],
        "views": [{"id": 0, "background": [0.95, 0.96, 0.98]}],
        "link_groups": [],
        "time": {},
        "renderer": "local",
        "implementation": {"engine": "vtk", "schema": 1},
    }


def _wait_export(client: TestClient, base: str, export_id: str, headers: dict) -> dict:
    for _ in range(120):
        res = client.get(f"{base}/exports/{export_id}", headers=headers)
        assert res.status_code == 200, res.text
        data = res.json()
        if data["status"] in ("succeeded", "failed", "canceled"):
            return data
        time.sleep(0.05)
    raise AssertionError(f"export {export_id} timed out")


def test_scene3d_export_and_point_budget(tmp_path: Path):
    """B2：scene3d 导出产出符合 Report SceneManifest 的 scene.json 与 VTP，超预算明确拒收。"""
    mesh = _make_sphere_vtp(tmp_path / "sphere.vtp")
    spec = _make_spec(mesh, "outputs/sphere.vtp")
    bindings = [{"ref": spec["sources"][0]["ref"], "path": str(mesh), "data_revision": spec["sources"][0]["ref"]["revision"]}]

    out_ok = tmp_path / "out_ok"
    out_ok.mkdir()
    files = produce(bindings, spec, {"format": "scene3d"}, out_ok)
    names = [p.name for p in files]
    assert "scene.json" in names and "object_0.vtp" in names

    manifest = json.loads((out_ok / "scene.json").read_text(encoding="utf-8"))
    assert manifest["schema"] == 1
    assert len(manifest["objects"]) == 1
    obj = manifest["objects"][0]
    assert obj["file"] == "object_0.vtp"
    assert obj["array"] == "pressure" and obj["association"] == "points"
    assert len(obj["range"]) == 2 and obj["range"][1] > obj["range"][0]
    assert "camera" in manifest and len(manifest["background"]) == 3

    reader = vtk.vtkXMLPolyDataReader()
    reader.SetFileName(str(out_ok / "object_0.vtp"))
    reader.Update()
    parsed = reader.GetOutput()
    assert parsed.GetNumberOfPoints() > 0
    assert parsed.GetPointData().GetArray("pressure") is not None

    out_over = tmp_path / "out_over"
    out_over.mkdir()
    with pytest.raises(ValueError, match="scene3d_point_budget_exceeded"):
        produce(bindings, spec, {"format": "scene3d", "max_surface_points": 5}, out_over)


def test_task_shared_storage_legacy_fallback_workspace_and_internal_relay(tmp_path: Path, monkeypatch):
    """A1/A2/A3/B1/B3/C：验证任务共享写入、旧个人目录只读回落、工作区纳管与无会话内部中转全链路。"""
    access_root = tmp_path / "access"
    runs_root = tmp_path / "runs"
    ws_root = tmp_path / "workspaces"
    monkeypatch.setenv("AI4E_VIS_ACCESS_ROOT", str(access_root))
    monkeypatch.setenv("AI4E_VIS_RUNS_ROOT", str(runs_root))
    monkeypatch.setenv("AI4E_VIS_WORKSPACE_ROOT", str(ws_root))
    monkeypatch.delenv("AI4E_VIS_CONTROL_URL", raising=False)

    mesh_dir = runs_root / "p1" / "t1" / "outputs" / "solver" / "attempts" / "1"
    mesh_dir.mkdir(parents=True)
    mesh = _make_sphere_vtp(mesh_dir / "field.vtp")
    rel_path = "outputs/solver/attempts/1/field.vtp"
    spec = _make_spec(mesh, rel_path, job_id="run_alpha", version_id="v1")

    # 1. A2：在旧个人哈希目录下预置历史资产
    legacy_key = hashlib.sha256(json.dumps(["alice", "p1", "t1"]).encode()).hexdigest()
    legacy_scope = {
        "project_id": "p1",
        "task_id": "t1",
        "root": str(access_root / legacy_key / "visualizations"),
        "scope_id": legacy_key,
        "writable": True,
    }
    legacy_saved = save_asset(legacy_scope, spec, name="历史个人保存图", visualization_id="viz-legacy", actor_id="alice")
    assert legacy_saved["visualization_id"] == "viz-legacy"

    # 2. A1：在任务共享目录下保存新资产（记录 created_by / updated_by / source_job_ids）
    shared_scope = task_visualization_scope("p1", "t1", writable=True, user_id="bob")
    shared_saved = save_asset(shared_scope, spec, name="任务共享新图", visualization_id="viz-shared", actor_id="bob")
    assert shared_saved["created_by"] == "bob"
    assert shared_saved["source_job_ids"] == ["run_alpha"]

    # 3. A3：保存任务共享工作区修订
    ws_saved = save_task_workspace(
        "p1",
        "t1",
        spec=spec,
        source_origins={"src-sphere": spec["sources"][0]["origin"]},
        workspace_ui={"active_view": 0},
        updated_by="alice",
    )
    assert ws_saved["workspace_revision"] == 1

    token = app.state.runtime.control_token
    auth_headers = {"x-control-token": token}
    base = "/api/internal/projects/p1/tasks/t1/visualizations"

    with TestClient(app) as client:
        # C：无令牌或错误令牌一律 403
        assert client.get(base).status_code == 403
        assert client.get(base, headers={"x-control-token": "wrong"}).status_code == 403

        # A1/A2/A3：列表同时返回任务共享资产、旧个人回落资产及任务共享工作区
        listed = client.get(base, headers=auth_headers)
        assert listed.status_code == 200, listed.text
        by_id = {item["visualization_id"]: item for item in listed.json()["items"]}
        assert {"viz-shared", "viz-legacy", "workspace"}.issubset(by_id.keys()), by_id
        assert by_id["viz-shared"]["source_job_ids"] == ["run_alpha"]
        assert by_id["workspace"]["kind"] == "workspace" and by_id["workspace"]["revision"] == 1

        # 按 run_id 过滤：不匹配的作业被过滤掉
        filtered_miss = client.get(base, params={"run_id": "run_other"}, headers=auth_headers)
        assert filtered_miss.status_code == 200 and filtered_miss.json()["items"] == []

        # 不同任务严格隔离
        other_task = client.get("/api/internal/projects/p1/tasks/t2/visualizations", headers=auth_headers)
        assert other_task.status_code == 200 and other_task.json()["items"] == []

        # 读取固定修订（普通资产 + 旧个人回落 + 工作区）
        for vid in ("viz-shared", "viz-legacy", "workspace"):
            rd = client.get(f"{base}/{vid}", params={"revision": 1}, headers=auth_headers)
            assert rd.status_code == 200, (vid, rd.text)
            assert rd.json()["revision"] == 1

        # B3/B2：无浏览器 context_id 直接触发 PNG 与 scene3d 无头导出并下载校验
        for vid, fmt, expected_file in [
            ("viz-legacy", "png", "view.png"),
            ("viz-shared", "scene3d", "scene.json"),
            ("workspace", "scene3d", "object_0.vtp"),
        ]:
            created = client.post(
                f"{base}/{vid}/exports",
                json={"revision": 1, "options": {"format": fmt, "width": 320, "height": 200}},
                headers=auth_headers,
            )
            assert created.status_code == 202, (vid, fmt, created.text)
            done = _wait_export(client, f"{base}/{vid}", created.json()["export_id"], auth_headers)
            assert done["status"] == "succeeded", (vid, fmt, done)
            file_names = [f["name"] for f in done["files"]]
            assert expected_file in file_names, done

            dl = client.get(f"{base}/{vid}/exports/{done['export_id']}/files/{expected_file}", headers=auth_headers)
            assert dl.status_code == 200 and len(dl.content) > 0
            if fmt == "png":
                assert dl.content.startswith(b"\x89PNG")
            elif expected_file == "scene.json":
                assert json.loads(dl.content)["schema"] == 1
            elif expected_file.endswith(".vtp"):
                assert b"VTKFile" in dl.content

            if vid == "viz-shared":
                from ai4e_viz.modules.visIO.application import list_configurations_with_exports
                items = list_configurations_with_exports(shared_scope)
                current = next(item for item in items if item["visualization_id"] == vid)
                assert current["exports"][0]["export_id"] == done["export_id"]

            # B1：已有成品可经 /exports 列表查到，且不存在文件拒绝下载
            exp_list = client.get(f"{base}/{vid}/exports", params={"revision": 1}, headers=auth_headers)
            assert exp_list.status_code == 200
            assert any(e["export_id"] == done["export_id"] and e["status"] == "succeeded" for e in exp_list.json()["items"])
            assert client.get(f"{base}/{vid}/exports/{done['export_id']}/files/not-in-manifest.txt", headers=auth_headers).status_code == 422


def test_workspace_surface_tree(tmp_path, monkeypatch):
    """自动保存的网格和隐藏切片可单独取回，使用真实 VTK 文件并校验作业隔离。"""
    from ai4e_viz.modules.dataAssets import job_result_bindings, job_results
    from ai4e_viz.modules.visPhysField import default_spec
    from ai4e_viz.modules.visIO.surfaces import asset_listing, surface_bytes, workspace_data
    from ai4e_viz.modules.visIO.contracts import SurfaceSelection
    monkeypatch.setenv('AI4E_VIS_WORKSPACE_ROOT', str(tmp_path / 'workspaces'))
    monkeypatch.delenv('OSS_ACCESS_KEY_ID', raising=False)
    root = tmp_path / 'runs'
    mesh = root / 'v1/job1/outputs/solve/attempts/001/fields.vtk'
    mesh.parent.mkdir(parents=True)
    (root / 'v1/job1/run_report.json').write_text('{"ok":true}')
    volume = vtk.vtkImageData()
    volume.SetDimensions(6, 6, 6)
    values = vtk.vtkFloatArray()
    values.SetName('pressure')
    for i in range(216):
        values.InsertNextValue(i * 0.01)
    volume.GetPointData().SetScalars(values)
    writer = vtk.vtkDataSetWriter()
    writer.SetFileName(str(mesh))
    writer.SetInputData(volume)
    assert writer.Write()
    context = {'scope': {'project_id': 'p', 'task_id': 't', 'root': str(tmp_path / 'assets')},
               'job_root': 'runs', 'file_roots': {'runs': {'path': str(root), 'id': 'runs', 'name': 'runs'}}}
    identity = job_results(context)['items'][0]['artifact_id']
    bundle = job_result_bindings(context, [identity])
    spec = default_spec(bundle['sources'])
    sid = spec['sources'][0]['id']
    spec['pipeline'] = [{'id': 'section', 'name': '切面 1', 'input': sid, 'type': 'slice',
                         'parameters': {'origin': [2, 2, 2], 'normal': [1, 0, 0], 'crinkle': False}}]
    spec['layers'].append({'id': 'section-layer', 'input': 'section', 'visible': False, 'view': 0,
                           'field': {'name': 'pressure', 'association': 'point'}})
    image = mesh.with_name('result.png')
    image.write_bytes(b'test')
    asset = dict(key='png', file_name=image.name, root_id='runs', path=image.relative_to(root).as_posix(),
                 job_id='job1', version_id='v1')
    save_task_workspace('p', 't', spec=spec, source_origins={sid: spec['sources'][0]['origin']},
                        workspace_ui={'data_assets': [asset]}, updated_by='alice')
    tree = asset_listing(context, [])[0]
    assert tree['nodes'][1]['parent'] == sid
    assert tree['data'][0]['view'] == 'image'
    identity_before = tree['data'][0]['identity']
    assert len(identity_before) == 64 and image.name not in identity_before
    save_task_workspace('p', 't', spec=spec, source_origins={sid: spec['sources'][0]['origin']},
                        workspace_ui={'data_assets': [{**asset, 'key': 'other', 'path': 'other/result.png'}, asset]}, updated_by='alice')
    reordered = asset_listing(context, [])[0]['data']
    assert reordered[1]['identity'] == identity_before != reordered[0]['identity']
    assert workspace_data(context, 1, 0, 'job1', 'v1', 'image')['file_name'] == image.name
    with pytest.raises(PermissionError):
        workspace_data(context, 1, 0, 'job1', 'v2', 'image')
    with pytest.raises(ValueError, match='type_mismatch'):
        workspace_data(context, 1, 0, 'job1', 'v1', 'table')
    assert str(root) not in str(tree)
    opts = dict(context_id='ctx', job_id='job1', version_id='v1')
    selected = SurfaceSelection(**opts, visualization_id='workspace', revision=1, node='section')
    with pytest.raises(PermissionError):
        surface_bytes(context, selected.model_copy(update={'job_id': 'other'}))
    for choice in [selected, SurfaceSelection(**opts, artifact_id=identity)]:
        response = surface_bytes(context, choice)
        header, raw = response.split(b'\n', 1)
        info = json.loads(header)
        assert len(info['files']) == 1 and info['files'][0]['sha256'] == hashlib.sha256(raw).hexdigest()
        parsed = vtk.vtkXMLPolyDataReader()
        parsed.ReadFromInputStringOn()
        parsed.SetInputString(raw)
        parsed.Update()
        result = parsed.GetOutput()
        assert result.GetNumberOfPoints() and result.GetPointData().GetArray('pressure')
        if choice == selected:
            assert result.GetBounds()[:2] == (2, 2)
            assert info['scene']['objects'][0]['array'] == 'pressure'
        else:
            assert result.GetBounds()[:2] == (0, 5)
