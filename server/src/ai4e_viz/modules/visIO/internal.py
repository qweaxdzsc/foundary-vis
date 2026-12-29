"""服务端无状态可视化中转用例：供 Control 持 x-control-token 按任务聚合资产并触发全格式按需导出。"""
from __future__ import annotations

from pathlib import Path

from ai4e_viz.infrastructure.storage.atomic import contained, read_json
from ai4e_viz.modules.dataAssets import rebuild_task_bindings, task_visualization_scope
from ai4e_viz.modules.visTaskManage import read_latest_workspace, read_workspace_revision

from .assetRepository import list_assets
from .exportRepository import export_root, get_export, list_exports
from .save import read_asset

WORKSPACE_ASSET_ID = "workspace"


def _extract_origins(spec: dict | None, source_origins: dict | None = None) -> tuple[list[str], list[str]]:
    """提取去重后的关联作业 run_id 与版本 version_id 列表。"""
    job_ids: list[str] = []
    version_ids: list[str] = []
    origins_map = source_origins if isinstance(source_origins, dict) else {}
    for source in (spec or {}).get("sources") or []:
        if not isinstance(source, dict):
            continue
        origin = source.get("origin") if isinstance(source.get("origin"), dict) else {}
        if not origin and source.get("id") in origins_map and isinstance(origins_map[source["id"]], dict):
            origin = origins_map[source["id"]]
        job_id = str(origin.get("job_id") or "").strip()
        version_id = str(origin.get("version_id") or "").strip()
        if job_id and job_id not in job_ids:
            job_ids.append(job_id)
        if version_id and version_id not in version_ids:
            version_ids.append(version_id)
    return job_ids, version_ids


def _workspace_record(project_id: str, task_id: str, doc: dict) -> dict:
    """将任务共享工作区修订标准化为与已保存可视化一致的资产记录。"""
    job_ids, version_ids = _extract_origins(doc.get("spec"), doc.get("source_origins"))
    return {
        "schema_version": 1,
        "visualization_id": WORKSPACE_ASSET_ID,
        "project_id": project_id,
        "task_id": task_id,
        "kind": "workspace",
        "name": "任务共享工作区",
        "revision": int(doc["workspace_revision"]),
        "content_hash": str(doc["content_hash"]),
        "source_job_ids": job_ids,
        "source_version_ids": version_ids,
        "created_by": doc.get("updated_by"),
        "updated_by": doc.get("updated_by"),
        "created_at": doc.get("updated_at"),
        "updated_at": doc.get("updated_at"),
        "spec": doc.get("spec") or {},
        "source_origins": doc.get("source_origins") or {},
    }


def export_summary(exports: list[dict]) -> list[dict]:
    """返回紧凑的已完成导出摘要，供 Control 与 Report 优先复用已有成品。"""
    rows = []
    for item in exports:
        if item.get("status") != "succeeded":
            continue
        rows.append({
            "export_id": item["export_id"],
            "revision": item["revision"],
            "format": item["format"],
            "status": item["status"],
            "files": item.get("files") or [],
        })
    return rows


def list_task_visualizations(
    project_id: str,
    task_id: str,
    *,
    run_id: str | None = None,
    version_id: str | None = None,
) -> list[dict]:
    """列出任务内全部已保存可视化（含旧个人目录只读回落）及任务共享工作区最新修订。"""
    scope = task_visualization_scope(project_id, task_id, writable=False)
    items: list[dict] = []

    for asset in list_assets(scope):
        vid = str(asset["visualization_id"])
        job_ids = list(asset.get("source_job_ids") or [])
        version_ids: list[str] = list(asset.get("source_version_ids") or [])
        if not job_ids and not version_ids:
            try:
                full = read_asset(scope, vid)
                job_ids, version_ids = _extract_origins(full.get("spec"))
            except (OSError, ValueError, KeyError):
                pass
        if run_id and job_ids and run_id not in job_ids:
            continue
        if version_id and version_ids and version_id not in version_ids:
            continue
        exports = export_summary(list_exports(scope, vid))
        items.append({
            "visualization_id": vid,
            "project_id": project_id,
            "task_id": task_id,
            "kind": asset.get("kind", "phys_field"),
            "name": asset.get("name", vid),
            "revision": int(asset["revision"]),
            "content_hash": asset.get("content_hash", ""),
            "source_job_ids": job_ids,
            "source_version_ids": version_ids,
            "created_by": asset.get("created_by"),
            "updated_by": asset.get("updated_by"),
            "created_at": asset.get("created_at"),
            "updated_at": asset.get("updated_at"),
            "exports": exports,
        })

    ws = read_latest_workspace(project_id, task_id, scope_root_hint=scope["root"])
    if ws is not None:
        ws_rec = _workspace_record(project_id, task_id, ws)
        ws_jobs = ws_rec["source_job_ids"]
        ws_vers = ws_rec["source_version_ids"]
        if (not run_id or not ws_jobs or run_id in ws_jobs) and (not version_id or not ws_vers or version_id in ws_vers):
            ws_exports = export_summary(list_exports(scope, WORKSPACE_ASSET_ID, verify_asset=False))
            items.append({
                "visualization_id": WORKSPACE_ASSET_ID,
                "project_id": project_id,
                "task_id": task_id,
                "kind": "workspace",
                "name": ws_rec["name"],
                "revision": ws_rec["revision"],
                "content_hash": ws_rec["content_hash"],
                "source_job_ids": ws_jobs,
                "source_version_ids": ws_vers,
                "created_by": ws_rec["created_by"],
                "updated_by": ws_rec["updated_by"],
                "created_at": ws_rec["created_at"],
                "updated_at": ws_rec["updated_at"],
                "exports": ws_exports,
            })

    return items


