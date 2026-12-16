"""公共会话底座 visSession 单人租约锁、操作三分类与混合自动保存测试。"""

from __future__ import annotations

from pathlib import Path
import pytest
import vtk

from ai4e_viz.modules.dataAssets import source_binding, source_fingerprint
from ai4e_viz.modules.visPhysField import default_spec
from ai4e_viz.modules.visSession import (
    SessionRegistry,
    WorkspaceLockManager,
    WorkspaceLockedError,
    build_source_origin,
    classify_batch_steps,
    classify_command_operation,
    classify_workspace_ui_change,
)
from ai4e_viz.modules.visTaskManage import list_workspace_revisions, read_latest_workspace
from ai4e_viz.service.session_worker import run as run_session_worker


def _write_test_vti(path: Path) -> Path:
    mesh = vtk.vtkImageData()
    mesh.SetDimensions(4, 4, 4)
    field = vtk.vtkFloatArray()
    field.SetName("pressure")
    for idx in range(64):
        field.InsertNextValue(float(idx))
    mesh.GetPointData().AddArray(field)
    writer = vtk.vtkXMLImageDataWriter()
    writer.SetInputData(mesh)
    writer.SetFileName(str(path))
    writer.Write()
    return path


def test_lock_manager_ttl_idle_takeover_and_fencing_token(tmp_path):
    """验证 30s 租约、30s 无编辑空闲刷盘释锁、接管前强刷与单调 fencing_token。"""
    now = [1000.0]
    alive = {"s1", "s2"}
    flushes: list[tuple[str, int, str]] = []

    def on_flush(session_id: str, token: int, reason: str) -> int:
        flushes.append((session_id, token, reason))
        return len(flushes)

    mgr = WorkspaceLockManager(
        db_path=tmp_path / "locks.sqlite3",
        lease_ttl_seconds=30.0,
        idle_release_seconds=30.0,
        clock=lambda: now[0],
        is_session_alive=lambda sid: sid in alive,
    )

    # 1. s1 获取锁
    snap1, taken = mgr.acquire(
        "proj-a",
        "task-1",
        session_id="s1",
        user_id="alice",
        username="Alice",
        source="studio",
    )
    assert taken is None
    assert snap1["locked"] is True and snap1["is_owner"] is True
    assert snap1["fencing_token"] == 1
    assert snap1["holder_source"] == "studio"

    # 2. s2 不强抢时被 423 拦截
    with pytest.raises(WorkspaceLockedError) as exc_info:
        mgr.acquire(
            "proj-a",
            "task-1",
            session_id="s2",
            user_id="bob",
            username="Bob",
            source="standalone",
            takeover=False,
        )
    assert exc_info.value.status == 423
    assert exc_info.value.code == "workspace_locked"
    assert exc_info.value.lock["holder_session_id"] == "s1"

    # 3. 每 10 秒心跳续租但 30 秒无新资产变更 -> 空闲自动先刷盘再释锁
    now[0] += 10.0
    renew1, idle1 = mgr.renew("proj-a", "task-1", session_id="s1", fencing_token=1, on_before_release=on_flush)
    assert idle1 is False and renew1["is_owner"] is True
    now[0] += 10.0
    renew2, idle2 = mgr.renew("proj-a", "task-1", session_id="s1", fencing_token=1, on_before_release=on_flush)
    assert idle2 is False and renew2["is_owner"] is True
    now[0] += 11.0  # 累计 31 秒无新资产变更（虽持续心跳，但仍应自动释放）
    renew3, idle3 = mgr.renew("proj-a", "task-1", session_id="s1", fencing_token=1, on_before_release=on_flush)
    assert idle3 is True
    assert renew3["locked"] is False
    assert renew3["fencing_token"] == 2
    assert flushes == [("s1", 1, "idle_timeout")]

    # 旧令牌失效
    with pytest.raises(WorkspaceLockedError) as stale_exc:
        mgr.verify_holder("proj-a", "task-1", session_id="s1", fencing_token=1)
    assert stale_exc.value.code == "workspace_lock_expired"

    # 4. s1 重新拿锁并标记脏数据，s2 发起接管 -> 必须先回调刷盘 s1 再转给 s2 并递增 token
    snap_re, _ = mgr.acquire("proj-a", "task-1", session_id="s1", user_id="alice", username="Alice", source="studio")
    assert snap_re["fencing_token"] == 3
    mgr.mark_dirty("proj-a", "task-1", session_id="s1", fencing_token=3)

    snap_take, prev_holder = mgr.acquire(
        "proj-a",
        "task-1",
        session_id="s2",
        user_id="bob",
        username="Bob",
        source="standalone",
        takeover=True,
        on_before_release=on_flush,
    )
    assert prev_holder == "s1"
    assert snap_take["holder_session_id"] == "s2"
    assert snap_take["fencing_token"] == 4
    assert snap_take["saved_revision"] >= 2
    assert flushes[-1] == ("s1", 3, "takeover")

    # 过期令牌校验拒绝
    with pytest.raises(WorkspaceLockedError) as stale_token_exc:
        mgr.verify_holder("proj-a", "task-1", session_id="s2", fencing_token=3)
    assert stale_token_exc.value.code == "workspace_fencing_token_stale"

    # 5. 模拟 s2 崩溃断连（进程消失） -> 下次查询立即回收孤儿锁
    alive.remove("s2")
    after_crash = mgr.status("proj-a", "task-1", on_before_release=on_flush)
    assert after_crash["locked"] is False
    assert after_crash["fencing_token"] == 5

    # 6. 模拟无心跳超过 30 秒租约 TTL 自动释放
    alive.add("s2")
    mgr.acquire("proj-a", "task-1", session_id="s2", user_id="bob", username="Bob")
    now[0] += 31.0
    after_ttl = mgr.status("proj-a", "task-1", on_before_release=on_flush)
    assert after_ttl["locked"] is False
    assert flushes[-1][2] == "lease_expired"


