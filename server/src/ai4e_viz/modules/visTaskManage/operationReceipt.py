"""单写入节点的委托回执。内容变化时不可变修订同时携带回执，可重建丢失的索引。"""

from hashlib import sha256
import json

from ai4e_viz.infrastructure.storage.atomic import canonical
from .workspaceStore import (
    _list_revision_entries,
    _read_and_verify_revision,
    list_object_names,
    read_object_bytes,
    write_immutable_json,
)


def intent(grant, body):
    if (
        body.expected_workspace_revision is None
        or body.expected_scene_revision is None
        or body.atomicity != "rollback"
        or not body.fencing_token
    ):
        raise ValueError("delegated_batch_requires_rollback_lock_and_revisions")
    key = sha256(canonical([*grant.subject, grant.operation_id])).hexdigest()
    digest = sha256(
        canonical(
            body.model_dump(exclude={"context_id", "fencing_token", "request_id"})
        )
    ).hexdigest()
    return dict(key=key, digest=digest, base=body.expected_workspace_revision)


def lookup(project, task, request, hint):
    root, cfg, folder, entries = _list_revision_entries(
        project, task, scope_root_hint=hint
    )
    path = folder.rsplit("/", 1)[0] + "/operations/" + request["key"][:2]
    name = request["key"] + ".json"
    if name in list_object_names(root, path, suffix=".json", http_cfg=cfg):
        saved = json.loads(read_object_bytes(root, path + "/" + name, http_cfg=cfg))
    else:
        # A crash between the immutable revision and the index must not repeat a mutation.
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
    return saved["result"]


def record(root, cfg, folder, receipt):
    key = receipt["key"]
    path = folder.rsplit("/", 1)[0] + "/operations/" + key[:2] + "/" + key + ".json"
    write_immutable_json(root, path, receipt, http_cfg=cfg)
