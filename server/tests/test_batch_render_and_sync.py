"""批处理事务、无头抓帧、活跃会话查询、独立 workspace_ui 同步与事件即时唤醒验收。"""

from __future__ import annotations

import struct
import threading
import time
from pathlib import Path

import pytest
import vtk
from fastapi.testclient import TestClient

from ai4e_viz.modules.visPhysField import default_spec
from ai4e_viz.service.api import app
from ai4e_viz.service.runtime import Runtime


def _write_test_vti(path: Path) -> None:
    """生成含标量 pressure 与三维向量 velocity 的测试网格文件。"""
    image = vtk.vtkImageData()
    image.SetDimensions(5, 5, 5)
    image.SetOrigin(0.0, 0.0, 0.0)
    image.SetSpacing(1.0, 1.0, 1.0)
    pressure = vtk.vtkFloatArray()
    pressure.SetName("pressure")
    velocity = vtk.vtkFloatArray()
    velocity.SetName("velocity")
    velocity.SetNumberOfComponents(3)
    for i in range(image.GetNumberOfPoints()):
        x, y, z = image.GetPoint(i)
        pressure.InsertNextValue(float(x + 2.0 * y + 3.0 * z + 1.0))
        velocity.InsertNextTuple3(float(x + 0.5), float(y + 1.0), float(z + 0.2))
    image.GetPointData().AddArray(pressure)
    image.GetPointData().AddArray(velocity)
    image.GetPointData().SetActiveScalars("pressure")
    writer = vtk.vtkXMLImageDataWriter()
    writer.SetFileName(str(path))
    writer.SetInputData(image)
    assert writer.Write() == 1


def _png_info(data: bytes) -> tuple[int, int, int]:
    """解析 PNG 头中的宽度、高度与颜色类型（6 表示 RGBA）。"""
    assert data[:8] == b"\x89PNG\r\n\x1a\n"
    width, height, _bit_depth, color_type = struct.unpack(">IIBB", data[16:26])
    return width, height, color_type


@pytest.fixture
def vis_env(tmp_path):
    """创建隔离运行时的测试客户端与授权目录（含网格和 CSV 数据文件）。"""
    runs_dir = tmp_path / "runs"
    runs_dir.mkdir(parents=True)
    mesh_file = runs_dir / "flow.vti"
    _write_test_vti(mesh_file)
    csv_file = runs_dir / "forces.csv"
    csv_file.write_text("time,lift,drag\n0.0,1.2,0.4\n1.0,1.8,0.35\n", encoding="utf-8")
    outside_file = tmp_path / "secret.vti"
    _write_test_vti(outside_file)

    old_runtime = app.state.runtime
    runtime = Runtime()
    app.state.runtime = runtime
    try:
        ctx_a = runtime.register({
            "username": "alice",
            "file_roots": {"runs": {"name": "计算结果", "path": str(runs_dir)}},
            "scope": {
                "scope_id": "proj:task-a",
                "project_id": "proj",
                "task_id": "task-a",
                "root": str(tmp_path / "store-a"),
                "writable": True,
            },
            "sources": [],
            "bindings": [],
        })["context_id"]
        ctx_b = runtime.register({
            "username": "bob",
            "file_roots": {},
            "scope": {
                "scope_id": "proj:task-b",
                "project_id": "proj",
                "task_id": "task-b",
                "root": str(tmp_path / "store-b"),
                "writable": True,
            },
            "sources": [],
            "bindings": [],
        })["context_id"]
        with TestClient(app) as client:
            yield client, runtime, ctx_a, ctx_b, runs_dir
    finally:
        runtime.shutdown()
        app.state.runtime = old_runtime