def test_autosave_operation_three_way_classification():
    """验证免锁探索（readonly）、关键节点 0s 落盘（milestone）与连续微调（debounced）三分类。"""
    for op in (
        "camera",
        "live_camera",
        "presentation_update",
        "visibility",
        "playback",
        "preview_update",
        "preview_clear",
        "plane_drag",
        "snapshot",
        "probe",
        "field_info",
        "scene_pick",
        "plot_over_line",
    ):
        assert classify_command_operation({"operation": op}) == "readonly", op
        assert classify_command_operation({"operation": "session_command", "command": {"operation": op}}) == "readonly"

    for op in (
        "object_create",
        "object_update",
        "object_delete",
        "object_rename",
        "object_copy",
        "probe_create",
        "probe_update",
        "source_remove",
        "view_create",
        "view_close",
        "apply",
    ):
        assert classify_command_operation({"operation": op}) == "milestone", op
        assert classify_command_operation({"operation": "session_command", "command": {"operation": op}}) == "milestone"

    for op in ("display", "probe_visibility", "chart_update", "view_update", "view_layout", "link_views", "time"):
        assert classify_command_operation({"operation": op}) == "debounced", op

    assert classify_batch_steps([{"operation": "camera"}, {"operation": "render_image"}]) == "readonly"
    assert classify_batch_steps([{"operation": "camera"}, {"operation": "display"}]) == "debounced"
    assert classify_batch_steps([{"operation": "open_example"}, {"operation": "display"}]) == "milestone"

    base_ui = {"active_target": "view:0", "data_assets": [{"key": "a"}], "data_windows": [], "layout": {"kind": "single"}}
    assert classify_workspace_ui_change(base_ui, {**base_ui, "active_target": "data:w1"}) == "readonly"
    assert classify_workspace_ui_change(base_ui, {**base_ui, "layout": {"kind": "split"}}) == "debounced"
    assert classify_workspace_ui_change(base_ui, {**base_ui, "data_assets": [{"key": "a"}, {"key": "b"}]}) == "milestone"
    assert classify_workspace_ui_change(base_ui, {**base_ui, "data_windows": [{"key": "w1"}]}) == "milestone"


