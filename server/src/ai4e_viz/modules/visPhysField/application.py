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


def _register_source_origins(context: dict, sources: list[dict] | None, origin_meta: dict | None = None) -> None:
    """将新增三维来源的便携逻辑引用登记到 context.source_origins（严禁保存绝对路径）。"""
    from ai4e_viz.modules.visSession import build_source_origin

    origins = context.setdefault("source_origins", {})
    for source in sources or []:
        sid = str(source.get("id") or "")
        if not sid:
            continue
        src_origin = source.get("origin") if isinstance(source.get("origin"), dict) else {}
        ref = source.get("ref") if isinstance(source.get("ref"), dict) else {}
        merged = {**src_origin, **(origin_meta or {})}
        kind = str(merged.get("kind") or "")
        if not kind:
            continue
        if kind == "upload":
            origins[sid] = build_source_origin(
                "upload",
                artifact_id=merged.get("artifact_id") or ref.get("asset_id"),
                oss_key=merged.get("oss_key") or merged.get("relative_path"),
                name=source.get("name") or merged.get("name"),
                file_name=merged.get("file_name") or source.get("name"),
                member=ref.get("member") or merged.get("member") or "",
                block=source.get("block") if source.get("block") is not None else merged.get("block"),
            )
        elif kind == "example":
            origins[sid] = build_source_origin(
                "example",
                example_id=merged.get("example_id"),
                name=source.get("name") or merged.get("name"),
                member=ref.get("member") or merged.get("member") or "",
            )
        elif kind == "job":
            origins[sid] = build_source_origin(
                "job",
                root_id=merged.get("root_id") or context.get("job_root") or "runs",
                relative_path=merged.get("relative_path"),
                version_id=merged.get("version_id"),
                job_id=merged.get("job_id"),
                artifact_id=merged.get("artifact_id") or ref.get("asset_id"),
                name=source.get("name") or merged.get("name"),
                file_name=merged.get("file_name") or source.get("name"),
                member=ref.get("member") or merged.get("member") or "",
                block=source.get("block") if source.get("block") is not None else merged.get("block"),
            )
        elif kind == "server_file":
            origins[sid] = build_source_origin(
                "server_file",
                root_id=merged.get("root_id"),
                relative_path=merged.get("relative_path"),
                name=source.get("name") or merged.get("name"),
                member=ref.get("member") or merged.get("member") or "",
                block=source.get("block") if source.get("block") is not None else merged.get("block"),
            )


def append_file_source(
    runtime,
    session_id,
    context_id,
    *,
    root_id=None,
    path=None,
    example_id=None,
    block=None,
    fencing_token=None,
):
    """经来源模块授权创建原路径绑定，加载失败不修改现有工作区；成功后 0 秒自动落盘 OSS。"""
    from ai4e_viz.modules.dataAssets import server_file_binding, example_binding

    context = runtime.context(context_id)
    runtime.sessions.get(session_id, context_id)
    if context.get('host') == 'dojo':
        raise ValueError('host_source_authorization_required')
    lock_snap = runtime.sessions.ensure_can_mutate(session_id, context_id, fencing_token=fencing_token)
    eff_root_id = root_id or next(iter(context.get('file_roots', {})), '')
    binding = example_binding(example_id) if example_id is not None else server_file_binding(context, eff_root_id, path, block)
    origin_meta = (
        {"kind": "example", "example_id": example_id}
        if example_id is not None
        else {"kind": "server_file", "root_id": eff_root_id, "relative_path": path, "block": block}
    )
    import xml.etree.ElementTree as ET

    try:
        value = runtime.register(binding)
    except ET.ParseError as exc:
        raise ValueError('复合VTK文件格式无效') from exc
    try:
        return append_sources(
            runtime,
            session_id,
            context_id,
            runtime.context(value['context_id']),
            origin_meta=origin_meta,
            lock_snap=lock_snap,
            auto_save_reason="open_example" if example_id is not None else "open_file",
        )
    finally:
        runtime.contexts.pop(value['context_id'], None)