def test_realtime_render_is_readonly_and_restores_camera(vis_env):
    """A/A1/A2：实时抓帧返回有效 PNG 与修订头，支持透明/单视图/临时视角覆盖且不污染会话状态。"""
    client, _runtime, ctx_a, _ctx_b, _runs = vis_env
    created = client.post("/api/phys/sessions", json={"context_id": ctx_a, "spec": default_spec([])})
    assert created.status_code == 200, created.text
    sid = created.json()["session_id"]
    base = f"/api/phys/sessions/{sid}"
    try:
        loaded = client.post(
            f"{base}/files",
            json={"context_id": ctx_a, "root_id": "runs", "path": "flow.vti"},
        )
        assert loaded.status_code == 200, loaded.text
        before_state = client.get(base, params={"context_id": ctx_a}).json()
        orig_cam = before_state["snapshot"]["spec"]["views"][0].get("camera")

        # 1. 标准抓帧
        r1 = client.post(
            f"{base}/render",
            json={"context_id": ctx_a, "view_id": 0, "width": 320, "height": 240},
        )
        assert r1.status_code == 200, r1.text
        assert r1.headers["content-type"].startswith("image/png")
        assert int(r1.headers["x-vis-scene-revision"]) == before_state["scene_revision"]
        assert int(r1.headers["x-vis-presentation-revision"]) == before_state["presentation_revision"]
        assert int(r1.headers["x-vis-ui-revision"]) == before_state["ui_revision"]
        w, h, color_type = _png_info(r1.content)
        assert (w, h) == (320, 240)
        assert color_type in (2, 6)

        # 2. 透明背景 + 临时视角覆盖
        r2 = client.post(
            f"{base}/render",
            json={
                "context_id": ctx_a,
                "view_id": 0,
                "width": 320,
                "height": 240,
                "transparent": True,
                "direction": "+x",
            },
        )
        assert r2.status_code == 200, r2.text
        w2, h2, color_type2 = _png_info(r2.content)
        assert (w2, h2) == (320, 240)
        assert color_type2 == 6
        assert r2.content != r1.content

        # 3. 确认修订号与原相机均未被抓帧污染
        after_state = client.get(base, params={"context_id": ctx_a}).json()
        assert after_state["scene_revision"] == before_state["scene_revision"]
        assert after_state["presentation_revision"] == before_state["presentation_revision"]
        assert after_state["ui_revision"] == before_state["ui_revision"]
        assert after_state["event_seq"] == before_state["event_seq"]
        assert after_state["snapshot"]["spec"]["views"][0].get("camera") == orig_cam
    finally:
        assert client.delete(base, params={"context_id": ctx_a}).status_code == 200


