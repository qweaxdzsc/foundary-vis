"""作业产物索引：宿主任务目录按 Compute 布局现场读取，或使用可信宿主显式登记的清单；浏览器只提交产物身份。"""
import hashlib
import json
import os
import re
import threading
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path

# Compute 布局：<任务目录>/<版本>-r<修订>/<作业>/outputs/<节点>/attempts/<尝试>/...
NAME = re.compile(r'[A-Za-z0-9][A-Za-z0-9._-]*')
VERSION_DIR = re.compile(r'(?P<version>.+)-r(?P<revision>[0-9A-Za-z]+)')
PUBLIC_FIELDS = ('artifact_id', 'project_id', 'task_id', 'version_id', 'job_id', 'submitted_at', 'status', 'name', 'relative_path')
_cache, _cache_lock = {}, threading.Lock()


def _dirs(path):
    """只列合法名称的真实目录，忽略符号链接和不可读目录。"""
    try:
        return sorted(e.name for e in os.scandir(path) if e.is_dir(follow_symlinks=False) and NAME.fullmatch(e.name))
    except OSError:
        return []


def _attempt_order(name):
    """尝试目录按数字自然序比较，10 排在 9 之后。"""
    return tuple((0, int(part), '') if part.isdigit() else (1, 0, part) for part in re.split(r'(\d+)', name) if part)


def _job_files(job_dir):
    """每个节点只取最新一次尝试下的可视化文件；符号链接不算产物。"""
    from .serverFiles import MESH_SUFFIXES
    files = []
    outputs = job_dir / 'outputs'
    for node in _dirs(outputs):
        attempts = _dirs(outputs / node / 'attempts')
        if not attempts:
            continue
        latest = outputs / node / 'attempts' / max(attempts, key=_attempt_order)
        for root, subdirs, names in os.walk(latest, followlinks=False):
            subdirs.sort()
            files.extend(Path(root) / n for n in sorted(names)
                         if Path(n).suffix.lower() in MESH_SUFFIXES and not (Path(root) / n).is_symlink())
    return files


def _job_rows(task_dir, project, task, version_dir, job):
    """已结束（有运行报告）的作业才进清单；按报告修改时间缓存，未变化不重复遍历。"""
    job_dir = task_dir / version_dir / job
    try:
        stamp = (job_dir / 'run_report.json').stat().st_mtime_ns
    except OSError:
        return []
    key = str(job_dir)
    with _cache_lock:
        hit = _cache.get(key)
    if hit and hit[0] == stamp:
        return hit[1]
    matched = VERSION_DIR.fullmatch(version_dir)
    version = matched['version'] if matched else version_dir
    try:
        ok = json.loads((job_dir / 'run_report.json').read_text()).get('ok')
    except (OSError, ValueError, AttributeError):
        ok = None
    status = 'succeeded' if ok is True else 'failed' if ok is False else 'unknown'
    submitted = datetime.fromtimestamp(stamp / 1e9, timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
    rows = []
    for path in _job_files(job_dir):
        relative = path.relative_to(task_dir).as_posix()
        # 产物身份与原访问策略生成脚本相同，已保存场景的来源可以恢复。
        rows.append({'artifact_id': 'jr_' + hashlib.sha256(f'{project}/{task}/{relative}'.encode()).hexdigest()[:32],
                     'project_id': project, 'task_id': task, 'version_id': version, 'job_id': job,
                     'submitted_at': submitted, 'status': status, 'name': path.name,
                     'root_id': 'runs', 'relative_path': relative})
    with _cache_lock:
        _cache[key] = (stamp, rows)
    return rows


def scan_task_jobs(task_dir, project, task):
    """现场读取一个任务目录下全部已结束作业的产物；目录不存在时为空。"""
    task_dir = Path(task_dir)
    rows = []
    for version_dir in _dirs(task_dir):
        for job in _dirs(task_dir / version_dir):
            rows.extend(_job_rows(task_dir, project, task, version_dir, job))
    return rows


def _rows(context):
    """宿主任务目录现场读取；否则使用可信宿主显式登记的清单。"""
    scope = context.get('scope', {})
    root = context.get('file_roots', {}).get(context.get('job_root') or '')
    if root:
        return scan_task_jobs(root['path'], scope.get('project_id'), scope.get('task_id'))
    return context.get('job_results', [])


def job_results(context):
    """返回当前项目任务的作业产物索引，不返回根身份或服务器绝对路径。"""
    scope = context.get('scope', {})
    items = []
    for row in _rows(context):
        if row.get('project_id') != scope.get('project_id') or row.get('task_id') != scope.get('task_id'):
            raise ValueError('job_result_scope_mismatch')
        items.append({key: deepcopy(row[key]) for key in PUBLIC_FIELDS})
    return {'project_id': scope.get('project_id'), 'task_id': scope.get('task_id'), 'items': items}


def job_result_bindings(context, identities):
    """全批身份和范围先验证，再解析受控根；任何失败都不改变工作区。"""
    from .serverFiles import server_file_binding
    job_results(context)
    listed = _rows(context)
    rows = {row['artifact_id']: row for row in listed}
    if len(rows) != len(listed):
        raise ValueError('duplicate_job_artifact_identity')
    if len(identities) != len(set(identities)) or not identities:
        raise ValueError('invalid_job_artifact_selection')
    selected = []
    for identity in identities:
        if identity not in rows:
            raise PermissionError('job_artifact_not_authorized')
        row = rows[identity]
        selected.append((row, server_file_binding(context, row['root_id'], row['relative_path'])))
    sources, bindings = [], []
    for row, binding in selected:
        for source in binding['sources']:
            source['name'] = f"{row['version_id']} / {row['job_id']} / {row['name']}"
        sources.extend(binding['sources'])
        bindings.extend(binding['bindings'])
    return {'sources': sources, 'bindings': bindings}
