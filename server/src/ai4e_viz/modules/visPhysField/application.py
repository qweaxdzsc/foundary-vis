"""三维物理场一级应用门面。

本层负责把请求编排到二级业务、统一Trame会话、事务和错误边界；二级模块不重复建立
Application门面。
"""

import json
from typing import Any

from .domain import FieldCommand


def build_field_command(action: str, payload: dict[str, Any] | None = None) -> FieldCommand:
    """构造经过一级模块校验的物理场命令。"""

    normalized_action = action.strip()
    if not normalized_action:
        raise ValueError("物理场操作名称不能为空")
    return FieldCommand(action=normalized_action, payload=dict(payload or {}))


def _logical_source_keys(sources: list[dict] | None) -> set[tuple]:
    """按底层文件引用去重统计逻辑资产数，同一 .vtm 展开的多个子块合并计 1 个会话配额。"""
    keys = set()
    for source in sources or []:
        ref = source.get("ref") if isinstance(source, dict) else None
        if isinstance(ref, dict) and ref.get("asset_id"):
            keys.add((ref.get("asset_id"), ref.get("revision"), ref.get("member", "")))
        else:
            keys.add(("id", source.get("id")))
    return keys


__all__ = ["build_field_command"]


def append_file_source(runtime, session_id, context_id, *, root_id=None, path=None, example_id=None, block=None):
    """经来源模块授权创建原路径绑定，加载失败不修改现有工作区。"""
    from ai4e_viz.modules.dataAssets import server_file_binding, example_binding

    context = runtime.context(context_id)
    runtime.sessions.get(session_id, context_id)
    if context.get('host') == 'dojo':
        raise ValueError('host_source_authorization_required')
    binding = example_binding(example_id) if example_id is not None else server_file_binding(context, root_id, path, block)
    import xml.etree.ElementTree as ET

    try:
        value = runtime.register(binding)
    except ET.ParseError as exc:
        raise ValueError('复合VTK文件格式无效') from exc
    try:
        return append_sources(runtime, session_id, context_id, runtime.context(value['context_id']))
    finally:
        runtime.contexts.pop(value['context_id'], None)


def append_sources(runtime, session_id, context_id, binding_context):
    """受控来源先加载成功，再扩展会话与保存上下文；失败不发布来源。"""
    from ai4e_viz.modules.dataAssets import session_limits
    context = runtime.context(context_id)
    sources, bindings = binding_context["sources"], binding_context["bindings"]
    session = runtime.sessions.get(session_id, context_id)
    max_assets = session_limits()["max_session_assets"]
    # 锁住单会话通道和上下文发布，避免并发追加覆盖彼此。
    with runtime.sessions.lock:
        existing_keys = _logical_source_keys(context.get("sources"))
        added_keys = _logical_source_keys(sources) - existing_keys
        if len(existing_keys) + len(added_keys) > max_assets:
            raise ValueError(f"单个会话最多只能加载 {max_assets} 个可视化资产（当前已有 {len(existing_keys)} 个）")
        snapshot = session["channel"].call(
            {"operation": "append_sources", "sources": sources, "bindings": bindings}
        )
        context["sources"] = snapshot["spec"]["sources"]
        context["bindings"] = context["bindings"] + bindings
        from ai4e_viz.modules.dataAssets import remember_context_sources
        remember_context_sources(context)
    return snapshot


def append_registered_source(runtime, session_id, context_id, asset_id, member=""):
    """独立 Vis 只接受本模块资产身份，不接受用户提交的文件路径；支持复合 VTM 自动展开。"""
    from pathlib import Path
    import xml.etree.ElementTree as ET

    from ai4e_viz.modules.dataAssets import get_artifact, resolve_data_asset_file, source_binding

    context = runtime.context(context_id)
    if context.get("host") == "dojo":
        raise ValueError("host_source_authorization_required")
    _, file_path = resolve_data_asset_file(asset_id, owner=context.get('user_id'))
    asset = get_artifact(asset_id)
    path = Path(file_path)
    if member:
        from ai4e_viz.infrastructure.storage.atomic import contained

        if not path.is_dir():
            raise ValueError("source_member_requires_directory")
        path = contained(path, member)
    binding = source_binding(path, asset.get("name", asset_id), asset_id=asset_id, member=member)
    for source in binding["sources"]:
        origin = dict(source.get("origin") or {})
        origin.setdefault("kind", "upload")
        origin.setdefault("file_name", source.get("name") or asset.get("name", asset_id))
        profile = asset.get("profile") or {}
        if profile.get("oss_key"):
            origin["relative_path"] = profile["oss_key"]
        source["origin"] = origin
    try:
        value = runtime.register(binding)
    except ET.ParseError as exc:
        raise ValueError("复合VTK文件格式无效") from exc
    try:
        return append_sources(runtime, session_id, context_id, runtime.context(value["context_id"]))
    finally:
        runtime.contexts.pop(value["context_id"], None)


def import_job_results(runtime, session_id, context_id, artifact_ids, request_id):
    """同一请求只追加一次；重放回原回执，冲突请求拒绝；超单会话资产上限拒绝；多网格按顺序逐个加载。"""
    from ai4e_viz.modules.dataAssets import job_result_bindings, session_limits
    context = runtime.context(context_id)
    session = runtime.sessions.get(session_id, context_id)
    selection = tuple(sorted(artifact_ids))
    max_assets = session_limits()['max_session_assets']
    with runtime.sessions.lock:
        receipts = session.setdefault('job_import_receipts', {})
        if request_id in receipts:
            previous = receipts[request_id]
            if previous['selection'] != selection:
                raise ValueError('job_import_request_conflict')
            return previous['receipt']
        existing_sources = len(_logical_source_keys(context.get('sources')))
        if existing_sources + len(artifact_ids) > max_assets:
            raise ValueError(f'单个会话最多只能加载 {max_assets} 个可视化资产（当前已有 {existing_sources} 个三维来源，本次请求 {len(artifact_ids)} 个）')
        binding = job_result_bindings(context, artifact_ids)
        data_files = binding.pop('data_files')
        snapshot = None
        if binding['sources']:
            # 同一逻辑来源（同一 ref，如一个 .vtm 的多个子块）共享一次绑定注册，避免重复计算依赖快照；不同资产按顺序逐个追加。
            ref_bindings = {json.dumps(item['ref'], sort_keys=True): item for item in binding['bindings']}
            grouped: list[tuple[str, list[dict]]] = []
            group_index: dict[str, int] = {}
            for source in binding['sources']:
                key = json.dumps(source['ref'], sort_keys=True)
                if key not in group_index:
                    group_index[key] = len(grouped)
                    grouped.append((key, []))
                grouped[group_index[key]][1].append(source)
            for key, group_sources in grouped:
                batch = {
                    'sources': group_sources,
                    'bindings': [ref_bindings[key]] if key in ref_bindings else binding['bindings'],
                }
                registered = runtime.register(batch)
                try:
                    snapshot = append_sources(runtime, session_id, context_id, runtime.context(registered['context_id']))
                finally:
                    runtime.contexts.pop(registered['context_id'], None)
        receipt = {'request_id': request_id, 'status': 'succeeded', 'artifact_ids': artifact_ids,
                   'source_ids': [row['id'] for row in binding['sources']], 'data_files': data_files, 'snapshot': snapshot}
        receipts[request_id] = {'selection': selection, 'receipt': receipt}
        return receipt