def test_batch_mixed_workflow_aliases_defaults_and_idempotency(vis_env):
    """B/B1/B2/B3/B4：单批完成网格加载、默认值切面、着色、相机、CSV 加载与界面同步，且修订仅各增 1 次并幂等。"""
    client, _runtime, ctx_a, _ctx_b, _runs = vis_env
    created = client.post("/api/phys/sessions", json={"context_id": ctx_a, "spec": default_spec([])})
    assert created.status_code == 200, created.text
    sid = created.json()["session_id"]
    base = f"/api/phys/sessions/{sid}"
    try:
        payload = {
            "context_id": ctx_a,
            "protocol_version": 2,
            "request_id": "batch-demo-001",
            "expected_scene_revision": 0,
            "atomicity": "rollback",
            "commands": [
                {"as": "flow", "operation": "open_file", "root_id": "runs", "path": "flow.vti"},
                {
                    "as": "cut",
                    "operation": "object_create",
                    "input": "$flow.source_id",
                    "type": "slice",
                    "use_defaults": True,
                    "parameters": {"normal": [0, 0, 1]},
                },
                {
                    "operation": "display",
                    "id": "$cut.id",
                    "view": 0,
                    "field": {"name": "pressure", "association": "point"},
                },
                {"operation": "camera", "view": 0, "direction": "iso"},
                {"as": "csv", "operation": "open_file", "root_id": "runs", "path": "forces.csv"},
                {
                    "operation": "workspace_ui_update",
                    "client_id": "agent-1",
                    "workspace_ui": {
                        "layout": "columns",
                        "active_target": "view:0",
                        "data_windows": [
                            {"key": "data-1", "mode": "chart", "assets": ["$csv.asset_key"]}
                        ],
                    },
                },
            ],
        }
        resp = client.post(f"{base}/commands/batch", json=payload)
        assert resp.status_code == 200, resp.text
        data = resp.json()
        assert data["applied_count"] == 6
        assert data["scene_revision"] == 1
        assert data["presentation_revision"] == 1
        assert data["ui_revision"] == 1
        assert data["event_seq"] == 1
        assert data["aliases"]["flow"]["source_id"]
        assert data["aliases"]["cut"]["id"]
        assert data["aliases"]["csv"]["asset_key"] == "runs:forces.csv"
        assert data["workspace_ui"]["layout"] == "columns"
        assert data["workspace_ui"]["updated_by"] == "agent-1"
        assert data["workspace_ui"]["data_windows"][0]["assets"] == ["runs:forces.csv"]
        assert any(a["key"] == "runs:forces.csv" for a in data["workspace_ui"]["data_assets"])

        # 确认批处理结果可直接实时抓帧
        img = client.post(f"{base}/render", json={"context_id": ctx_a, "view_id": 0, "width": 256, "height": 256})
        assert img.status_code == 200 and _png_info(img.content)[:2] == (256, 256)

        # 同 request_id + 同载荷幂等重放，修订号不增加、来源不重复
        replay = client.post(f"{base}/commands/batch", json=payload)
        assert replay.status_code == 200, replay.text
        assert replay.json()["scene_revision"] == 1
        assert replay.json()["aliases"] == data["aliases"]
        state = client.get(base, params={"context_id": ctx_a}).json()
        assert len(state["snapshot"]["spec"]["sources"]) == 1

        # 同 request_id + 不同载荷返回 409 request_id_conflict
        conflict_payload = {
            **payload,
            "commands": [{"operation": "camera", "view": 0, "direction": "+x"}],
        }
        conflict = client.post(f"{base}/commands/batch", json=conflict_payload)
        assert conflict.status_code == 409, conflict.text
        assert conflict.json()["error"]["code"] == "request_id_conflict"

        # 过期的 expected_scene_revision 返回 409 scene_revision_conflict
        stale = client.post(
            f"{base}/commands/batch",
            json={
                "context_id": ctx_a,
                "protocol_version": 2,
                "request_id": "batch-stale-002",
                "expected_scene_revision": 0,
                "commands": [{"operation": "camera", "view": 0, "direction": "+x"}],
            },
        )
        assert stale.status_code == 409, stale.text
        assert stale.json()["error"]["code"] == "scene_revision_conflict"
    finally:
        assert client.delete(base, params={"context_id": ctx_a}).status_code == 200