def test_session_registry_studio_and_standalone_shared_lock_and_autosave(tmp_path, monkeypatch):
    """Studio 与独立页双会话接入同一任务：免锁旋转、里程碑 0s 落盘、423 拦截、接管前强刷与重开自动恢复。"""
    monkeypatch.setenv("AI4E_VIS_WORKSPACE_ROOT", str(tmp_path / "oss-workspaces"))
    monkeypatch.setenv("AI4E_VIS_RUNTIME_DIR", str(tmp_path / "runtime"))
    monkeypatch.delenv("OSS_ACCESS_KEY_ID", raising=False)

    jobs_dir = tmp_path / "jobs"
    jobs_dir.mkdir(parents=True)
    vti_path = _write_test_vti(jobs_dir / "field.vti")
    bundle = source_binding(vti_path, "field.vti")
    source_id = bundle["sources"][0]["id"]
    initial_spec = default_spec(bundle["sources"])

    def make_context(ctx_id: str, username: str) -> dict:
        return {
            "context_id": ctx_id,
            "username": username,
            "user_id": username,
            "scope": {
                "project_id": "proj-shared",
                "task_id": "task-shared",
                "root": str(tmp_path / f"vis-{username}"),
                "writable": True,
            },
            "file_roots": {"runs": {"name": "作业结果", "path": str(jobs_dir)}},
            "job_root": "runs",
            "sources": list(bundle["sources"]),
            "bindings": list(bundle["bindings"]),
            "source_origins": {
                source_id: build_source_origin("server_file", root_id="runs", relative_path="field.vti", name="field.vti"),
            },
        }

    ctx_alice = make_context("ctx-alice", "alice")
    ctx_bob = make_context("ctx-bob", "bob")
    now = [2000.0]
    registry = SessionRegistry(
        maximum=4,
        worker=run_session_worker,
        lock_manager=WorkspaceLockManager(
            db_path=tmp_path / "runtime" / "vis_locks.sqlite3",
            lease_ttl_seconds=30.0,
            idle_release_seconds=30.0,
            clock=lambda: now[0],
        ),
    )

    s1 = registry.create(ctx_alice, initial_spec, restore_task_workspace=True, client_source="studio")
    s2 = registry.create(ctx_bob, default_spec([]), restore_task_workspace=True, client_source="standalone")
    sid1, sid2 = s1["session_id"], s2["session_id"]

    try:
        # 1. 双人自由旋转相机：免锁、不产生任何 OSS 修订
        registry.command(sid1, "ctx-alice", {"operation": "camera", "view": 0, "direction": "+x"})
        registry.command(sid2, "ctx-bob", {"operation": "camera", "view": 0, "direction": "+y"})
        assert read_latest_workspace("proj-shared", "task-shared") is None
        assert registry.lock_manager.status("proj-shared", "task-shared")["locked"] is False

        # 2. Alice 创建切片（关键结构节点 milestone） -> 自动持锁 + 0 秒立即落盘 OSS r1
        created_slice = registry.command(
            sid1,
            "ctx-alice",
            {
                "operation": "object_create",
                "type": "slice",
                "input": f"base-{source_id}",
                "name": "中截面切片",
                "parameters": {"origin": [1.5, 1.5, 1.5], "normal": [1.0, 0.0, 0.0]},
            },
        )
        assert created_slice["workspace_revision"] == 1
        assert created_slice["fencing_token"] == 1
        latest_r1 = read_latest_workspace("proj-shared", "task-shared")
        assert latest_r1 is not None and latest_r1["workspace_revision"] == 1
        assert any(n.get("name") == "中截面切片" for n in latest_r1["spec"]["pipeline"])
        # Bob 收到锁变更与新版本保存广播
        bob_events = registry.drain_task_events(sid2)
        assert {e["type"] for e in bob_events} >= {"lock_changed", "workspace_saved"}

        # 3. Alice 持锁期间，Bob 依然可以自由旋转相机，但写操作被 423 拦截
        registry.command(sid2, "ctx-bob", {"operation": "camera", "view": 0, "direction": "-z"})
        with pytest.raises(WorkspaceLockedError) as lock_exc:
            registry.command(sid2, "ctx-bob", {"operation": "view_create", "view_type": "render"})
        assert lock_exc.value.status == 423
        assert lock_exc.value.lock["holder_username"] == "alice"

        # 4. Alice 做高频显示微调（debounced）-> 仅标 dirty，不立刻落盘 r2
        registry.command(
            sid1,
            "ctx-alice",
            {
                "operation": "display",
                "view": 0,
                "id": f"base-{source_id}",
                "style": {"opacity": 0.45},
            },
            fencing_token=1,
        )
        assert read_latest_workspace("proj-shared", "task-shared")["workspace_revision"] == 1
        assert registry.lock_manager.status("proj-shared", "task-shared")["dirty"] is True

        # 5. Bob 主动点击「接管编辑」-> 后端先强制把 Alice 未落盘的 opacity=0.45 刷盘 OSS r2，
        #    再将锁转交 Bob (token=2)，并自动同步 Bob 的 live worker 至 r2！
        takeover = registry.acquire_lock(sid2, "ctx-bob", takeover=True)
        assert takeover["acquired"] is True
        assert takeover["fencing_token"] == 2
        assert takeover["synced_revision"] == 2
        bob_spec = takeover["state"]["snapshot"]["spec"]
        assert any(n.get("name") == "中截面切片" for n in bob_spec["pipeline"])
        assert any(abs(float((layer.get("style") or {}).get("opacity", 1.0)) - 0.45) < 1e-6 for layer in bob_spec["layers"])
        # Alice 收到被接管广播
        alice_events = registry.drain_task_events(sid1)
        assert any(e["type"] == "lock_taken_over" for e in alice_events)

        # 6. Alice 迟到携旧 token=1 的写请求被 fencing_token 严格拒绝
        with pytest.raises(WorkspaceLockedError) as stale_write:
            registry.command(
                sid1,
                "ctx-alice",
                {"operation": "display", "view": 0, "id": f"base-{source_id}", "style": {"opacity": 0.9}},
                fencing_token=1,
            )
        assert stale_write.value.code == "workspace_fencing_token_stale"

        # 7. Bob 做一处连续微调后直接关闭会话 -> close() 自动刷盘 OSS r3 并释放锁
        registry.command(
            sid2,
            "ctx-bob",
            {"operation": "display", "view": 0, "id": f"base-{source_id}", "style": {"opacity": 0.72}},
            fencing_token=2,
        )
        registry.close(sid2, "ctx-bob")
        assert registry.lock_manager.status("proj-shared", "task-shared")["locked"] is False
        revs = list_workspace_revisions("proj-shared", "task-shared")
        assert [r["workspace_revision"] for r in revs] == [3, 2, 1]

        # 8. 刷新/新用户进入同一任务 -> 自动恢复 r3 的完整 3D 继承树与 opacity=0.72
        ctx_charlie = {
            "context_id": "ctx-charlie",
            "username": "charlie",
            "user_id": "charlie",
            "scope": {
                "project_id": "proj-shared",
                "task_id": "task-shared",
                "root": str(tmp_path / "vis-charlie"),
                "writable": True,
            },
            "file_roots": {"runs": {"name": "作业结果", "path": str(jobs_dir)}},
            "job_root": "runs",
            "sources": [],
            "bindings": [],
        }
        s3 = registry.create(ctx_charlie, default_spec([]), restore_task_workspace=True, client_source="studio")
        try:
            assert s3["workspace_revision"] == 3
            restored_spec = s3["snapshot"]["spec"]
            assert len(restored_spec["sources"]) == 1
            assert any(n.get("name") == "中截面切片" for n in restored_spec["pipeline"])
            assert any(abs(float((layer.get("style") or {}).get("opacity", 1.0)) - 0.72) < 1e-6 for layer in restored_spec["layers"])
        finally:
            registry.close(s3["session_id"], "ctx-charlie")
    finally:
        if sid1 in registry.items:
            registry.close(sid1, "ctx-alice")
        if sid2 in registry.items:
            registry.close(sid2, "ctx-bob")


