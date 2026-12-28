"""任务管理、Studio 对接与 OSS 任务工作区存储门面。"""

from .fileSpecRepository import read_revision as read_file_spec, validate_spec as validate_file_spec, write_revision as write_file_spec
from .physicalSpec import balanced_layout, layout_rectangles, normalize_physical_spec, probe_pick_enabled, view_overlay_frames
from .taskScope import extract_task_identity, task_scope_id, task_scope_segments
from .workspaceStore import (
    DEFAULT_WORKSPACE_OSS_PREFIX,
    WORKSPACE_SCHEMA_VERSION,
    list_workspace_revisions,
    read_latest_workspace,
    read_workspace_revision,
    resolved_workspace_root,
    save_task_workspace,
    workspace_content_hash,
    workspace_prefix,
)

from .operationReceipt import batch_receipt, operation_status

__all__ = [
    "batch_receipt",
    "operation_status",
    "DEFAULT_WORKSPACE_OSS_PREFIX",
    "WORKSPACE_SCHEMA_VERSION",
    "balanced_layout",
    "extract_task_identity",
    "layout_rectangles",
    "list_workspace_revisions",
    "normalize_physical_spec",
    "probe_pick_enabled",
    "read_file_spec",
    "read_latest_workspace",
    "read_workspace_revision",
    "resolved_workspace_root",
    "save_task_workspace",
    "task_scope_id",
    "task_scope_segments",
    "validate_file_spec",
    "view_overlay_frames",
    "workspace_content_hash",
    "workspace_prefix",
    "write_file_spec",
]
