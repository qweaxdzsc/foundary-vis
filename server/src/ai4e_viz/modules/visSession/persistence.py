"""公共会话底座——任务工作区快照提取、可移植来源解析与断链优雅降级。

职责：
1. 将内存会话的权威状态（三维 spec + 可移植 source_origins + 非三维 workspace_ui）提取为不含机器路径的纯净字典；
2. 恢复时按当前登录用户在 Control/上下文中的实时权限，逐来源重建可信 bindings 与数据/图片/视频资产；
3. 当部分原始文件已被删除、移动或失去权限时，自动裁剪失效来源及其下游管线/探针/图层/窗口并产出中文告警，
   保障其余有效资产照常恢复。
"""

from __future__ import annotations

from copy import deepcopy
import hashlib
import json
import re
from pathlib import Path

from ai4e_viz.modules.dataAssets import (
    AccessDenied,
    DATA_SUFFIXES,
    dependency_snapshot,
    example_binding,
    get_artifact,
    resolve_data_asset_file,
    resolve_task_upload_path,
    server_file_binding,
    server_path,
    source_binding,
    source_fingerprint,
)
from ai4e_viz.modules.visTaskManage import balanced_layout, extract_task_identity


def build_source_origin(kind: str, **fields) -> dict:
    """构造可移植来源描述（仅保留逻辑引用，严禁写入服务器绝对路径）。"""
    record = {"kind": kind}
    for key, value in fields.items():
        if value is not None and value != "":
            record[key] = value
    return record


def _enrich_data_assets(data_assets: list[dict], context: dict) -> list[dict]:
    """为 _uploads 类的非三维数据/图片/视频资产补齐便携 oss_key，脱离本地 SQLite 也能跨用户恢复。"""
    enriched: list[dict] = []
    for item in data_assets or []:
        if not isinstance(item, dict):
            continue
        copy = deepcopy(item)
        if copy.get("root_id") == "_uploads" and not copy.get("oss_key"):
            raw_path = str(copy.get("path") or "")
            if raw_path and "/" not in raw_path:
                try:
                    art = get_artifact(raw_path)
                    oss_key = str((art.get("profile") or {}).get("oss_key") or "")
                    if oss_key:
                        copy["oss_key"] = oss_key
                        copy.setdefault("artifact_id", raw_path)
                except KeyError:
                    pass
        enriched.append(copy)
    return enriched


def _infer_origin_from_source(source: dict, context: dict) -> dict | None:
    """兼容旧会话：若 context.source_origins 未显式记录该来源，从 source.origin 与绑定回退推断可移植引用。"""
    origin = source.get("origin") if isinstance(source.get("origin"), dict) else {}
    kind = str(origin.get("kind") or "")
    ref = source.get("ref") if isinstance(source.get("ref"), dict) else {}
    if kind == "job" and origin.get("relative_path"):
        return build_source_origin(
            "job",
            relative_path=origin.get("relative_path"),
            version_id=origin.get("version_id"),
            job_id=origin.get("job_id"),
            artifact_id=origin.get("artifact_id") or ref.get("asset_id"),
            name=source.get("name"),
            file_name=origin.get("file_name"),
            member=ref.get("member") or "",
            block=source.get("block"),
        )
    if kind == "upload":
        oss_key = origin.get("relative_path") or origin.get("oss_key")
        asset_id = ref.get("asset_id")
        if not oss_key and asset_id:
            try:
                art = get_artifact(asset_id)
                oss_key = (art.get("profile") or {}).get("oss_key")
            except KeyError:
                pass
        return build_source_origin(
            "upload",
            oss_key=oss_key,
            artifact_id=asset_id,
            name=source.get("name"),
            file_name=origin.get("file_name"),
            member=ref.get("member") or "",
            block=source.get("block"),
        )
    if kind == "example" and origin.get("example_id"):
        return build_source_origin(
            "example",
            example_id=origin.get("example_id"),
            name=source.get("name"),
            member=ref.get("member") or "",
        )
    if kind == "server_file" and origin.get("root_id") and origin.get("relative_path"):
        return build_source_origin(
            "server_file",
            root_id=origin.get("root_id"),
            relative_path=origin.get("relative_path"),
            name=source.get("name"),
            member=ref.get("member") or "",
            block=source.get("block"),
        )
    return None


