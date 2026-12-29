"""独立三维工作台与宿主模式的统一文件上传、校验、登记和定位。"""
from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Iterable

from .externalSources import COMPOSITE_SUFFIXES, inspect_composite_references
from .formats import ALL_MESH_SUFFIXES, DATA_SUFFIXES, MEDIA_SUFFIXES, TENSOR_SUFFIXES, format_fields
from .repository import (
    claim_upload,
    get_artifact,
    list_artifacts,
    upload_owner,
    upsert_artifact,
)
from .upload_storage import (
    StoredUploadFile,
    create_upload_batch_dir,
    sanitize_relative_path,
    stream_upload_file_to_dir,
    write_bytes_to_upload_dir,
)

UPLOAD_ROOT_ID = "_uploads"
_COMPOSITE_PRIORITY = {".pvd": 0, ".vtm": 1, ".pvtu": 2, ".pvtp": 2, ".pvti": 2, ".pvtr": 2, ".pvts": 2, ".gltf": 3}


def _asset_view(item: dict) -> str:
    fmt = str(item.get("format") or "").lower()
    if fmt:
        fields = format_fields(f"file.{fmt}")
        if fields:
            return fields["view"]
    name = str(item.get("name") or item.get("file_name") or "")
    fields = format_fields(name)
    return fields["view"] if fields else "mesh"


def public_asset(item):
    """只向浏览器提供资产身份、名称、打开视图及可选瞬态/复合元信息，不暴露实际机器路径。"""
    base = {key: item.get(key) for key in ("artifact_id", "name", "format", "size_bytes", "updated_at")}
    profile = item.get("profile") or {}
    extra = {}
    if profile.get("time_steps"):
        extra["time_steps"] = int(profile["time_steps"])
    if profile.get("companion_count"):
        extra["companion_count"] = int(profile["companion_count"])
    return base | extra | {"id": item["artifact_id"], "leaf": True, "view": _asset_view(item)}


def _authorized_upload(item):
    """任务委托不能借上传者身份读取同一用户在其他项目上传的文件。"""
    from .access import request_grant
    from .upload_storage import resolve_task_upload_path
    grant = request_grant.get()
    if not grant:
        return True
    project, task = grant.subject[2:]
    key = (item.get('profile') or {}).get('oss_key')
    path = resolve_task_upload_path(key, project_id=project, task_id=task)
    return path is not None and path.resolve() == Path(item['file_path']).resolve()


def list_data_assets(*, owner=None):
    """列出已上传的可视化资产。"""
    return [
        public_asset(item)
        for item in list_artifacts()
        if (owner is None or upload_owner(item["artifact_id"]) == owner) and _authorized_upload(item)
    ]


def _validate_mesh_file(path: Path) -> tuple[int, int]:
    """校验网格、复合网格或瞬态文件可读，返回 (有效子块数, 多时间步数)。"""
    from ai4e_viz.infrastructure.storage.atomic import contained
    from ai4e_viz.modules.visDatasets import pvd_entries
    from ai4e_viz.readers.mesh import VTKHDF_SUFFIXES, composite_blocks, read_mesh, vtkhdf_time_steps

    suffix = path.suffix.lower()
    if suffix in COMPOSITE_SUFFIXES:
        _, missing = inspect_composite_references(path)
        if missing:
            preview = "、".join(missing[:6])
            more = f" 等共 {len(missing)} 个" if len(missing) > 6 else ""
            raise ValueError(f"缺少关联文件：{preview}{more}；请使用「上传文件夹」一并上传")
    if suffix == ".pvd":
        entries = pvd_entries(path)
        if not entries:
            raise ValueError("PVD 文件中没有有效的时间步数据条目")
        first_file = contained(path.parent, entries[0][1])
        mesh = read_mesh(first_file)
        if not mesh.GetNumberOfPoints():
            raise ValueError("网格没有可显示的点")
        unique_times = {t for t, _ in entries}
        return 0, (len(unique_times) if len(unique_times) > 1 else 0)
    if suffix in VTKHDF_SUFFIXES:
        pairs = vtkhdf_time_steps(path)
        first_step = pairs[0][1] if pairs else None
        mesh = read_mesh(path, step=first_step)
        if not mesh.GetNumberOfPoints():
            raise ValueError("网格没有可显示的点")
        return 0, (len(pairs) if len(pairs) > 1 else 0)
    blocks = composite_blocks(path) if suffix == ".vtm" else []
    if blocks:
        # 校验至少首个块真实可读
        mesh = read_mesh(path, blocks[0]["block"])
        if not mesh.GetNumberOfPoints():
            raise ValueError("网格没有可显示的点")
        return len(blocks), 0
    mesh = read_mesh(path)
    if not mesh.GetNumberOfPoints():
        raise ValueError("网格没有可显示的点")
    return 0, 0