def append_sources(
    runtime,
    session_id,
    context_id,
    binding_context,
    *,
    origin_meta=None,
    lock_snap=None,
    auto_save_reason="append_sources",
    defer_save=False,
):
    """受控来源先加载成功，再扩展会话与保存上下文；失败不发布来源。"""
    from ai4e_viz.modules.dataAssets import session_limits
    context = runtime.context(context_id)
    sources, bindings = binding_context["sources"], binding_context["bindings"]
    session = runtime.sessions.get(session_id, context_id)
    if lock_snap is None and not defer_save:
        lock_snap = runtime.sessions.ensure_can_mutate(session_id, context_id)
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
        _register_source_origins(context, sources, origin_meta=origin_meta)
        from ai4e_viz.modules.dataAssets import remember_context_sources
        remember_context_sources(context)
    runtime.sessions.notify(session_id)
    if not defer_save and lock_snap is not None:
        saved_receipt = runtime.sessions.after_mutation(
            session_id,
            context_id,
            category="milestone",
            reason=auto_save_reason,
            lock_snap=lock_snap,
        )
        if saved_receipt and isinstance(snapshot, dict):
            snapshot["workspace_revision"] = saved_receipt["workspace_revision"]
            snapshot["fencing_token"] = int(lock_snap["fencing_token"])
    return snapshot


def append_registered_source(runtime, session_id, context_id, asset_id, member="", *, fencing_token=None):
    """独立 Vis 只接受本模块资产身份，不接受用户提交的文件路径；支持复合 VTM 自动展开与 0 秒自动落盘。"""
    from pathlib import Path
    import xml.etree.ElementTree as ET

    from ai4e_viz.modules.dataAssets import get_artifact, resolve_data_asset_file, source_binding

    context = runtime.context(context_id)
    if context.get("host") == "dojo":
        raise ValueError("host_source_authorization_required")
    lock_snap = runtime.sessions.ensure_can_mutate(session_id, context_id, fencing_token=fencing_token)
    scope = context.get("scope") if isinstance(context.get("scope"), dict) else {}
    _, file_path = resolve_data_asset_file(
        asset_id,
        owner=context.get('user_id'),
        project_id=scope.get("project_id"),
        task_id=scope.get("task_id"),
    )
    asset = get_artifact(asset_id)
    path = Path(file_path)
    if member:
        from ai4e_viz.infrastructure.storage.atomic import contained

        if not path.is_dir():
            raise ValueError("source_member_requires_directory")
        path = contained(path, member)
    binding = source_binding(path, asset.get("name", asset_id), asset_id=asset_id, member=member)
    profile = asset.get("profile") or {}
    for source in binding["sources"]:
        origin = dict(source.get("origin") or {})
        origin.setdefault("kind", "upload")
        origin.setdefault("file_name", source.get("name") or asset.get("name", asset_id))
        if profile.get("oss_key"):
            origin["relative_path"] = profile["oss_key"]
        source["origin"] = origin
    origin_meta = {
        "kind": "upload",
        "artifact_id": asset_id,
        "oss_key": profile.get("oss_key"),
        "member": member,
        "file_name": asset.get("name", asset_id),
    }
    try:
        value = runtime.register(binding)
    except ET.ParseError as exc:
        raise ValueError("复合VTK文件格式无效") from exc
    try:
        return append_sources(
            runtime,
            session_id,
            context_id,
            runtime.context(value["context_id"]),
            origin_meta=origin_meta,
            lock_snap=lock_snap,
            auto_save_reason="open_source",
        )
    finally:
        runtime.contexts.pop(value["context_id"], None)