def extract_workspace_payload(session_state: dict, context: dict) -> dict:
    """从权威会话状态与上下文提取可落盘 OSS 的任务工作区载荷（零机器绝对路径）。"""
    snapshot = session_state.get("snapshot") if isinstance(session_state, dict) else {}
    spec = deepcopy((snapshot or {}).get("spec") or {})
    raw_ui = deepcopy((session_state or {}).get("workspace_ui") or {})
    if isinstance(raw_ui.get("data_assets"), list):
        raw_ui["data_assets"] = _enrich_data_assets(raw_ui["data_assets"], context)

    known_origins = context.get("source_origins") if isinstance(context.get("source_origins"), dict) else {}
    source_origins: dict[str, dict] = {}
    for source in spec.get("sources") or []:
        sid = str(source.get("id") or "")
        if not sid:
            continue
        entry = known_origins.get(sid)
        if not isinstance(entry, dict):
            entry = _infer_origin_from_source(source, context)
        if isinstance(entry, dict):
            source_origins[sid] = deepcopy(entry)

    return {
        "spec": spec,
        "source_origins": source_origins,
        "workspace_ui": raw_ui,
    }


def _finalize_binding_revisions(bundle: dict) -> dict:
    """按 Runtime.register 相同口径补齐单条绑定的 dependencies 与 data_revision。"""
    bundle = {
        **bundle,
        "bindings": [dict(b) for b in bundle.get("bindings", [])],
        "sources": [dict(s) for s in bundle.get("sources", [])],
    }
    for binding in bundle["bindings"]:
        if "data_revision" in binding:
            continue
        path = Path(binding["path"])
        deps = dependency_snapshot(path)
        binding["dependencies"] = deps
        binding["data_revision"] = hashlib.sha256(
            json.dumps([source_fingerprint(path), deps, binding.get("frames", [])], sort_keys=True).encode()
        ).hexdigest()
        for src in bundle["sources"]:
            if src["ref"] == binding["ref"]:
                src["data_revision"] = binding["data_revision"]
    return bundle


def _resolve_single_source_bundle(context: dict, source: dict, origin: dict) -> dict:
    """按当前授权上下文实时重解析单个三维来源，返回含可信 bindings 与刷新后 sources 的绑定包。"""
    kind = str(origin.get("kind") or "")
    task_id_info = extract_task_identity(context)
    project_id, task_id = task_id_info["project_id"], task_id_info["task_id"]

    if kind == "example":
        example_id = str(origin.get("example_id") or "")
        if not example_id:
            raise ValueError("missing_example_id")
        return _finalize_binding_revisions(example_binding(example_id))

    if kind == "job":
        rel = str(origin.get("relative_path") or "")
        if not rel:
            raise ValueError("missing_job_relative_path")
        if context.get('auth_mode') == 'delegated':
            from ai4e_viz.modules.dataAssets import job_results
            version, job = origin.get('version_id'), origin.get('job_id')
            if not version or not job:
                raise PermissionError('missing_job_scope')
            rows = job_results(context, version_ids=[version], job_ids=[job])['items']
            if sum(row['relative_path']==rel and row['version_id']==version and row['job_id']==job
                   for row in rows) != 1:
                raise ValueError('job_result_unavailable')
        root_id = str(origin.get("root_id") or context.get("job_root") or "runs")
        bundle = server_file_binding(context, root_id, rel, origin.get("block"))
        return _finalize_binding_revisions(bundle)

    if kind == "server_file":
        root_id = str(origin.get("root_id") or "")
        rel = str(origin.get("relative_path") or "")
        bundle = server_file_binding(context, root_id, rel, origin.get("block"))
        return _finalize_binding_revisions(bundle)

    if kind == "upload":
        asset_id = str(origin.get("artifact_id") or (source.get("ref") or {}).get("asset_id") or "")
        oss_key = str(origin.get("oss_key") or "")
        member = str(origin.get("member") or "")
        file_path: Path | None = None
        display_name = str(origin.get("name") or source.get("name") or asset_id or "upload")
        if asset_id:
            try:
                _, raw_fp = resolve_data_asset_file(
                    asset_id,
                    owner=context.get("user_id"),
                    project_id=project_id,
                    task_id=task_id,
                )
                candidate = Path(raw_fp).resolve()
                if candidate.is_file() or candidate.is_dir():
                    file_path = candidate
            except (KeyError, PermissionError, ValueError, FileNotFoundError):
                pass
        if file_path is None and oss_key:
            file_path = resolve_task_upload_path(oss_key, project_id=project_id, task_id=task_id)
        if file_path is None or not file_path.exists():
            raise FileNotFoundError(f"upload_source_missing:{display_name}")
        target_path = file_path
        if member and file_path.is_dir():
            from ai4e_viz.infrastructure.storage.atomic import contained
            target_path = contained(file_path, member)
        bundle = source_binding(target_path, display_name, block=origin.get("block"), asset_id=asset_id or None, member=member)
        return _finalize_binding_revisions(bundle)

    raise ValueError(f"unsupported_source_origin:{kind}")