def _validate_data_file(path: Path) -> None:
    """校验数据或媒体类上传文件真实可读，避免把损坏文件登记为有效资产。"""
    from .dataPreview import _read_arrays, preview_data_file
    from .media import validate_media_file

    suffix = path.suffix.lower()
    if suffix in MEDIA_SUFFIXES:
        validate_media_file(path)
        return
    if suffix in TENSOR_SUFFIXES:
        arrays = _read_arrays(path)
        if not arrays:
            raise ValueError("张量文件中没有可显示的数组")
        return
    preview_data_file(path, limit=1)


def _register_stored_entry(
    stored: StoredUploadFile,
    *,
    owner: str | None = None,
    total_size: int | None = None,
    companion_count: int = 0,
) -> dict:
    """校验落盘文件并写入资产登记表，返回统一上传响应。"""
    path = stored.local_path
    fields = format_fields(path.name)
    if not fields:
        suffix = path.suffix.lower() or "无后缀"
        raise ValueError(f"暂不支持 {suffix} 格式，请上传三维模型/网格/点云、张量、表格、文本、图片或视频文件")
    suffix = fields["suffix"]
    view = fields["view"]
    block_count = 0
    time_steps = 0
    if suffix in ALL_MESH_SUFFIXES:
        block_count, time_steps = _validate_mesh_file(path)
        declared_kind = "field"
        id_prefix = "mesh-"
    elif suffix in DATA_SUFFIXES:
        _validate_data_file(path)
        declared_kind = "data"
        id_prefix = "data-"
    else:
        raise ValueError(f"暂不支持 {suffix} 格式")

    identity_seed = f"{owner or ''}:{stored.oss_key}:{stored.sha256}" if companion_count else (
        f"{owner}:{stored.sha256}" if owner else stored.sha256
    )
    asset_id = id_prefix + hashlib.sha256(identity_seed.encode("utf-8")).hexdigest()[:24]
    saved = upsert_artifact(
        {
            "artifact_id": asset_id,
            "name": path.name,
            "file_name": path.name,
            "file_path": str(path),
            "format": suffix[1:].upper(),
            "sha256": stored.sha256,
            "size_bytes": int(total_size if total_size is not None else stored.size_bytes),
            "declared_kind": declared_kind,
            "source": "uploaded",
            "profile": {
                "oss_key": stored.oss_key,
                "relative_path": stored.relative_path,
                "view": view,
                **({"blocks": block_count} if block_count else {}),
                **({"time_steps": time_steps} if time_steps > 1 else {}),
                **({"companion_count": companion_count} if companion_count else {}),
            },
        }
    )
    if owner:
        claim_upload(asset_id, owner)
    result = {
        "artifact": public_asset(saved),
        "artifact_id": saved["artifact_id"],
        "view": view,
        "oss_key": stored.oss_key,
    }
    if view != "mesh":
        result["root_id"] = UPLOAD_ROOT_ID
        result["path"] = saved["artifact_id"]
    if block_count:
        result["blocks"] = block_count
    if time_steps > 1:
        result["time_steps"] = time_steps
    if companion_count:
        result["companion_count"] = companion_count
    return result


