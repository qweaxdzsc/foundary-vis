"""任务级共享工作区 OSS 持久化、单人租约锁与跨协作者恢复 HTTP/WS 集成测试。"""

from __future__ import annotations

from pathlib import Path
import sqlite3
import vtk
from fastapi.testclient import TestClient

from ai4e_viz.infrastructure.config import configured_database_path
from ai4e_viz.modules.dataAssets import access as data_access
from ai4e_viz.modules.dataAssets.serverFiles import CASE_DIR
from ai4e_viz.service.api import app
from ai4e_viz.service.runtime import Runtime


def _write_vti(path: Path, *, offset: float = 0.0) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    mesh = vtk.vtkImageData()
    mesh.SetDimensions(4, 4, 4)
    field = vtk.vtkFloatArray()
    field.SetName("pressure")
    for idx in range(64):
        field.InsertNextValue(float(idx) + offset)
    mesh.GetPointData().AddArray(field)
    writer = vtk.vtkXMLImageDataWriter()
    writer.SetInputData(mesh)
    writer.SetFileName(str(path))
    writer.Write()
    return path


def _auth_headers(user: str) -> dict[str, str]:
    return {
        "cookie": f"login={user}; foundry_control_csrf_token=csrf-tok",
        "x-csrf-token": "csrf-tok",
        "origin": "https://studio.example",
    }


def _grant(client: TestClient, user: str, project_id: str, task_id: str) -> str:
    resp = client.post(
        "/api/access-contexts",
        json={"project_id": project_id, "task_id": task_id},
        headers=_auth_headers(user),
    )
    assert resp.status_code == 201, resp.text
    return resp.json()["context_id"]