def _prune_removed_sources(spec: dict, removed_source_ids: set[str]) -> dict:
    """级联裁剪失效三维来源及其全部下游管线节点、探针、图层与空折线视图。"""
    if not removed_source_ids:
        return spec
    cleaned = deepcopy(spec)
    cleaned["sources"] = [s for s in cleaned.get("sources") or [] if s.get("id") not in removed_source_ids]

    dead_ids = set(removed_source_ids)
    changed = True
    while changed:
        changed = False
        for node in cleaned.get("pipeline") or []:
            if node.get("id") not in dead_ids and node.get("input") in dead_ids:
                dead_ids.add(node.get("id"))
                changed = True
    cleaned["pipeline"] = [n for n in cleaned.get("pipeline") or [] if n.get("id") not in dead_ids]
    cleaned["probes"] = [p for p in cleaned.get("probes") or [] if p.get("input") not in dead_ids]
    probe_ids = {p.get("id") for p in cleaned["probes"]}
    valid_inputs = {s.get("id") for s in cleaned["sources"]} | {n.get("id") for n in cleaned["pipeline"]} | probe_ids
    cleaned["layers"] = [layer for layer in cleaned.get("layers") or [] if layer.get("input") in valid_inputs]

    kept_views = []
    for view in cleaned.get("views") or []:
        if view.get("type") == "line_chart":
            chart_src = (view.get("chart") or {}).get("source")
            if chart_src and chart_src not in valid_inputs:
                continue
        kept_views.append(view)
    if not kept_views and cleaned["sources"]:
        kept_views = [{"id": 0, "name": "RenderView1", "type": "render", "axes": True, "shadows": False}]
    cleaned["views"] = kept_views
    view_ids = [v["id"] for v in kept_views]
    cleaned["layers"] = [layer for layer in cleaned["layers"] if layer.get("view") in view_ids]
    if view_ids:
        cleaned["layout"] = balanced_layout(view_ids)
    else:
        cleaned["layout"] = {}
    return cleaned


class WorkspaceRestoreIncomplete(Exception):
    """拒绝发布部分恢复的会话，只返回安全对象编号与固定原因码。"""

    def __init__(self, issues):
        """不传出文件位置、原始异常或未授权的对象属性。"""
        super().__init__("workspace_restore_incomplete")
        self.issues = issues


def _issue(issues, kind, identity, index, reason):
    """数据窗口的内部键可能含文件路径，无法公开的键用保存时的序号定位。"""
    key = str(identity or "")
    safe_id = key if re.fullmatch(r"[A-Za-z0-9_-][A-Za-z0-9_.-]{0,127}", key) else f"{kind}:{index}"
    issues.append({"kind": kind, "id": safe_id, "reason": reason})


def _reason(error):
    """权限问题不降级成内容缺失，其他异常仅返回白名单原因。"""
    if isinstance(error, (PermissionError, AccessDenied)):
        raise error
    if isinstance(error, FileNotFoundError):
        return "source_missing"
    code = str(error)
    if code in {"storage_path_escape", "未授权的文件目录", "授权目录已变更，请重新登记"}:
        raise PermissionError("workspace_scope_mismatch") from None
    if code in {"source_changed", "data_revision_changed", "source_ambiguous", "job_result_unavailable"}:
        return code
    return "source_unavailable"


def _affected_nodes(spec, missing, issues):
    """报告来源缺失影响的下游对象，不丢弃原始工作区中的标识。"""
    blocked = set(missing)
    pending = [(kind, i, obj) for kind in ("pipeline", "probes", "layers")
               for i, obj in enumerate(spec.get(kind) or [])]
    while pending:
        remaining = []
        for kind, i, obj in pending:
            if obj.get("input") not in blocked:
                remaining.append((kind, i, obj))
                continue
            _issue(issues, kind, obj.get("id"), i, "dependency_unavailable")
            if obj.get("id"):
                blocked.add(obj["id"])
        if len(remaining) == len(pending):
            break
        pending = remaining


