"""公共会话底座公开门面：统一会话监督、任务级单人租约锁、四重自动保存与快照编排。"""

from .autoSave import (
    DEBOUNCED_OPERATIONS,
    MILESTONE_OPERATIONS,
    OperationCategory,
    READONLY_OPERATIONS,
    classify_batch_steps,
    classify_command_operation,
    classify_workspace_ui_change,
    extract_inner_operation,
)
from .lock import (
    DEFAULT_IDLE_RELEASE_SECONDS,
    DEFAULT_LEASE_TTL_SECONDS,
    WorkspaceLockManager,
    WorkspaceLockedError,
)
from .persistence import (
    WorkspaceRestoreIncomplete,
    build_source_origin,
    extract_workspace_payload,
    prepare_restore_plan,
)
from .registry import SessionRegistry

__all__ = [
    "DEBOUNCED_OPERATIONS",
    "DEFAULT_IDLE_RELEASE_SECONDS",
    "DEFAULT_LEASE_TTL_SECONDS",
    "MILESTONE_OPERATIONS",
    "OperationCategory",
    "READONLY_OPERATIONS",
    "SessionRegistry",
    "WorkspaceLockManager",
    "WorkspaceLockedError",
    "WorkspaceRestoreIncomplete",
    "build_source_origin",
    "classify_batch_steps",
    "classify_command_operation",
    "classify_workspace_ui_change",
    "extract_inner_operation",
    "extract_workspace_payload",
    "prepare_restore_plan",
]
