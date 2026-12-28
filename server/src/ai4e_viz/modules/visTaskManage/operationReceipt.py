"""单写入节点的委托回执。内容变化时不可变修订同时携带回执，可重建丢失的索引。"""

from contextlib import contextmanager
from hashlib import sha256
import json

from ai4e_viz.infrastructure.storage.atomic import canonical, file_lock
from .workspaceStore import (
    _list_revision_entries,
    _local_lock_root,
    _revisions_rel_dir,
    _workspace_cache_or_mount_root,
    _read_and_verify_revision,
    list_object_names,
    read_object_bytes,
    write_immutable_json,
)


def _request_key(grant, request_id):
    """相同任务内不同用户和工作区的请求编号互不可见。"""
    return sha256(canonical([*grant.subject, "request", request_id])).hexdigest()


def intent(grant, body):
    """绑定原委托及业务载荷，允许重建上下文、会话和编辑锁。"""
    if (
        body.expected_workspace_revision is None
        or body.expected_scene_revision is None
        or body.atomicity != "rollback"
        or not body.fencing_token
    ):
        raise ValueError("delegated_batch_requires_rollback_lock_and_revisions")
    # 查询以单个 URL 路径段承载请求编号，不能接受无法原样回查的标识。
    if body.request_id in (".", "..") or "/" in body.request_id or not body.request_id.strip():
        raise ValueError("invalid_request_id")
    key = sha256(canonical([*grant.subject, grant.operation_id])).hexdigest()
    digest = sha256(
        canonical(
            body.model_dump(exclude={"context_id", "fencing_token", "request_id"})
        )
    ).hexdigest()
    return dict(key=key, digest=digest, base=body.expected_workspace_revision,
                request_key=_request_key(grant, body.request_id))


def lookup(project, task, request, hint):
    """优先读取成功索引，缺失时用已提交修订恢复，兼容旧版无请求摘要的回执。"""
    root, cfg, folder, entries = _list_revision_entries(
        project, task, scope_root_hint=hint
    )
    path = folder.rsplit("/", 1)[0] + "/operations/" + request["key"][:2]
    name = request["key"] + ".json"
    if name in list_object_names(root, path, suffix=".json", http_cfg=cfg):
        saved = json.loads(read_object_bytes(root, path + "/" + name, http_cfg=cfg))
    else:
        # 修订写入与索引写入之间崩溃时，不能重复修改场景。
        for revision, prefix, entry in entries:
            doc = _read_and_verify_revision(root, folder, entry, revision, prefix, cfg)
            if doc is None:
                raise ValueError("workspace_recovery_conflict")
            saved = doc.get("operation_receipt") or {}
            if saved.get("key") == request["key"]:
                break
        else:
            return None
    if saved.get("key") != request["key"] or saved.get("digest") != request["digest"]:
        raise ValueError("operation_id_conflict")
    if saved.get("request_key", request.get("request_key")) != request.get("request_key"):
        raise ValueError("request_id_conflict")
    return saved["result"]


def record(root, cfg, folder, receipt):
    """保存与不可变工作区修订一致的操作结果。"""
    key = receipt["key"]
    path = folder.rsplit("/", 1)[0] + "/operations/" + key[:2] + "/" + key + ".json"
    write_immutable_json(root, path, receipt, http_cfg=cfg)


def _binding(grant, key, hint, create=None):
    """先登记不可变请求索引，成功与否只以工作区回执为准。"""
    root, cfg = _workspace_cache_or_mount_root(scope_root_hint=hint)
    folder = _revisions_rel_dir(*grant.subject[2:]).rsplit("/", 1)[0]
    path = f"{folder}/requests/{key[:2]}"
    name = key + ".json"
    if name in list_object_names(root, path, suffix=".json", http_cfg=cfg):
        saved = json.loads(read_object_bytes(root, path + "/" + name, http_cfg=cfg))
        if saved.get("request_key") != key or (create is not None and saved != create):
            raise ValueError("request_id_conflict")
        return saved
    if create is not None:
        write_immutable_json(root, path + "/" + name, create, http_cfg=cfg)
    return create


@contextmanager
def batch_receipt(grant, body, hint):
    """单写入节点跨进程串行化同一批，直到回滚或持久保存完成。"""
    request = intent(grant, body)
    key = request["request_key"]
    root = _local_lock_root(scope_root_hint=hint)
    with file_lock(root, "batch-" + key), file_lock(root, "operation-" + request["key"]):
        previous = lookup(*grant.subject[2:], request, hint)
        _binding(grant, key, hint, request)
        yield request, previous


def operation_status(grant, request_id, hint):
    """仅查询本人的持久请求。执行进程退出时文件锁自动释放，避免永久在途。"""
    key = _request_key(grant, request_id)
    root = _local_lock_root(scope_root_hint=hint)
    with file_lock(root, "batch-" + key, blocking=False, shared=True) as acquired:
        if not acquired:
            return {"status": "running"}
        request = _binding(grant, key, hint)
        if request is None:
            return {"status": "none"}
        result = lookup(*grant.subject[2:], request, hint)
        if result is None:
            return {"status": "failed"}
        return {**result, "status": "completed"}
