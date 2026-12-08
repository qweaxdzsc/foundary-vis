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
    runtime.sessions.notify(session_id)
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
            sources, bindings = _register_binding_sources(runtime, source_binding(resolved, resolved.name, validated.block))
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
        _, file_path = resolve_data_asset_file(validated.asset_id, owner=context.get('user_id'))
        asset = get_artifact(validated.asset_id)
        path = Path(file_path)
        if validated.member:
            if not path.is_dir():
                raise ValueError('source_member_requires_directory')
            path = contained(path, validated.member)
        suffix = path.suffix.lower()
        if suffix in ALL_MESH_SUFFIXES:
            binding = source_binding(path, asset.get('name', validated.asset_id), asset_id=validated.asset_id, member=validated.member)
            profile = asset.get('profile') or {}
            for source in binding['sources']:
                origin = dict(source.get('origin') or {})
                origin.setdefault('kind', 'upload')
                origin.setdefault('file_name', source.get('name') or asset.get('name', validated.asset_id))
                if profile.get('oss_key'):
                    origin['relative_path'] = profile['oss_key']
                source['origin'] = origin
            sources, bindings = _register_binding_sources(runtime, binding)
            return {'sources': sources, 'bindings': bindings, 'data_files': []}
        if suffix in DATA_SUFFIXES:
            key = f'{UPLOAD_ROOT_ID}:{validated.asset_id}'
            name = asset.get('name', path.name)
            return {
                'sources': [],
                'bindings': [],
                'data_files': [{
                    'key': key,
                    'name': name,
                    'file_name': name,
                    'root_id': UPLOAD_ROOT_ID,
                    'path': validated.asset_id,
                }],
            }
        raise ValueError('请选择支持的可视化文件')

    if op == 'open_example':
        if context.get('host') == 'dojo':
            raise PermissionError('host_source_authorization_required')
        example_id = validated.example_id
        if example_id in EXAMPLES or (example_id in CASES and CASES[example_id].get('view') == 'mesh'):
            sources, bindings = _register_binding_sources(runtime, example_binding(example_id))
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
    from ai4e_viz.modules.dataAssets import remember_context_sources, session_limits
    from .contracts import BATCH_LOAD_OPERATIONS

    context = runtime.context(body.context_id)
    session = runtime.sessions.get(session_id, body.context_id)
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
                return preflight['response']

            existing_ui_keys = set(preflight.get('ui_data_asset_keys') or [])
            planned_3d_keys = set(existing_3d_keys)
            planned_ui_keys = set(existing_ui_keys)

            prepared_steps: list[dict] = []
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
            snapshot = result.get('snapshot')
            if isinstance(snapshot, dict) and isinstance(snapshot.get('spec'), dict):
                context['sources'] = snapshot['spec']['sources']
                remember_context_sources(context)
        runtime.sessions.notify(session_id)
    return result