def import_job_results(runtime, session_id, context_id, artifact_ids, request_id, *, fencing_token=None):
    """同一请求只追加一次；重放回原回执，冲突请求拒绝；超单会话资产上限拒绝；多网格按顺序逐个加载并合并落盘 OSS。"""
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

    lock_snap = runtime.sessions.ensure_can_mutate(session_id, context_id, fencing_token=fencing_token)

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
                    snapshot = append_sources(
                        runtime,
                        session_id,
                        context_id,
                        runtime.context(registered['context_id']),
                        origin_meta={"kind": "job", "root_id": context.get("job_root") or "runs"},
                        lock_snap=lock_snap,
                        defer_save=True,
                    )
                finally:
                    runtime.contexts.pop(registered['context_id'], None)
        receipt = {'request_id': request_id, 'status': 'succeeded', 'artifact_ids': artifact_ids,
                   'source_ids': [row['id'] for row in binding['sources']], 'data_files': data_files, 'snapshot': snapshot}
        receipts[request_id] = {'selection': selection, 'receipt': receipt}

    if binding['sources'] and lock_snap is not None:
        saved_receipt = runtime.sessions.after_mutation(
            session_id,
            context_id,
            category="milestone",
            reason="import_job_results",
            lock_snap=lock_snap,
        )
        if saved_receipt:
            receipt['workspace_revision'] = saved_receipt['workspace_revision']
            receipt['fencing_token'] = int(lock_snap['fencing_token'])
    return receipt


def _batch_error_status(exc: Exception) -> tuple[str, str, int]:
    """统一映射批处理预解析异常到错误码、可读说明与 HTTP 状态码。"""
    from pydantic import ValidationError
    if isinstance(exc, ValidationError):
        return 'validation_error', str(exc), 422
    code = str(exc).strip("'")
    if isinstance(exc, PermissionError) or code in {
        'phys_session_context_mismatch',
        'host_source_authorization_required',
        'storage_path_escape',
        '未授权的文件目录',
        '路径不在本次授权目录范围内',
    } or '未授权' in code or 'forbidden' in code.lower():
        return code, str(exc), 403
    if isinstance(exc, (KeyError, FileNotFoundError)) or '不存在' in code or 'not_found' in code.lower():
        return code, str(exc), 404
    if 'conflict' in code:
        return code, str(exc), 409
    return code, str(exc), 422


def _register_binding_sources(runtime, binding: dict) -> tuple[list[dict], list[dict]]:
    """通过 runtime.register 校验并生成受控来源与绑定，同时清理临时上下文。"""
    import xml.etree.ElementTree as ET
    try:
        registered = runtime.register(binding)
    except ET.ParseError as exc:
        raise ValueError('复合VTK文件格式无效') from exc
    try:
        reg_ctx = runtime.context(registered['context_id'])
        return list(reg_ctx['sources']), list(reg_ctx['bindings'])
    finally:
        runtime.contexts.pop(registered['context_id'], None)


