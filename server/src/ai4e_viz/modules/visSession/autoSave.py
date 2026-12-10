"""公共会话底座——四重混合自动保存策略与操作三分类。

分类原则（严格遵循「视口探索免锁，资产变更持锁」）：
1. readonly（免锁浏览/查询）：相机旋转平移缩放、交互手势切换、时间轴播放预览、草稿临时预览、
   全部只读查询与探针读数、图片/视频本地交互、仅切换聚焦窗口——不占锁、不标 dirty、不落盘；
2. milestone（关键结构节点）：来源导入/删除、管线节点与探针的新建/应用/删除/重命名/复制、
   视图增删、增删数据/图片/视频资产与数据窗口、批处理变更——提交成功后 0 秒立即落盘 OSS；
3. debounced（连续高频微调）：显示样式/物理量/透明度/点大小/色标、图窗坐标轴、视图设置、
   分屏比例、时间步切换——标记 dirty，交由前端 2s 防抖 + 15s maxWait + 30s 周期巡检合并落盘。
"""

from __future__ import annotations

from typing import Literal

OperationCategory = Literal["readonly", "milestone", "debounced"]

# 免锁只读与视口探索操作：永远不抢单人编辑锁，也不触发自动保存。
READONLY_OPERATIONS = frozenset({
    # 内部查询与状态读取
    "event_state",
    "session_state",
    "session_summary",
    "render_image",
    "request_status",
    "batch_preflight",
    "render_connection",
    # 业务只读查询
    "snapshot",
    "object_defaults",
    "field_info",
    "scene_pick",
    "chart_data",
    "probe",
    "temporal",
    "entity",
    "pick",
    "delete_preview",
    "plot_over_line",
    # 视口探索、旋转、播放与草稿期临时预览
    "camera",
    "live_camera",
    "presentation_update",
    "visibility",
    "playback",
    "preview_update",
    "preview_clear",
    "plane_drag",
})

# 关键结构变更操作：执行成功后 0 秒立即触发 OSS 保存落盘。
MILESTONE_OPERATIONS = frozenset({
    "object_create",
    "object_update",
    "object_delete",
    "object_rename",
    "object_copy",
    "probe_create",
    "probe_update",
    "source_remove",
    "append_sources",
    "view_create",
    "view_close",
    "apply",
})

# 连续高频微调操作：需要持锁并标 dirty，走防抖 + maxWait + 30s 周期兜底保存。
DEBOUNCED_OPERATIONS = frozenset({
    "display",
    "probe_visibility",
    "chart_update",
    "view_update",
    "view_layout",
    "link_views",
    "time",
})


def extract_inner_operation(body: dict | None) -> str:
    """提取标准命令或 v2 session_command 包装内的实际业务操作名。"""
    if not isinstance(body, dict):
        return ""
    op = str(body.get("operation") or "")
    if op == "session_command" and isinstance(body.get("command"), dict):
        return str(body["command"].get("operation") or "")
    return op


def classify_command_operation(body: dict | None) -> OperationCategory:
    """判定单条会话命令属于免锁探索、关键节点立即保存还是连续微调防抖保存。"""
    op = extract_inner_operation(body)
    if not op or op in READONLY_OPERATIONS:
        return "readonly"
    if op in MILESTONE_OPERATIONS:
        return "milestone"
    if op in DEBOUNCED_OPERATIONS:
        return "debounced"
    # 批处理命令按内部子步骤最高级别分类（默认含变更则作为关键节点立即落盘）
    if op == "session_batch":
        return "milestone"
    # 未知写命令保守归类为连续微调（要求持锁并标 dirty）
    return "debounced"


def classify_batch_steps(steps: list[dict] | None) -> OperationCategory:
    """判定批处理命令列表的最高变更级别：全为只读探索则免锁，有结构变更则 milestone，否则 debounced。"""
    highest: OperationCategory = "readonly"
    for step in steps or []:
        if not isinstance(step, dict):
            continue
        op = str(step.get("operation") or "")
        if op in {"open_file", "open_example", "open_asset", "job_import", "append_sources"}:
            return "milestone"
        if op == "workspace_ui_update":
            return "milestone"
        cat = classify_command_operation(step)
        if cat == "milestone":
            return "milestone"
        if cat == "debounced":
            highest = "debounced"
    return highest


def classify_workspace_ui_change(before_ui: dict | None, after_ui: dict | None) -> OperationCategory:
    """区分工作台界面状态更新：仅切换聚焦窗口免锁；增删数据/图片/视频资产或窗口属关键点；仅换布局属微调。"""
    prev = before_ui if isinstance(before_ui, dict) else {}
    curr = after_ui if isinstance(after_ui, dict) else {}
    if (prev.get("data_assets") or []) != (curr.get("data_assets") or []):
        return "milestone"
    if (prev.get("data_windows") or []) != (curr.get("data_windows") or []):
        return "milestone"
    prev_layout = prev.get("layout") or "columns"
    curr_layout = curr.get("layout") or "columns"
    if prev_layout != curr_layout:
        return "debounced"
    # 仅 active_target（点击切换关注窗口）或默认初始布局对齐：视为纯视口浏览，免锁不保存
    return "readonly"


__all__ = [
    "DEBOUNCED_OPERATIONS",
    "MILESTONE_OPERATIONS",
    "OperationCategory",
    "READONLY_OPERATIONS",
    "classify_batch_steps",
    "classify_command_operation",
    "classify_workspace_ui_change",
    "extract_inner_operation",
]