def _validate_and_prune_workspace_ui(context: dict, raw_ui: dict, warnings: list[str], issues=None) -> dict:
    """校验非三维资产（图片/视频/张量/表格/折线/文本）当前可读性，失效项自动裁剪并记录中文告警。"""
    ui = deepcopy(raw_ui) if isinstance(raw_ui, dict) else {}
    data_assets = ui.get("data_assets") if isinstance(ui.get("data_assets"), list) else []
    data_windows = ui.get("data_windows") if isinstance(ui.get("data_windows"), list) else []
    scope = context.get("scope") if isinstance(context.get("scope"), dict) else {}
    project_id = scope.get("project_id")
    task_id = scope.get("task_id")

    kept_assets: list[dict] = []
    kept_keys: set[str] = set()
    for index, asset in enumerate(data_assets):
        if not isinstance(asset, dict):
            if issues is not None:
                _issue(issues, "asset", None, index, "invalid_asset")
            continue
        key = str(asset.get("key") or "")
        root_id = str(asset.get("root_id") or "")
        rel_path = str(asset.get("path") or "")
        oss_key = str(asset.get("oss_key") or "")
        display_name = str(asset.get("name") or asset.get("file_name") or rel_path or key)
        if not root_id or not rel_path:
            if issues is not None:
                _issue(issues, "asset", key, index, "binding_missing")
            continue
        ok = False
        try:
            server_path(context, root_id, rel_path, suffixes=DATA_SUFFIXES)
            ok = True
        except Exception as exc:
            # _uploads 类资产脱离本地 SQLite 时，尝试按便携 oss_key 改写 path 后重新验证。
            if root_id == "_uploads" and oss_key:
                resolved = resolve_task_upload_path(oss_key, project_id=project_id, task_id=task_id)
                if resolved is not None and resolved.suffix.lower() in DATA_SUFFIXES:
                    asset = {**asset, "path": oss_key}
                    ok = True
            if not ok and issues is not None:
                _issue(issues, "asset", key, index, _reason(exc))
        if ok:
            kept_assets.append(asset)
            kept_keys.add(key)
        else:
            warnings.append(f"数据/媒体原文件已失效或无权访问，已跳过：{display_name}")

    kept_windows: list[dict] = []
    for index, win in enumerate(data_windows):
        if not isinstance(win, dict):
            if issues is not None:
                _issue(issues, "window", None, index, "invalid_window")
            continue
        assets_in_win = [k for k in (win.get("assets") or []) if k in kept_keys]
        if issues is not None and len(assets_in_win) != len(win.get("assets") or []):
            _issue(issues, "window", win.get("key"), index, "dependency_unavailable")
        if assets_in_win or not (win.get("assets") or []):
            kept_windows.append({**win, "assets": assets_in_win})

    ui["data_assets"] = kept_assets
    ui["data_windows"] = kept_windows
    active = str(ui.get("active_target") or "")
    if active.startswith("data:") and not any(f"data:{w.get('key')}" == active for w in kept_windows):
        ui["active_target"] = "view:0"
    return ui