def read_task_visualization(
    project_id: str,
    task_id: str,
    visualization_id: str,
    *,
    revision: int | None = None,
) -> dict:
    """读取任务内指定可视化（含任务共享工作区）的固定修订完整配置。"""
    scope = task_visualization_scope(project_id, task_id, writable=False)
    if visualization_id == WORKSPACE_ASSET_ID:
        if revision is None:
            doc = read_latest_workspace(project_id, task_id, scope_root_hint=scope["root"])
            if doc is None:
                raise FileNotFoundError("workspace_not_found")
        else:
            doc = read_workspace_revision(project_id, task_id, revision, scope_root_hint=scope["root"])
        return _workspace_record(project_id, task_id, doc)

    record = read_asset(scope, visualization_id, revision)
    job_ids, version_ids = _extract_origins(record.get("spec"))
    return {
        **record,
        "source_job_ids": record.get("source_job_ids") or job_ids,
        "source_version_ids": record.get("source_version_ids") or version_ids,
    }


def list_task_visualization_exports(
    project_id: str,
    task_id: str,
    visualization_id: str,
    *,
    revision: int | None = None,
) -> list[dict]:
    """列出指定可视化或工作区的全部导出及录制记录。"""
    scope = task_visualization_scope(project_id, task_id, writable=False)
    if visualization_id == WORKSPACE_ASSET_ID:
        doc = read_latest_workspace(project_id, task_id, scope_root_hint=scope["root"])
        if doc is None:
            raise FileNotFoundError("workspace_not_found")
        return list_exports(scope, WORKSPACE_ASSET_ID, revision=revision, verify_asset=False)
    return list_exports(scope, visualization_id, revision=revision, verify_asset=True)


def create_task_visualization_export(
    runtime,
    project_id: str,
    task_id: str,
    visualization_id: str,
    *,
    revision: int,
    options: dict,
) -> dict:
    """按固定修订重建只读任务数据绑定，在任务共享根触发无头全格式导出（不修改原配置）。"""
    saved = read_task_visualization(project_id, task_id, visualization_id, revision=revision)
    scope = task_visualization_scope(project_id, task_id, writable=True)
    bindings = rebuild_task_bindings(
        project_id,
        task_id,
        saved.get("spec") or {},
        source_origins=saved.get("source_origins"),
    )
    context = {"scope": scope, "bindings": bindings}
    return runtime.exports.create(
        context,
        visualization_id,
        revision,
        options,
        saved_override=saved if visualization_id == WORKSPACE_ASSET_ID else None,
    )


def get_task_visualization_export(
    project_id: str,
    task_id: str,
    visualization_id: str,
    export_id: str,
) -> dict:
    """查询任务可视化导出状态与已提交文件清单。"""
    scope = task_visualization_scope(project_id, task_id, writable=False)
    if visualization_id == WORKSPACE_ASSET_ID:
        return read_json(contained(export_root(scope, WORKSPACE_ASSET_ID, export_id, for_read=True), "manifest.json"))
    return get_export(scope, visualization_id, export_id)


def resolve_task_visualization_export_file(
    project_id: str,
    task_id: str,
    visualization_id: str,
    export_id: str,
    name: str,
) -> Path:
    """核验导出已提交且文件位于清单内后返回只读文件路径。"""
    scope = task_visualization_scope(project_id, task_id, writable=False)
    manifest = get_task_visualization_export(project_id, task_id, visualization_id, export_id)
    if manifest.get("status") != "succeeded" or name not in [f["name"] for f in manifest.get("files") or []]:
        raise ValueError("export_file_not_committed")
    return contained(export_root(scope, visualization_id, export_id, for_read=True), name)