def _resolve_batch_load_step(runtime, context: dict, op: str, raw_cmd: dict) -> dict:
    """在 HTTP 应用层按既有受控权限逻辑预解析批处理中的文件/资产/案例/作业加载步骤。"""
    from pathlib import Path
    from ai4e_viz.infrastructure.storage.atomic import contained
    from ai4e_viz.modules.dataAssets import (
        UPLOAD_ROOT_ID,
        example_binding,
        get_artifact,
        job_result_bindings,
        resolve_data_asset_file,
        source_binding,
    )
    from ai4e_viz.modules.dataAssets.formats import ALL_MESH_SUFFIXES, DATA_SUFFIXES
    from ai4e_viz.modules.dataAssets.serverFiles import CASES, EXAMPLE_ROOT_ID, EXAMPLES, server_path
    from .contracts import BATCH_EXTRA_MODELS

    validated = BATCH_EXTRA_MODELS[op].model_validate(raw_cmd)

    if op == 'open_file':
        if context.get('host') == 'dojo':
            raise PermissionError('host_source_authorization_required')
        eff_root = validated.root_id or next(iter(context.get('file_roots', {})), '')
        _, resolved = server_path(context, eff_root, validated.path, suffixes=ALL_MESH_SUFFIXES | DATA_SUFFIXES)
        suffix = resolved.suffix.lower()
        if suffix in ALL_MESH_SUFFIXES:
            binding = source_binding(resolved, resolved.name, validated.block)
            for src in binding['sources']:
                src['origin'] = {
                    **(src.get('origin') or {}),
                    'kind': 'server_file',
                    'root_id': eff_root,
                    'relative_path': validated.path,
                    'block': validated.block,
                }
            sources, bindings = _register_binding_sources(runtime, binding)
            return {'sources': sources, 'bindings': bindings, 'data_files': []}
        key = f'{eff_root}:{validated.path}'
        return {
            'sources': [],
            'bindings': [],
            'data_files': [{
                'key': key,
                'name': resolved.name,
                'file_name': resolved.name,
                'root_id': eff_root,
                'path': validated.path,
            }],
        }

    if op == 'open_source':
        if context.get('host') == 'dojo':
            raise PermissionError('host_source_authorization_required')
        scope = context.get('scope') if isinstance(context.get('scope'), dict) else {}
        _, file_path = resolve_data_asset_file(
            validated.asset_id,
            owner=context.get('user_id'),
            project_id=scope.get('project_id'),
            task_id=scope.get('task_id'),
        )
        asset = get_artifact(validated.asset_id)
        path = Path(file_path)
        if validated.member:
            if not path.is_dir():
                raise ValueError('source_member_requires_directory')
            path = contained(path, validated.member)
        suffix = path.suffix.lower()
        profile = asset.get('profile') or {}
        if suffix in ALL_MESH_SUFFIXES:
            binding = source_binding(path, asset.get('name', validated.asset_id), asset_id=validated.asset_id, member=validated.member)
            for source in binding['sources']:
                origin = dict(source.get('origin') or {})
                origin.setdefault('kind', 'upload')
                origin.setdefault('artifact_id', validated.asset_id)
                origin.setdefault('file_name', source.get('name') or asset.get('name', validated.asset_id))
                if profile.get('oss_key'):
                    origin['relative_path'] = profile['oss_key']
                    origin['oss_key'] = profile['oss_key']
                source['origin'] = origin
            sources, bindings = _register_binding_sources(runtime, binding)
            return {'sources': sources, 'bindings': bindings, 'data_files': []}
        if suffix in DATA_SUFFIXES:
            key = f'{UPLOAD_ROOT_ID}:{validated.asset_id}'
            name = asset.get('name', path.name)
            entry = {
                'key': key,
                'name': name,
                'file_name': name,
                'root_id': UPLOAD_ROOT_ID,
                'path': validated.asset_id,
            }
            if profile.get('oss_key'):
                entry['oss_key'] = profile['oss_key']
                entry['artifact_id'] = validated.asset_id
            return {
                'sources': [],
                'bindings': [],
                'data_files': [entry],
            }
        raise ValueError('请选择支持的可视化文件')

    if op == 'open_example':
        if context.get('host') == 'dojo':
            raise PermissionError('host_source_authorization_required')
        example_id = validated.example_id
        if example_id in EXAMPLES or (example_id in CASES and CASES[example_id].get('view') == 'mesh'):
            binding = example_binding(example_id)
            for src in binding['sources']:
                src['origin'] = {**(src.get('origin') or {}), 'kind': 'example', 'example_id': example_id}
            sources, bindings = _register_binding_sources(runtime, binding)
            return {'sources': sources, 'bindings': bindings, 'data_files': []}
        item = CASES.get(example_id)
        if item is not None:
            key = f"{EXAMPLE_ROOT_ID}:{item['path']}"
            return {
                'sources': [],
                'bindings': [],
                'data_files': [{
                    'key': key,
                    'name': item['name'],
                    'file_name': Path(item['path']).name,
                    'root_id': EXAMPLE_ROOT_ID,
                    'path': item['path'],
                }],
            }
        raise ValueError('未知案例')

    # import_job_results
    binding = job_result_bindings(context, validated.artifact_ids)
    raw_data_files = binding.pop('data_files')
    data_files = []
    for df in raw_data_files:
        root_id = df.get('root_id', '')
        rel_path = df.get('path', '')
        data_files.append({
            **df,
            'key': df.get('key') or f'{root_id}:{rel_path}',
            'name': df.get('name') or df.get('file_name') or rel_path,
        })
    all_sources: list[dict] = []
    all_bindings: list[dict] = []
    if binding['sources']:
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
            group_batch = {
                'sources': group_sources,
                'bindings': [ref_bindings[key]] if key in ref_bindings else binding['bindings'],
            }
            sources, bindings = _register_binding_sources(runtime, group_batch)
            all_sources.extend(sources)
            all_bindings.extend(bindings)
    return {'sources': all_sources, 'bindings': all_bindings, 'data_files': data_files}