def prepare_restore_plan(context: dict, saved_doc: dict, *, strict_restore: bool = False) -> dict:
    """根据 OSS 已保存任务工作区文档，结合当前用户授权实时重建 bindings、降级 spec 与 workspace_ui。"""
    spec = deepcopy(saved_doc.get("spec") or {})
    strict = strict_restore or context.get('auth_mode') == 'delegated'
    issues = []
    if strict:
        scope = context['scope']
        if any(saved_doc.get(k, scope[k]) != scope[k] for k in ('project_id', 'task_id')):
            raise PermissionError('workspace_scope_mismatch')
    saved_origins = saved_doc.get("source_origins") if isinstance(saved_doc.get("source_origins"), dict) else {}
    warnings: list[str] = []
    restored_bindings: list[dict] = []
    restored_origins: dict[str, dict] = {}
    removed_source_ids: set[str] = set()
    existing_bindings = context.get("bindings") if isinstance(context.get("bindings"), list) else []

    for index, source in enumerate(spec.get("sources") or []):
        sid = str(source.get("id") or "")
        label = str(source.get("name") or sid)
        origin = saved_origins.get(sid) or _infer_origin_from_source(source, context)
        matched_binding = None
        matched_source = None

        if isinstance(origin, dict):
            try:
                bundle = _resolve_single_source_bundle(context, source, origin)
                candidates = bundle.get("sources") or []
                target_member = str((source.get("ref") or {}).get("member") or origin.get("member") or "")
                target_block = source.get("block")
                if strict:
                    matches = [s for s in candidates
                               if (not target_member or (s.get('ref') or {}).get('member') == target_member)
                               and (target_block is None or s.get('block') == target_block)]
                    if len(matches) != 1:
                        raise ValueError('source_ambiguous')
                    matched_source = matches[0]
                    old_ref, new_ref = source.get('ref') or {}, matched_source.get('ref') or {}
                    if any(old_ref.get(k) and old_ref[k] != new_ref.get(k)
                           for k in ('asset_id','revision','member','project_id')):
                        raise ValueError('source_changed')
                    if source.get('data_revision') and source['data_revision'] != matched_source.get('data_revision'):
                        raise ValueError('data_revision_changed')
                elif target_member:
                    matched_source = next((s for s in candidates if str((s.get("ref") or {}).get("member") or "") == target_member), None)
                if matched_source is None and target_block is not None:
                    matched_source = next((s for s in candidates if s.get("block") == target_block), None)
                if matched_source is None and candidates:
                    matched_source = candidates[0]
                if matched_source is not None:
                    matched_binding = next(
                        (b for b in bundle.get("bindings") or [] if b.get("ref") == matched_source.get("ref")),
                        None,
                    )
            except Exception as exc:
                if strict_restore:
                    _issue(issues, "source", sid, index, _reason(exc))
                    removed_source_ids.add(sid)
                    continue
                if strict:
                    raise PermissionError('workspace_source_unavailable:' + sid) from None
                warnings.append(f"三维来源原文件已失效或无权访问，已跳过「{label}」（{exc}）")
                removed_source_ids.add(sid)
                continue
        else:
            # 兜底：检查当前 context.bindings 中是否已有同一固定 ref 的绑定
            ref = source.get("ref") or {}
            found = next(
                (b for b in existing_bindings if all(b.get("ref", {}).get(k) == ref.get(k) for k in ("project_id", "asset_id", "revision", "member"))),
                None,
            )
            if found and Path(found["path"]).exists():
                matched_binding = dict(found)
                matched_source = source
                if strict_restore and source.get("data_revision"):
                    # 旧修订只有固定绑定时，重新计算实际文件及依赖的版本。
                    matched_binding.pop("data_revision", None)
                    try:
                        fresh = _finalize_binding_revisions({"sources": [source], "bindings": [matched_binding]})
                        matched_binding = fresh["bindings"][0]
                        if matched_binding["data_revision"] != source["data_revision"]:
                            raise ValueError("data_revision_changed")
                    except (ValueError, OSError, KeyError) as exc:
                        _issue(issues, "source", sid, index, _reason(exc))
                        removed_source_ids.add(sid)
                        continue
            else:
                _issue(issues, "source", sid, index, "binding_missing")
                warnings.append(f"三维来源缺少可移植绑定信息，已跳过「{label}」")
                removed_source_ids.add(sid)
                continue

        if matched_source is None or matched_binding is None:
            _issue(issues, "source", sid, index, "binding_unmatched")
            warnings.append(f"三维来源未能匹配有效块或成员，已跳过「{label}」")
            removed_source_ids.add(sid)
            continue

        # 刷新固定 ref 与 data_revision，确保文件内容变更或重解析后仍可顺利打开
        source["ref"] = deepcopy(matched_source["ref"])
        if matched_source.get("data_revision"):
            source["data_revision"] = matched_source["data_revision"]
        elif matched_binding.get("data_revision"):
            source["data_revision"] = matched_binding["data_revision"]
        if matched_source.get("origin") and not source.get("origin"):
            source["origin"] = deepcopy(matched_source["origin"])
        restored_bindings.append(matched_binding)
        if isinstance(origin, dict):
            restored_origins[sid] = deepcopy(origin)

    if strict_restore and removed_source_ids:
        _affected_nodes(spec, removed_source_ids, issues)
    elif removed_source_ids:
        spec = _prune_removed_sources(spec, removed_source_ids)

    workspace_ui = _validate_and_prune_workspace_ui(context, saved_doc.get("workspace_ui") or {}, warnings,
                                                issues if strict_restore else None)
    if strict_restore and issues:
        raise WorkspaceRestoreIncomplete(issues)
    if strict and warnings:
        raise PermissionError('workspace_source_unavailable')
    return {
        "spec": spec,
        "bindings": restored_bindings,
        "source_origins": restored_origins,
        "workspace_ui": workspace_ui,
        "restore_warnings": warnings,
        "workspace_revision": int(saved_doc.get("workspace_revision") or 0),
        "updated_at": saved_doc.get("updated_at"),
        "updated_by": saved_doc.get("updated_by"),
    }


__all__ = [
    "build_source_origin",
    "extract_workspace_payload",
    "prepare_restore_plan",
]