def test_warmup_yields_to_real_sessions_until_first_show(tmp_path, monkeypatch):
    """预热不夺锁，不抢前台名额，首次展示后与普通会话相同。"""
    monkeypatch.setenv("AI4E_VIS_WORKSPACE_ROOT", str(tmp_path / "oss"))
    monkeypatch.setenv("AI4E_VIS_RUNTIME_DIR", str(tmp_path))
    monkeypatch.delenv("OSS_ACCESS_KEY_ID", raising=False)
    registry = SessionRegistry(maximum=2, worker=run_session_worker,
                               lock_manager=WorkspaceLockManager(db_path=tmp_path / "locks.sqlite3"))
    ctx = {"context_id": "c", "username": "a", "user_id": "a", "bindings": [],
           "scope": {"project_id": "p", "task_id": "t", "writable": True, "root": str(tmp_path)}}

    def create(warmup=False):
        return registry.create(ctx, default_spec([]), client_source="studio", warmup=warmup)["session_id"]

    try:
        unused = create(True)
        with pytest.raises(ValueError, match="capacity"):
            create(True)
        with pytest.raises(PermissionError):
            registry.acquire_lock(unused, "c")
        a, b = create(), create()
        assert set(registry.items) == {a, b}
        registry.close(a, "c")
        with pytest.raises(ValueError, match="capacity"):
            create(True)
        registry.close(b, "c")
        shown = create(True)
        with pytest.raises(ValueError, match="context_mismatch"):
            registry.command(shown, "foreign", {"operation": "visibility", "visible": True})
        assert registry.items[shown]["warmup"]
        registry.command(shown, "c", {"operation": "session_command", "request_id": "show",
                                      "command": {"operation": "visibility", "visible": True}})
        registry.command(shown, "c", {"operation": "visibility", "visible": False})
        assert not registry.items[shown]["warmup"]
        other = create()
        with pytest.raises(ValueError, match="capacity"):
            create()
        assert set(registry.items) == {shown, other}
        assert read_latest_workspace("p", "t") is None
    finally:
        registry.shutdown()