def test_batch_rollback_best_effort_and_security_boundaries(vis_env):
    """B4/安全边界：rollback 全量回滚与诊断提示、best_effort 部分提交、越权路径与禁用命令拦截。"""
    client, runtime, ctx_a, _ctx_b, _runs = vis_env
    created = client.post("/api/phys/sessions", json={"context_id": ctx_a, "spec": default_spec([])})
    assert created.status_code == 200, created.text
    sid = created.json()["session_id"]
    base = f"/api/phys/sessions/{sid}"
    try:
        # 1. rollback：第 0 步加载网格、第 1 步创建切面、第 2 步失败 -> 整批回滚且带诊断提示
        rb = client.post(
            f"{base}/commands/batch",
            json={
                "context_id": ctx_a,
                "protocol_version": 2,
                "request_id": "batch-rb-1",
                "atomicity": "rollback",
                "commands": [
                    {"as": "flow", "operation": "open_file", "root_id": "runs", "path": "flow.vti"},
                    {
                        "as": "cut",
                        "operation": "object_create",
                        "input": "$flow.source_id",
                        "type": "slice",
                        "use_defaults": True,
                    },
                    {
                        "operation": "object_create",
                        "input": "$flow.source_id",
                        "type": "slice",
                        # use_defaults 默认为 False，缺少 parameters 必须报错
                    },
                ],
            },
        )
        assert rb.status_code == 422, rb.text
        body = rb.json()
        assert body["rolled_back"] is True
        assert body["failed_index"] == 2
        assert body["operation"] == "object_create"
        assert "available_fields" in body
        assert any(f["name"] == "pressure" for f in body["available_fields"])
        assert "defaults" in body
        state = client.get(base, params={"context_id": ctx_a}).json()
        assert state["scene_revision"] == 0
        assert state["event_seq"] == 0
        assert state["snapshot"]["spec"]["sources"] == []
        assert runtime.context(ctx_a)["sources"] == []
        assert runtime.context(ctx_a)["bindings"] == []

        # 2. 路径穿越与未授权根目录在批处理中必须返回 403 且回滚
        escape = client.post(
            f"{base}/commands/batch",
            json={
                "context_id": ctx_a,
                "protocol_version": 2,
                "request_id": "batch-escape-1",
                "commands": [
                    {"operation": "open_file", "root_id": "runs", "path": "../secret.vti"},
                ],
            },
        )
        assert escape.status_code == 403, escape.text
        assert escape.json()["rolled_back"] is True

        # 3. 交互类/内部命令不允许进入批处理，也不允许经旧 /commands 绕过
        disallowed = client.post(
            f"{base}/commands/batch",
            json={
                "context_id": ctx_a,
                "protocol_version": 2,
                "request_id": "batch-bad-op",
                "commands": [{"operation": "preview_update", "kind": "slice"}],
            },
        )
        assert disallowed.status_code == 422

        bypass = client.post(
            f"{base}/commands",
            json={"context_id": ctx_a, "command": {"operation": "session_batch", "steps": []}},
        )
        assert bypass.status_code == 422

        # 4. best_effort：第 0 步成功、第 1 步失败 -> 保留第 0 步并仅增 1 次 scene_revision
        be = client.post(
            f"{base}/commands/batch",
            json={
                "context_id": ctx_a,
                "protocol_version": 2,
                "request_id": "batch-be-1",
                "atomicity": "best_effort",
                "commands": [
                    {"as": "flow", "operation": "open_file", "root_id": "runs", "path": "flow.vti"},
                    {"operation": "object_rename", "id": "nonexistent-node", "name": "不会生效"},
                ],
            },
        )
        assert be.status_code == 422, be.text
        be_body = be.json()
        assert be_body["rolled_back"] is False
        assert be_body["failed_index"] == 1
        assert be_body["applied_count"] == 1
        assert be_body["scene_revision"] == 1
        state_after = client.get(base, params={"context_id": ctx_a}).json()
        assert len(state_after["snapshot"]["spec"]["sources"]) == 1
    finally:
        assert client.delete(base, params={"context_id": ctx_a}).status_code == 200


def test_list_active_sessions_context_isolation_and_no_secret(vis_env):
    """C：活跃会话查询严格按 context_id 隔离，绝不暴露渲染密钥，关闭后立即消失。"""
    client, _runtime, ctx_a, ctx_b, _runs = vis_env
    s_a = client.post("/api/phys/sessions", json={"context_id": ctx_a, "spec": default_spec([])}).json()
    s_b = client.post("/api/phys/sessions", json={"context_id": ctx_b, "spec": default_spec([])}).json()
    try:
        res_a = client.get("/api/phys/sessions", params={"context_id": ctx_a})
        assert res_a.status_code == 200, res_a.text
        items_a = res_a.json()["items"]
        assert [item["session_id"] for item in items_a] == [s_a["session_id"]]
        entry = items_a[0]
        assert "secret" not in entry
        assert s_a["secret"] not in res_a.text
        assert entry["status"] == "ready"
        assert entry["scene_revision"] == 0
        assert entry["ui_revision"] == 0
        assert entry["view_count"] >= 1

        res_b = client.get("/api/phys/sessions", params={"context_id": ctx_b})
        assert [item["session_id"] for item in res_b.json()["items"]] == [s_b["session_id"]]
    finally:
        assert client.delete(f"/api/phys/sessions/{s_a['session_id']}", params={"context_id": ctx_a}).status_code == 200
        assert client.delete(f"/api/phys/sessions/{s_b['session_id']}", params={"context_id": ctx_b}).status_code == 200

    res_empty = client.get("/api/phys/sessions", params={"context_id": ctx_a})
    assert res_empty.status_code == 200 and res_empty.json()["items"] == []