def test_studio_and_standalone_shared_lock_423_takeover_and_cross_user_restore(tmp_path, monkeypatch):
    """端到端验证：OSS 持久化、跨协作者恢复（含脱离 SQLite 的上传文件）、单人锁 423、接管前强刷、WS 广播与只读权限边界。"""
    users = {
        "alice": {"writable": True, "tasks": {("p-collab", "t-collab")}},
        "bob": {"writable": True, "tasks": {("p-collab", "t-collab")}},
        "viewer": {"writable": False, "tasks": {("p-collab", "t-collab")}},
        "charlie": {"writable": True, "tasks": {("p-other", "t-other")}},
    }

    async def fake_verify(headers, project_id, task_id):
        cookie = headers.get("cookie", "")
        user = ""
        for part in cookie.split(";"):
            part = part.strip()
            if part.startswith("login="):
                user = part.split("=", 1)[1]
        info = users.get(user)
        if not info:
            raise data_access.AccessDenied(401, "vis_login_required")
        if (project_id, task_id) not in info["tasks"]:
            raise data_access.AccessDenied(403, "vis_project_forbidden")
        return {"user_id": user, "writable": bool(info["writable"])}

    monkeypatch.setattr(data_access, "verify_control", fake_verify)

    work_root = tmp_path / "work"
    task_dir = work_root / "runs" / "id" / "p-collab" / "t-collab"
    job_dir = task_dir / "v1" / "job1"
    _write_vti(job_dir / "outputs" / "solver" / "attempts" / "1" / "flow.vti")
    (job_dir / "run_report.json").write_text('{"ok": true}')
    (work_root / "runs" / "id" / "p-other" / "t-other").mkdir(parents=True, exist_ok=True)
    # 准备一份小图片与小视频与 STEP 供上传测试
    png_bytes = (CASE_DIR / "image" / "thermal_contour.png").read_bytes()
    mp4_bytes = (CASE_DIR / "video" / "wave_field.mp4").read_bytes()
    step_bytes = (CASE_DIR / "model3d" / "cad_frustum.step").read_bytes()

    monkeypatch.setenv("AI4E_VIS_CONTROL_URL", "https://control.example/api/v1")
    monkeypatch.setenv("AI4E_VIS_PUBLIC_ORIGIN", "https://studio.example")
    monkeypatch.delenv("AI4E_VIS_RUNS_ROOT", raising=False)
    monkeypatch.setenv("AI4E_VIS_WORK_ROOT", str(work_root))
    monkeypatch.setenv("AI4E_VIS_ACCESS_ROOT", str(tmp_path / "access"))
    monkeypatch.setenv("AI4E_VIS_RUNTIME_DIR", str(tmp_path / "runtime"))
    monkeypatch.setenv("AI4E_VIS_WORKSPACE_ROOT", str(tmp_path / "oss" / "workspaces"))
    monkeypatch.setenv("AI4E_VIS_UPLOAD_ROOT", str(tmp_path / "oss" / "uploads"))
    monkeypatch.setenv("AI4E_VIS_LOCK_TTL_SECONDS", "30")
    monkeypatch.setenv("AI4E_VIS_LOCK_IDLE_SECONDS", "30")
    monkeypatch.delenv("OSS_ACCESS_KEY_ID", raising=False)
    db_file = tmp_path / "runtime" / "vis_test.sqlite3"
    monkeypatch.setenv("QODER_ASSET_DB", str(db_file))
    monkeypatch.setenv("QODER_SPEC_DB", str(db_file))

    old_runtime = app.state.runtime
    app.state.runtime = Runtime()
    try:
        with TestClient(app, base_url="https://studio.example") as client:
            cid_alice = _grant(client, "alice", "p-collab", "t-collab")
            cid_bob = _grant(client, "bob", "p-collab", "t-collab")
            cid_viewer = _grant(client, "viewer", "p-collab", "t-collab")
            cid_charlie = _grant(client, "charlie", "p-other", "t-other")

            # 1. 初始任务工作区为空
            info0 = client.get("/api/task-workspace", params={"context_id": cid_alice}, headers=_auth_headers("alice"))
            assert info0.status_code == 200, info0.text
            assert info0.json()["exists"] is False
            assert info0.json()["writable"] is True

            # 2. Alice（Studio 会话）打开工作区并导入：作业 VTU/VTI + 上传 STEP + 小案例点云 LAS + 切片 + 探针 + 图片/视频分屏
            s_alice = client.post(
                "/api/phys/sessions",
                json={"context_id": cid_alice, "restore_task_workspace": True, "client_source": "studio"},
                headers=_auth_headers("alice"),
            )
            assert s_alice.status_code == 200, s_alice.text
            sid_alice = s_alice.json()["session_id"]

            # 导入作业文件
            jobs = client.get("/api/job-results", params={"context_id": cid_alice}, headers=_auth_headers("alice")).json()["items"]
            flow_art = next(j["artifact_id"] for j in jobs if j["name"] == "flow.vti")
            imp = client.post(
                f"/api/phys/sessions/{sid_alice}/job-imports",
                json={"context_id": cid_alice, "request_id": "imp-1", "artifact_ids": [flow_art]},
                headers=_auth_headers("alice"),
            )
            assert imp.status_code == 200, imp.text
            flow_source_id = imp.json()["source_ids"][0]

            # 上传 STEP、PNG、MP4 到当前任务 OSS 目录
            up_step = client.post(
                "/api/artifacts",
                params={"context_id": cid_alice},
                files={"files": ("part.step", step_bytes, "application/octet-stream")},
                headers=_auth_headers("alice"),
            )
            assert up_step.status_code == 201, up_step.text
            step_art_id = up_step.json()["items"][0]["artifact"]["artifact_id"]

            up_png = client.post(
                "/api/artifacts",
                params={"context_id": cid_alice},
                files={"files": ("snap.png", png_bytes, "image/png")},
                headers=_auth_headers("alice"),
            )
            assert up_png.status_code == 201, up_png.text
            png_art_id = up_png.json()["items"][0]["artifact"]["artifact_id"]

            up_mp4 = client.post(
                "/api/artifacts",
                params={"context_id": cid_alice},
                files={"files": ("clip.mp4", mp4_bytes, "video/mp4")},
                headers=_auth_headers("alice"),
            )
            assert up_mp4.status_code == 201, up_mp4.text
            mp4_art_id = up_mp4.json()["items"][0]["artifact"]["artifact_id"]

            # 追加上传的 STEP 三维模型
            add_step = client.post(
                f"/api/phys/sessions/{sid_alice}/sources",
                json={"context_id": cid_alice, "asset_id": step_art_id},
                headers=_auth_headers("alice"),
            )
            assert add_step.status_code == 200, add_step.text

            # 在 flow.vti 上创建切片节点（建立继承树）
            add_slice = client.post(
                f"/api/phys/sessions/{sid_alice}/commands",
                json={
                    "context_id": cid_alice,
                    "protocol_version": 2,
                    "request_id": "alice-slice-1",
                    "command": {
                        "operation": "object_create",
                        "type": "slice",
                        "input": f"base-{flow_source_id}",
                        "name": "轴向切面",
                        "parameters": {"origin": [1.5, 1.5, 1.5], "normal": [1.0, 0.0, 0.0]},
                    },
                },
                headers=_auth_headers("alice"),
            )
            assert add_slice.status_code == 200, add_slice.text
            assert add_slice.json()["workspace_revision"] >= 3
            alice_token = add_slice.json()["fencing_token"]

            # 登记图片与视频分屏窗口（milestone -> 0 秒落盘 OSS）
            ui_resp = client.put(
                f"/api/phys/sessions/{sid_alice}/workspace-ui",
                json={
                    "context_id": cid_alice,
                    "fencing_token": alice_token,
                    "workspace_ui": {
                        "layout": "columns",
                        "active_target": "data:win-img",
                        "data_assets": [
                            {"key": f"_uploads:{png_art_id}", "name": "snap.png", "file_name": "snap.png", "root_id": "_uploads", "path": png_art_id},
                            {"key": f"_uploads:{mp4_art_id}", "name": "clip.mp4", "file_name": "clip.mp4", "root_id": "_uploads", "path": mp4_art_id},
                        ],
                        "data_windows": [
                            {"key": "win-img", "mode": "image", "assets": [f"_uploads:{png_art_id}"]},
                            {"key": "win-vid", "mode": "video", "assets": [f"_uploads:{mp4_art_id}"]},
                        ],
                    },
                },
                headers=_auth_headers("alice"),
            )
            assert ui_resp.status_code == 200, ui_resp.text

            # 校验 OSS 目录只有不可变修订 JSON，绝无锁文件、SQLite 与绝对路径
            oss_task_dir = tmp_path / "oss" / "workspaces" / "p-collab" / "t-collab"
            rev_files = sorted((oss_task_dir / "revisions").glob("*.json"))
            assert len(rev_files) >= 4
            assert not list(oss_task_dir.rglob("*.lock"))
            assert not list(oss_task_dir.rglob("*.sqlite*"))
            latest_raw = rev_files[-1].read_text()
            assert str(tmp_path) not in latest_raw

            # 3. 校验默认 POST /api/phys/sessions（未传 restore_task_workspace）仍返回空场景以保持向后兼容
            blank = client.post(
                "/api/phys/sessions",
                json={"context_id": cid_charlie},
                headers=_auth_headers("charlie"),
            )
            assert blank.status_code == 200 and blank.json()["snapshot"]["spec"]["sources"] == []
            client.delete(f"/api/phys/sessions/{blank.json()['session_id']}", params={"context_id": cid_charlie}, headers=_auth_headers("charlie"))

            # 4. 模拟另一实例或重建后清空本地 SQLite 上传索引，验证 Bob（独立页）仍能跨用户完整恢复任务工作区！
            with sqlite3.connect(configured_database_path("QODER_ASSET_DB")) as conn:
                conn.execute("DELETE FROM artifacts")
                conn.commit()

            # Charlie 跨任务无法看到该任务的工作区
            charlie_info = client.get("/api/task-workspace", params={"context_id": cid_charlie}, headers=_auth_headers("charlie")).json()
            assert charlie_info["exists"] is False

            # Bob 打开同一任务（client_source='standalone', restore_task_workspace=True）
            s_bob = client.post(
                "/api/phys/sessions",
                json={"context_id": cid_bob, "restore_task_workspace": True, "client_source": "standalone"},
                headers=_auth_headers("bob"),
            )
            assert s_bob.status_code == 200, s_bob.text
            bob_body = s_bob.json()
            sid_bob = bob_body["session_id"]
            assert bob_body["restore_warnings"] == []
            assert len(bob_body["snapshot"]["spec"]["sources"]) == 2
            assert any(n.get("name") == "轴向切面" for n in bob_body["snapshot"]["spec"]["pipeline"])
            assert bob_body["lock"]["locked"] is True and bob_body["lock"]["holder_username"] == "alice"

            bob_state = client.get(f"/api/phys/sessions/{sid_bob}", params={"context_id": cid_bob}, headers=_auth_headers("bob")).json()
            assert len(bob_state["workspace_ui"]["data_assets"]) == 2
            assert bob_state["workspace_ui"]["layout"] == "columns"

            # 5. Alice 持锁期间，Bob 旋转相机、切换聚焦窗口免锁通过；修改结构或批处理被 423 拦截
            cam_bob = client.post(
                f"/api/phys/sessions/{sid_bob}/commands",
                json={"context_id": cid_bob, "command": {"operation": "camera", "view": 0, "direction": "+x"}},
                headers=_auth_headers("bob"),
            )
            assert cam_bob.status_code == 200, cam_bob.text

            focus_bob = client.put(
                f"/api/phys/sessions/{sid_bob}/workspace-ui",
                json={
                    "context_id": cid_bob,
                    "workspace_ui": {**bob_state["workspace_ui"], "active_target": "view:0"},
                },
                headers=_auth_headers("bob"),
            )
            assert focus_bob.status_code == 200, focus_bob.text

            blocked_v2 = client.post(
                f"/api/phys/sessions/{sid_bob}/commands",
                json={
                    "context_id": cid_bob,
                    "protocol_version": 2,
                    "request_id": "bob-blocked-1",
                    "command": {"operation": "view_create", "view_type": "render"},
                },
                headers=_auth_headers("bob"),
            )
            assert blocked_v2.status_code == 423, blocked_v2.text
            assert blocked_v2.json()["code"] == "workspace_locked"
            assert blocked_v2.json()["lock"]["holder_username"] == "alice"

            blocked_batch = client.post(
                f"/api/phys/sessions/{sid_bob}/commands/batch",
                json={
                    "context_id": cid_bob,
                    "request_id": "bob-batch-blocked",
                    "commands": [{"operation": "view_create", "view_type": "render"}],
                },
                headers=_auth_headers("bob"),
            )
            assert blocked_batch.status_code == 423, blocked_batch.text

            # 6. Alice 连续微调（debounced -> dirty 未落盘），随后 Bob 点击「接管编辑」
            disp_alice = client.post(
                f"/api/phys/sessions/{sid_alice}/commands",
                json={
                    "context_id": cid_alice,
                    "fencing_token": alice_token,
                    "command": {"operation": "display", "id": f"base-{flow_source_id}", "view": 0, "style": {"opacity": 0.55}},
                },
                headers=_auth_headers("alice"),
            )
            assert disp_alice.status_code == 200, disp_alice.text

            # 连接 Alice 的事件 WS 以确认接管通知送达
            with client.websocket_connect(
                f"/api/phys/sessions/{sid_alice}/events?context_id={cid_alice}",
                headers={"cookie": _auth_headers("alice")["cookie"], "origin": "https://studio.example"},
            ) as ws_alice:
                first_msg = ws_alice.receive_json()
                assert first_msg["type"] == "state_changed"

                takeover = client.post(
                    f"/api/phys/sessions/{sid_bob}/workspace/lock",
                    json={"context_id": cid_bob, "action": "takeover"},
                    headers=_auth_headers("bob"),
                )
                assert takeover.status_code == 200, takeover.text
                t_data = takeover.json()
                assert t_data["acquired"] is True
                assert t_data["fencing_token"] > alice_token
                bob_token = t_data["fencing_token"]
                # Bob 自动同步到 Alice 强刷出的 opacity=0.55
                assert any(
                    abs(float((layer.get("style") or {}).get("opacity", 1.0)) - 0.55) < 1e-6
                    for layer in t_data["state"]["snapshot"]["spec"]["layers"]
                )
                # WS 收到 workspace_saved / lock_taken_over 事件
                received_types = set()
                for _ in range(2):
                    ev = ws_alice.receive_json()
                    received_types.add(ev["type"])
                    if "lock_taken_over" in received_types:
                        break
                assert "lock_taken_over" in received_types

            # Alice 迟到携旧 token 写操作被 423 拦截
            stale_alice = client.post(
                f"/api/phys/sessions/{sid_alice}/workspace/save",
                json={"context_id": cid_alice, "fencing_token": alice_token, "reason": "stale"},
                headers=_auth_headers("alice"),
            )
            assert stale_alice.status_code == 423, stale_alice.text

            # Bob 显式保存并点击「完成编辑」释放锁
            save_bob = client.post(
                f"/api/phys/sessions/{sid_bob}/workspace/save",
                json={"context_id": cid_bob, "fencing_token": bob_token, "reason": "debounce"},
                headers=_auth_headers("bob"),
            )
            assert save_bob.status_code == 200, save_bob.text
            rel_bob = client.post(
                f"/api/phys/sessions/{sid_bob}/workspace/release",
                json={"context_id": cid_bob, "fencing_token": bob_token},
                headers=_auth_headers("bob"),
            )
            assert rel_bob.status_code == 200 and rel_bob.json()["released"] is True
            assert rel_bob.json()["lock"]["locked"] is False

            # 7. 只读用户（writable=False）可恢复浏览与旋转，但调用锁/保存/释放接口被 AccessMiddleware 403 拒绝
            s_viewer = client.post(
                "/api/phys/sessions",
                json={"context_id": cid_viewer, "restore_task_workspace": True, "client_source": "studio"},
                headers=_auth_headers("viewer"),
            )
            assert s_viewer.status_code == 200, s_viewer.text
            sid_viewer = s_viewer.json()["session_id"]
            assert len(s_viewer.json()["snapshot"]["spec"]["sources"]) == 2
            for ep, payload in (
                (f"/api/phys/sessions/{sid_viewer}/workspace/lock", {"context_id": cid_viewer, "action": "acquire"}),
                (f"/api/phys/sessions/{sid_viewer}/workspace/save", {"context_id": cid_viewer, "reason": "manual"}),
                (f"/api/phys/sessions/{sid_viewer}/workspace/release", {"context_id": cid_viewer}),
            ):
                denied = client.post(ep, json=payload, headers=_auth_headers("viewer"))
                assert denied.status_code == 403, (ep, denied.text)

            for sid, cid, user in (
                (sid_alice, cid_alice, "alice"),
                (sid_bob, cid_bob, "bob"),
                (sid_viewer, cid_viewer, "viewer"),
            ):
                client.delete(f"/api/phys/sessions/{sid}", params={"context_id": cid}, headers=_auth_headers(user))
    finally:
        app.state.runtime = old_runtime


