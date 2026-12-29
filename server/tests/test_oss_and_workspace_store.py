"""公共 OSS 存储原语、upload_storage 复用与任务工作区 OSS 不可变修订存储测试。"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from ai4e_viz.infrastructure.storage import oss as common_oss
from ai4e_viz.modules.dataAssets import upload_storage
from ai4e_viz.modules.visTaskManage import (
    list_workspace_revisions,
    read_latest_workspace,
    read_workspace_revision,
    resolved_workspace_root,
    save_task_workspace,
    task_scope_id,
)


def test_oss_prefix_resolution_and_upload_reuse(monkeypatch, tmp_path):
    """公共 OSS 底座按统一优先级解析挂载根，upload_storage 与 workspaceStore 各自使用独立前缀。"""
    oss_mount = tmp_path / "oss-mount"
    oss_mount.mkdir()
    monkeypatch.delenv("AI4E_VIS_UPLOAD_ROOT", raising=False)
    monkeypatch.delenv("AI4E_VIS_WORKSPACE_ROOT", raising=False)
    monkeypatch.setenv("OSS_MOUNT_PATH", str(oss_mount))
    monkeypatch.setenv("AI4E_VIS_RUNTIME_DIR", str(tmp_path / "runtime"))

    assert upload_storage.resolved_upload_root() == (oss_mount / "ai4e/vis/uploads").resolve()
    assert resolved_workspace_root() == (oss_mount / "ai4e/vis/workspaces").resolve()

    uid, batch_dir, prefix = upload_storage.create_upload_batch_dir(project_id="proj-a", task_id="task-1", owner="alice")
    stored = upload_storage.write_bytes_to_upload_dir(b"hello-oss", batch_dir, prefix, "sub/demo.txt")
    assert stored.local_path.is_file()
    assert stored.oss_key.startswith(f"ai4e/vis/uploads/proj-a/task-1/alice/{uid}/")
    # 同任务可按 oss_key 解析，跨任务被拒绝
    found = upload_storage.resolve_task_upload_path(stored.oss_key, project_id="proj-a", task_id="task-1")
    assert found == stored.local_path.resolve()
    assert upload_storage.resolve_task_upload_path(stored.oss_key, project_id="proj-a", task_id="task-2") is None


def test_workspace_store_append_only_no_replace_or_oss_lock(monkeypatch, tmp_path):
    """OSSFS2 约束验证：保存修订只顺序直写全新文件，不在 OSS 目录执行 os.replace 或建立锁文件。"""
    oss_ws = tmp_path / "oss-workspaces"
    runtime_dir = tmp_path / "local-runtime"
    monkeypatch.setenv("AI4E_VIS_WORKSPACE_ROOT", str(oss_ws))
    monkeypatch.setenv("AI4E_VIS_RUNTIME_DIR", str(runtime_dir))

    real_replace = os.replace
    replaced_targets: list[Path] = []

    def spy_replace(src, dst):
        replaced_targets.append(Path(dst).resolve())
        return real_replace(src, dst)

    monkeypatch.setattr(os, "replace", spy_replace)

    spec1 = {"schema_version": 2, "kind": "phys_field", "sources": [], "pipeline": [], "views": []}
    ui1 = {"layout": "columns", "data_assets": [], "data_windows": []}

    r1 = save_task_workspace(
        "proj-1",
        "task-1",
        spec=spec1,
        source_origins={},
        workspace_ui=ui1,
        updated_by="alice",
        fencing_token=1,
        save_reason="milestone:source_import",
    )
    assert r1["workspace_revision"] == 1
    assert r1["deduplicated"] is False

    # 相同内容幂等去重，不新增修订
    r1_dup = save_task_workspace(
        "proj-1",
        "task-1",
        spec=spec1,
        source_origins={},
        workspace_ui=ui1,
        updated_by="alice",
        fencing_token=1,
        save_reason="periodic",
    )
    assert r1_dup["workspace_revision"] == 1
    assert r1_dup["deduplicated"] is True

    # 内容变更后顺序追加修订 2
    ui2 = {"layout": "focus", "data_assets": [{"key": "a"}], "data_windows": []}
    r2 = save_task_workspace(
        "proj-1",
        "task-1",
        spec=spec1,
        source_origins={},
        workspace_ui=ui2,
        updated_by="bob",
        fencing_token=2,
        save_reason="autosave",
    )
    assert r2["workspace_revision"] == 2
    assert r2["deduplicated"] is False

    # 校验 OSS 目录上零 os.replace、零 .lock 文件，锁文件严格落在本地 POSIX runtime
    oss_resolved = oss_ws.resolve()
    assert not any(t.is_relative_to(oss_resolved) for t in replaced_targets)
    assert not list(oss_resolved.rglob("*.lock"))
    assert list((runtime_dir / ".runtime" / "locks").glob("workspace-*.lock"))

    # 模拟第 3 个文件被半写损坏：读取最新修订必须自动跳过损坏文件返回有效 r2
    rev_dir = oss_ws / "proj-1" / "task-1" / "revisions"
    (rev_dir / "000003-deadbeef1234.json").write_text("{corrupt-json", encoding="utf-8")

    latest = read_latest_workspace("proj-1", "task-1")
    assert latest is not None and latest["workspace_revision"] == 2
    assert latest["workspace_ui"]["layout"] == "focus"

    exact1 = read_workspace_revision("proj-1", "task-1", 1)
    assert exact1["workspace_revision"] == 1
    assert exact1["workspace_ui"]["layout"] == "columns"

    revs = list_workspace_revisions("proj-1", "task-1")
    assert [item["workspace_revision"] for item in revs] == [2, 1]

    # 再次保存跳过已被占用的损坏修订号 3，安全落盘修订 4
    ui4 = {"layout": "rows", "data_assets": [{"key": "a"}], "data_windows": []}
    r4 = save_task_workspace(
        "proj-1",
        "task-1",
        spec=spec1,
        source_origins={},
        workspace_ui=ui4,
        updated_by="bob",
        fencing_token=2,
        save_reason="milestone:view_layout",
    )
    assert r4["workspace_revision"] == 4
    assert read_latest_workspace("proj-1", "task-1")["workspace_revision"] == 4


def test_task_scope_id_shared_across_users_and_safe_paths():
    """任务级作用域只由项目与任务决定，不按用户隔离；OSS 公共路径拒绝越界。"""
    assert task_scope_id("proj/1", "task 2") == task_scope_id("proj/1", "task 2")
    with pytest.raises(ValueError):
        common_oss.sanitize_relative_path("../escape.json")


def test_delegated_receipts_after_index_loss_and_noop(monkeypatch,tmp_path):
    from ai4e_viz.modules.visTaskManage.operationReceipt import lookup
    root = tmp_path/'workspace'
    monkeypatch.setenv('AI4E_VIS_WORKSPACE_ROOT',str(root))
    monkeypatch.setenv('AI4E_VIS_RUNTIME_DIR',str(tmp_path/'runtime'))
    monkeypatch.delenv('OSS_ACCESS_KEY_ID',raising=False)
    first = dict(key='a'*64,base=0,digest='v1',result=dict(aliases={'cut':{'id':'n1'}}))
    held = []
    def save(receipt):
        return save_task_workspace('p','t',spec={'sources':[]},source_origins={},workspace_ui={},
            updated_by='user',receipt=receipt,verify_holder=lambda:held.append(True))
    assert save(first)['workspace_revision']==1
    next(root.rglob(first['key']+'.json')).unlink()
    assert lookup('p','t',first,None)['aliases']['cut']['id']=='n1'
    with pytest.raises(ValueError,match='operation_id_conflict'):
        lookup('p','t',{**first,'digest':'edit'},None)
    with pytest.raises(ValueError,match='workspace_revision_conflict'):
        save({**first,'key':'b'*64})
    noop=dict(key='c'*64,base=1,digest='v2',result={})
    assert save(noop)['deduplicated']
    assert lookup('p','t',noop,None)['workspace_revision']==1
    assert len(held)==2


def test_request_status_recovery_and_scope(monkeypatch, tmp_path):
    """新进程可读不可变回执，成功索引丢失时按修订恢复，控制身份冲突时拒写。"""
    from types import SimpleNamespace
    from ai4e_viz.modules.visTaskManage import batch_receipt, operation_status
    from ai4e_viz.modules.visPhysField.contracts import BatchCommandRequest

    monkeypatch.setenv("AI4E_VIS_WORKSPACE_ROOT", str(tmp_path / "workspaces"))
    monkeypatch.setenv("AI4E_VIS_RUNTIME_DIR", str(tmp_path / "runtime"))
    monkeypatch.delenv("OSS_ACCESS_KEY_ID", raising=False)
    grant = SimpleNamespace(subject=('alice', 'space', 'p', 't'), operation_id='op-one')
    body = BatchCommandRequest(context_id='ctx', expected_workspace_revision=0, expected_scene_revision=0,
                               request_id='one', fencing_token=10, commands=[{'operation': 'camera', 'direction': 'iso'}])
    with batch_receipt(grant, body, None) as (receipt, previous):
        assert previous is None
        receipt['result'] = {'aliases': {}, 'objects': []}
        save_task_workspace('p', 't', spec={}, source_origins={}, workspace_ui={}, updated_by='alice',
                            receipt=receipt, verify_holder=lambda: None)
    next((tmp_path / 'workspaces').rglob(receipt['key'] + '.json')).unlink()
    monkeypatch.setenv("AI4E_VIS_RUNTIME_DIR", str(tmp_path / "fresh-runtime"))
    reader = SimpleNamespace(subject=grant.subject, operation_id='new-read')
    result = operation_status(reader, 'one', None)
    assert result['status'] == 'completed' and result['workspace_revision'] == 1
    for subject in [('bob', 'space', 'p', 't'), ('alice', 'other', 'p', 't'), ('alice', 'space', 'p', 'other')]:
        assert operation_status(SimpleNamespace(subject=subject), 'one', None) == {'status': 'none'}
    with pytest.raises(ValueError, match='request_id_conflict'):
        with batch_receipt(grant, body.model_copy(update={'request_id': 'two'}), None):
            pytest.fail('不能将一条委托回执关联到另一个请求')