def execute_batch_commands(runtime, session_id: str, body) -> dict:
    """执行 v2 强类型批处理事务：受控加载经既有权限通道预解析，修订合并与回滚在 worker 内原子完成。"""
    from ai4e_viz.modules.dataAssets import request_grant
    from ai4e_viz.modules.visTaskManage import batch_receipt

    context = runtime.context(body.context_id)
    session = runtime.sessions.get(session_id, body.context_id)
    grant = request_grant.get()
    if not grant:
        return _execute_batch(runtime, session_id, body, context, session, None)
    if grant.action != 'vis.edit' or not context['scope'].get('writable'):
        raise PermissionError('vis_write_forbidden')
    with batch_receipt(grant, body, context['scope'].get('root')) as (receipt, previous):
        if previous is not None:
            return {**previous, 'request_id':body.request_id, 'replayed':True}
        if session['workspace_revision'] != receipt['base']:
            raise ValueError('workspace_revision_conflict')
        return _execute_batch(runtime, session_id, body, context, session, receipt)


def _receipt_result(result):
    """即便步骤没有别名，也按原步骤序号保留新对象编号。排除工作区 UI 和文件详情。"""
    keys = {"source_id", "source_ids", "asset_key", "asset_keys", "id", "view_id"}
    receipt = {k: result[k] for k in ("scene_revision", "applied_count", "atomicity",
                                      "protocol_version", "rolled_back") if k in result}
    receipt["aliases"] = {
        alias: {k: v for k, v in output.items() if k in keys}
        for alias, output in result.get("aliases", {}).items()
    }
    receipt["objects"] = []
    for step in result.get("step_results", []):
        ids = {k: v for k, v in step["outputs"].items() if k in keys}
        if ids:
            receipt["objects"].append({"index": step["index"], "operation": step["operation"], **ids})
    return receipt