def test_graceful_degradation_when_source_deleted_on_restore(tmp_path, monkeypatch):
    """原文件部分被删除时，恢复任务工作区应优雅跳过失效来源及其下游管线并输出中文告警，其余有效资产照常恢复。"""
    monkeypatch.setenv("AI4E_VIS_WORKSPACE_ROOT", str(tmp_path / "oss" / "workspaces"))
    monkeypatch.setenv("AI4E_VIS_RUNTIME_DIR", str(tmp_path / "runtime"))
    monkeypatch.delenv("AI4E_VIS_CONTROL_URL", raising=False)
    monkeypatch.delenv("OSS_ACCESS_KEY_ID", raising=False)

    jobs_dir = tmp_path / "jobs"
    file_a = _write_vti(jobs_dir / "gone_mesh.vti", offset=1.0)
    file_b = _write_vti(jobs_dir / "keep_mesh.vti", offset=10.0)
    img_ok = jobs_dir / "keep_chart.png"
    img_ok.write_bytes((CASE_DIR / "image" / "thermal_contour.png").read_bytes())

    app.state.runtime = Runtime()
    ctx = app.state.runtime.register({
        "username": "alice",
        "scope": {"scope_id": "p-deg:t-deg", "project_id": "p-deg", "task_id": "t-deg", "root": str(tmp_path / "vis"), "writable": True},
        "file_roots": {"runs": {"name": "作业结果", "path": str(jobs_dir)}},
        "sources": [],
        "bindings": [],
    })
    cid = ctx["context_id"]

    with TestClient(app) as client:
        s1 = client.post("/api/phys/sessions", json={"context_id": cid, "restore_task_workspace": True}).json()
        sid1 = s1["session_id"]
        open_a = client.post(f"/api/phys/sessions/{sid1}/files", json={"context_id": cid, "root_id": "runs", "path": "gone_mesh.vti"})
        assert open_a.status_code == 200, open_a.text
        src_a_id = open_a.json()["spec"]["sources"][0]["id"]
        open_b = client.post(f"/api/phys/sessions/{sid1}/files", json={"context_id": cid, "root_id": "runs", "path": "keep_mesh.vti"})
        assert open_b.status_code == 200, open_b.text
        # 在即将被删的文件上创建切片子节点
        sl = client.post(
            f"/api/phys/sessions/{sid1}/commands",
            json={
                "context_id": cid,
                "command": {
                    "operation": "object_create",
                    "type": "slice",
                    "input": f"base-{src_a_id}",
                    "name": "失效切片",
                    "parameters": {"origin": [1.5, 1.5, 1.5], "normal": [1.0, 0.0, 0.0]},
                },
            },
        )
        assert sl.status_code == 200, sl.text
        # 登记一张有效图片与一张随后会被删除的图片
        img_gone = jobs_dir / "gone.png"
        img_gone.write_bytes(img_ok.read_bytes())
        ui_res = client.put(
            f"/api/phys/sessions/{sid1}/workspace-ui",
            json={
                "context_id": cid,
                "workspace_ui": {
                    "layout": "columns",
                    "data_assets": [
                        {"key": "runs:keep_chart.png", "name": "keep_chart.png", "root_id": "runs", "path": "keep_chart.png"},
                        {"key": "runs:gone.png", "name": "gone.png", "root_id": "runs", "path": "gone.png"},
                    ],
                    "data_windows": [
                        {"key": "w-keep", "mode": "image", "assets": ["runs:keep_chart.png"]},
                        {"key": "w-gone", "mode": "image", "assets": ["runs:gone.png"]},
                    ],
                },
            },
        )
        assert ui_res.status_code == 200, ui_res.text
        client.delete(f"/api/phys/sessions/{sid1}", params={"context_id": cid})

        # 删除其中一个三维文件与一张图片
        file_a.unlink()
        img_gone.unlink()

        # 重新打开会话恢复：不崩溃，自动裁剪失效文件与下游切片，保留有效文件与图片
        s2 = client.post("/api/phys/sessions", json={"context_id": cid, "restore_task_workspace": True})
        assert s2.status_code == 200, s2.text
        body2 = s2.json()
        sid2 = body2["session_id"]
        try:
            assert len(body2["restore_warnings"]) == 2
            assert any("gone_mesh.vti" in w for w in body2["restore_warnings"])
            assert any("gone.png" in w for w in body2["restore_warnings"])
            assert [s["name"] for s in body2["snapshot"]["spec"]["sources"]] == ["keep_mesh.vti"]
            assert not any(n.get("name") == "失效切片" for n in body2["snapshot"]["spec"]["pipeline"])
            st2 = client.get(f"/api/phys/sessions/{sid2}", params={"context_id": cid}).json()
            assert [a["name"] for a in st2["workspace_ui"]["data_assets"]] == ["keep_chart.png"]
            assert [w["key"] for w in st2["workspace_ui"]["data_windows"]] == ["w-keep"]
        finally:
            client.delete(f"/api/phys/sessions/{sid2}", params={"context_id": cid})