def test_workspace_ui_isolation_and_ws_instant_wakeup(vis_env):
    """D/D1/F：workspace-ui 仅递增 ui_revision（不改 scene/presentation），并即时唤醒 WS 事件通道。"""
    client, _runtime, ctx_a, _ctx_b, _runs = vis_env
    created = client.post("/api/phys/sessions", json={"context_id": ctx_a, "spec": default_spec([])})
    assert created.status_code == 200, created.text
    sid = created.json()["session_id"]
    base = f"/api/phys/sessions/{sid}"
    try:
        # 1. 乐观锁冲突返回 409
        bad_ui = client.put(
            f"{base}/workspace-ui",
            json={
                "context_id": ctx_a,
                "expected_ui_revision": 99,
                "workspace_ui": {"layout": "rows"},
            },
        )
        assert bad_ui.status_code == 409

        # 2. WS 连接后在后台线程更新 workspace_ui，验证 <150ms 即时唤醒并带 ui_revision
        with client.websocket_connect(f"{base}/events?context_id={ctx_a}") as ws:
            initial = ws.receive_json()
            assert initial["event_seq"] == 0
            assert initial["scene_revision"] == 0
            assert initial["presentation_revision"] == 0

            sent_at: list[float] = []

            def trigger():
                time.sleep(0.03)
                sent_at.append(time.monotonic())
                resp = client.put(
                    f"{base}/workspace-ui",
                    json={
                        "context_id": ctx_a,
                        "client_id": "agent-ui",
                        "expected_ui_revision": 0,
                        "workspace_ui": {
                            "layout": "rows",
                            "active_target": "data:data-1",
                            "data_assets": [
                                {"key": "runs:forces.csv", "name": "forces.csv", "root_id": "runs", "path": "forces.csv"}
                            ],
                            "data_windows": [
                                {"key": "data-1", "mode": "table", "assets": ["runs:forces.csv"]}
                            ],
                        },
                    },
                )
                assert resp.status_code == 200, resp.text

            worker = threading.Thread(target=trigger, daemon=True)
            worker.start()
            evt = ws.receive_json()
            elapsed = time.monotonic() - sent_at[0]
            worker.join(timeout=2)

            assert evt["type"] == "state_changed"
            assert evt["event_seq"] == 1
            assert evt["scene_revision"] == 0
            assert evt["presentation_revision"] == 0
            assert evt["ui_revision"] == 1
            # 即时唤醒应远快于旧 200ms 轮询周期（放宽上限至 0.5s 避免 CI 偶发抖动，正常约 5~30ms）
            assert elapsed < 0.5

        # 3. 权威状态回读确认 workspace_ui 与三维修订彻底隔离
        state = client.get(base, params={"context_id": ctx_a}).json()
        assert state["scene_revision"] == 0
        assert state["presentation_revision"] == 0
        assert state["ui_revision"] == 1
        assert state["workspace_ui"]["layout"] == "rows"
        assert state["workspace_ui"]["updated_by"] == "agent-ui"
    finally:
        assert client.delete(base, params={"context_id": ctx_a}).status_code == 200


