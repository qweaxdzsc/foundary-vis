"""任务文件的版本化下载引用。只有重新扫描的授权清单可以解析引用。"""
from hashlib import sha256
import json

from .externalSources import COMPOSITE_SUFFIXES, inspect_composite_references
from .formats import UPLOAD_ALL_SUFFIXES
from .serverFiles import server_path


def _reference(context, key, path):
    """引用绑定任务、清单成员和文件版本，避免大文件列目录时读完整内容。"""
    scope = context["scope"]
    meta = path.stat()
    version = [scope["project_id"], scope["task_id"], key, meta.st_size, meta.st_mtime_ns,
               meta.st_ctime_ns, meta.st_dev, meta.st_ino]
    return {"file_id": "vf_" + sha256(json.dumps(version).encode()).hexdigest(),
            "name": path.name, "size": meta.st_size, "action": "download"}


def file_members(context, row):
    """只接受服务端作业或已恢复工作区成员，不接受客户端路径。"""
    relative = row.get("relative_path") or row["path"]
    root, path = server_path(context, row["root_id"], relative, suffixes=UPLOAD_ALL_SUFFIXES)
    key = [row.get("version_id"), row.get("job_id"), row.get("artifact_id"), row["root_id"], relative]
    if row["root_id"] == "runs" and root / relative != path:
        raise PermissionError("source_path_changed")
    yield _reference(context, key, path), path
    if path.suffix.lower() in COMPOSITE_SUFFIXES:
        members, _ = inspect_composite_references(path)
        for member in sorted(set(members)):
            if member == path or not member.is_relative_to(path.parent):
                continue
            if member.suffix.lower() not in UPLOAD_ALL_SUFFIXES or not member.is_file():
                continue
            part = member.relative_to(path.parent).as_posix()
            yield {**_reference(context, [key, part], member), "member": part}, member


def download_info(context, row):
    """列表只输出无路径的标识与大小，附属件保留组内相对位置。"""
    try:
        return [info for info, _ in file_members(context, row)]
    except (OSError, KeyError, ValueError):
        return []


def task_uploads(context):
    """委托上传目录只包含当前项目、任务中可重新验证的上传件。"""
    from .access import request_grant
    from .application import UPLOAD_ROOT_ID, list_data_assets
    grant = request_grant.get()
    scope = context['scope']
    if not grant or grant.subject[2:] != (scope['project_id'], scope['task_id']):
        raise PermissionError('task_scope_required')
    for asset in list_data_assets():
        row = {'root_id': UPLOAD_ROOT_ID, 'path': asset['artifact_id'], 'artifact_id':asset['artifact_id']}
        try:
            for info, path in file_members(context, row):
                yield {**info, 'artifact_id':asset['artifact_id']}, path
        except (OSError, ValueError, KeyError):
            continue