def register_uploaded_asset(
    filename: str,
    content: bytes,
    *,
    owner: str | None = None,
    project_id: str | None = None,
    task_id: str | None = None,
) -> dict:
    """验证单文件可读并写入独立 OSS 前缀后登记，失败文件不进入可选来源。"""
    suffix = Path(filename).suffix.lower()
    if suffix not in (ALL_MESH_SUFFIXES | DATA_SUFFIXES):
        raise ValueError(f"暂不支持 {suffix or '该'} 格式，请上传三维模型/网格/点云、张量、表格、文本、图片或视频文件")
    _, batch_dir, oss_prefix = create_upload_batch_dir(project_id=project_id, task_id=task_id, owner=owner)
    stored = write_bytes_to_upload_dir(content, batch_dir, oss_prefix, Path(filename).name)
    return _register_stored_entry(stored, owner=owner)


async def register_uploaded_batch(
    files: Iterable[tuple[object, str]],
    *,
    owner: str | None = None,
    project_id: str | None = None,
    task_id: str | None = None,
) -> list[dict]:
    """流式接收单文件或多文件/文件夹批次：自动识别 .pvd/.vtm/.pvtu 主入口与关联子块。"""
    items = list(files)
    if not items:
        raise ValueError("请选择要上传的文件")
    _, batch_dir, oss_prefix = create_upload_batch_dir(project_id=project_id, task_id=task_id, owner=owner)
    stored_files: list[StoredUploadFile] = []
    for upload_file, raw_rel in items:
        safe_rel = sanitize_relative_path(raw_rel or getattr(upload_file, "filename", "") or "mesh.vtu")
        stored_files.append(await stream_upload_file_to_dir(upload_file, batch_dir, oss_prefix, safe_rel))
    from .access import request_grant, recheck_grant
    await recheck_grant(request_grant.get())

    # 识别复合主索引及其引用成员，避免把 .vtm 的附属 .vti 重复注册成独立资产。
    by_path = {entry.local_path.resolve(): entry for entry in stored_files}
    composite_entries = sorted(
        [entry for entry in stored_files if entry.local_path.suffix.lower() in COMPOSITE_SUFFIXES],
        key=lambda e: (_COMPOSITE_PRIORITY.get(e.local_path.suffix.lower(), 9), e.relative_path),
    )
    companion_paths: set[Path] = set()
    companion_map: dict[Path, list[Path]] = {}
    for entry in composite_entries:
        resolved = entry.local_path.resolve()
        if resolved in companion_paths:
            continue
        present, _ = inspect_composite_references(resolved)
        companion_map[resolved] = present
        for member in present:
            if member in by_path and member != resolved:
                companion_paths.add(member)

    results: list[dict] = []
    for entry in stored_files:
        resolved = entry.local_path.resolve()
        if resolved in companion_paths:
            continue
        members = companion_map.get(resolved, [])
        total_size = entry.size_bytes + sum(by_path[m].size_bytes for m in members if m in by_path)
        results.append(
            _register_stored_entry(
                entry,
                owner=owner,
                total_size=total_size,
                companion_count=len(members),
            )
        )
    return results


def resolve_data_asset_file(asset_id, *, owner=None, project_id=None, task_id=None):
    """将已登记身份解析为工作台内部可读路径；传入任务上下文时放行同任务 OSS 上传共享。"""
    from .upload_storage import resolve_task_upload_path

    if owner is not None and upload_owner(asset_id) != owner:
        # 非上传本人时，仅当资产属于当前已授权任务的 OSS 上传前缀内才允许同任务协作者只读访问。
        if project_id and task_id:
            try:
                item = get_artifact(asset_id)
            except KeyError as exc:
                raise PermissionError("upload_not_authorized") from exc
            oss_key = str((item.get("profile") or {}).get("oss_key") or "")
            task_path = resolve_task_upload_path(oss_key, project_id=project_id, task_id=task_id) if oss_key else None
            if task_path is not None:
                return public_asset(item), str(task_path)
        raise PermissionError("upload_not_authorized")
    item = get_artifact(asset_id)
    if not _authorized_upload(item):
        raise PermissionError("upload_not_authorized")
    return public_asset(item), item["file_path"]