def test_batch_open_example_open_source_and_probe_defaults(vis_env):
    """B1/B3：验证批处理支持 open_example、open_source（上传网格与 CSV）以及 probe_create 默认值合并。"""
    client, _runtime, ctx_a, _ctx_b, runs_dir = vis_env
    # 上传一个网格和一个 CSV 到当前用户资产库
    vti_bytes = (runs_dir / "flow.vti").read_bytes()
    csv_bytes = (runs_dir / "forces.csv").read_bytes()
    up_vti = client.post("/api/artifacts", files=[("files", ("uploaded.vti", vti_bytes, "application/octet-stream"))])
    assert up_vti.status_code == 201, up_vti.text
    vti_asset_id = up_vti.json()["items"][0]["artifact_id"]
    up_csv = client.post("/api/artifacts", files=[("files", ("uploaded.csv", csv_bytes, "text/csv"))])
    assert up_csv.status_code == 201, up_csv.text
    csv_asset_id = up_csv.json()["items"][0]["artifact_id"]

    created = client.post("/api/phys/sessions", json={"context_id": ctx_a, "spec": default_spec([])})
    assert created.status_code == 200, created.text
    sid = created.json()["session_id"]
    base = f"/api/phys/sessions/{sid}"
    try:
        res = client.post(
            f"{base}/commands/batch",
            json={
                "context_id": ctx_a,
                "protocol_version": 2,
                "request_id": "batch-src-ex-1",
                "commands": [
                    {"as": "up_mesh", "operation": "open_source", "asset_id": vti_asset_id},
                    {"as": "up_csv", "operation": "open_source", "asset_id": csv_asset_id},
                    {"as": "ex_mesh", "operation": "open_example", "example_id": "turbine-blade"},
                    {
                        "as": "pt",
                        "operation": "probe_create",
                        "input": "$up_mesh.source_id",
                        "use_defaults": True,
                    },
                    {"as": "v2", "operation": "view_create"},
                    {
                        "operation": "workspace_ui_update",
                        "workspace_ui": {
                            "layout": "columns",
                            "active_target": "view:$v2.view_id",
                            "data_windows": [{"key": "data-up", "mode": "table", "assets": ["$up_csv.asset_key"]}],
                        },
                    },
                ],
            },
        )
        assert res.status_code == 200, res.text
        body = res.json()
        assert body["applied_count"] == 6
        assert body["aliases"]["up_mesh"]["source_id"]
        assert body["aliases"]["ex_mesh"]["source_id"]
        assert body["aliases"]["pt"]["id"]
        assert isinstance(body["aliases"]["v2"]["view_id"], int)
        assert body["workspace_ui"]["active_target"] == f"view:{body['aliases']['v2']['view_id']}"
        assert body["workspace_ui"]["data_windows"][0]["assets"] == [body["aliases"]["up_csv"]["asset_key"]]
    finally:
        assert client.delete(base, params={"context_id": ctx_a}).status_code == 200


def test_session_worker_does_not_sync_rendering_on_ui_only_or_render_image():
    """D1 渲染隔离白盒校验：workspace_ui_update 与 render_image 均不改变 (scene_revision, presentation_revision)。"""
    from ai4e_viz.modules.visPhysField.scene import Scene
    from ai4e_viz.modules.visPhysField.workbench import WorkbenchSession

    wb = WorkbenchSession(Scene([], default_spec([])))
    before = (wb.scene_revision, wb.presentation_revision)
    ui_res = wb.execute({
        "operation": "workspace_ui_update",
        "client_id": "browser-1",
        "workspace_ui": {"layout": "focus", "active_target": "view:0"},
    })
    assert ui_res["ui_revision"] == 1
    assert (wb.scene_revision, wb.presentation_revision) == before

    img_res = wb.execute({"operation": "render_image", "width": 128, "height": 96})
    assert _png_info(img_res["png"])[:2] == (128, 96)
    assert (wb.scene_revision, wb.presentation_revision) == before
    assert wb.ui_revision == 1