def _execute_batch(runtime, session_id, body, context, session, receipt):
    """在已确定的防重范围内执行场景命令，委托批次还需完成持久化。"""
    from ai4e_viz.modules.dataAssets import remember_context_sources, session_limits
    from ai4e_viz.modules.visSession import classify_batch_steps
    from .contracts import BATCH_LOAD_OPERATIONS

    max_assets = session_limits()['max_session_assets']

    with runtime.sessions.lock:
        existing_3d_keys = _logical_source_keys(context.get('sources'))

    try:
        with session['operation_lock']:
            if runtime.sessions.items.get(session_id) is not session:
                raise KeyError(session_id)
            preflight = session['channel'].call({
                'operation': 'batch_preflight',
                'request_id': body.request_id,
                'atomicity': body.atomicity,
                'fingerprint_payload': body.commands,
                'expected_scene_revision': body.expected_scene_revision,
            })
            if preflight.get('cached'):
                if receipt:
                    raise ValueError('operation_result_unknown_conflict')
                return preflight['response']

        # 按批处理子步骤最高变更级别决定是否获取单人编辑锁（纯只读/视角批处理免锁）
        batch_category = classify_batch_steps(body.commands)
        lock_snap = None
        if receipt or batch_category != 'readonly':
            lock_snap = runtime.sessions.ensure_can_mutate(
                session_id,
                body.context_id,
                fencing_token=getattr(body, 'fencing_token', None),
            )

        with session['operation_lock']:
            if runtime.sessions.items.get(session_id) is not session:
                raise KeyError(session_id)
            existing_ui_keys = set(preflight.get('ui_data_asset_keys') or [])
            planned_3d_keys = set(existing_3d_keys)
            planned_ui_keys = set(existing_ui_keys)

            prepared_steps: list[dict] = []
            loaded_sources_all: list[dict] = []
            for idx, step in enumerate(body.commands):
                alias = step.get('as')
                cmd = {k: v for k, v in step.items() if k != 'as'}
                op = cmd.get('operation')
                entry: dict = {'index': idx, 'command': cmd}
                if alias is not None:
                    entry['alias'] = alias
                if op in BATCH_LOAD_OPERATIONS:
                    try:
                        loaded = _resolve_batch_load_step(runtime, context, op, cmd)
                        next_3d = planned_3d_keys | _logical_source_keys(loaded['sources'])
                        next_ui = planned_ui_keys | {item['key'] for item in loaded['data_files'] if item.get('key')}
                        if len(next_3d) + len(next_ui) > max_assets:
                            raise ValueError(
                                f'单个会话最多只能加载 {max_assets} 个可视化资产（当前已有 {len(planned_3d_keys) + len(planned_ui_keys)} 个）'
                            )
                        planned_3d_keys = next_3d
                        planned_ui_keys = next_ui
                        entry['_resolved_load'] = loaded
                        loaded_sources_all.extend(loaded.get('sources') or [])
                    except Exception as exc:
                        code, message, status = _batch_error_status(exc)
                        entry['_resolve_error'] = {'code': code, 'message': message, 'status': status}
                prepared_steps.append(entry)

            result = session['channel'].call({
                'operation': 'session_batch',
                'request_id': body.request_id,
                'atomicity': body.atomicity,
                'expected_scene_revision': body.expected_scene_revision,
                'fingerprint_payload': body.commands,
                'steps': prepared_steps,
            })
    except (TimeoutError, EOFError, BrokenPipeError, OSError, RuntimeError) as exc:
        runtime.sessions.close(session_id, body.context_id)
        raise ValueError('phys_worker_timeout' if isinstance(exc, TimeoutError) else 'phys_session_lost') from exc

    added_bindings = result.pop('_added_bindings', [])
    if not result.get('rolled_back'):
        with runtime.sessions.lock:
            if added_bindings:
                context['bindings'] = context['bindings'] + added_bindings
            if loaded_sources_all:
                _register_source_origins(context, loaded_sources_all)
            snapshot = result.get('snapshot')
            if isinstance(snapshot, dict) and isinstance(snapshot.get('spec'), dict):
                context['sources'] = snapshot['spec']['sources']
                remember_context_sources(context)
        runtime.sessions.notify(session_id)
        if receipt:
            receipt['result'] = _receipt_result(result)
            try:
                runtime.sessions.save_workspace(session_id,body.context_id,reason='agent_batch',
                    fencing_token=body.fencing_token,receipt=receipt)
            except Exception:
                # Never reuse a worker with an uncommitted scene or uncertain write.
                runtime.sessions.close(session_id, body.context_id)
                raise
            return {**receipt['result'], 'request_id':body.request_id, 'replayed':False}
        if batch_category in ('milestone', 'debounced') and lock_snap is not None:
            saved_receipt = runtime.sessions.after_mutation(
                session_id,
                body.context_id,
                category=batch_category,
                reason='batch_commands',
                lock_snap=lock_snap,
            )
            if saved_receipt and isinstance(result, dict):
                result['workspace_revision'] = saved_receipt['workspace_revision']
                result['fencing_token'] = int(lock_snap['fencing_token'])
    return result
