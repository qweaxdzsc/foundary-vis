"""作业产物索引：宿主任务目录按 Compute 布局现场读取，或使用可信宿主显式登记的清单；浏览器只提交产物身份。"""
import hashlib
import json
import os
import re
import threading
from concurrent.futures import ThreadPoolExecutor
from weakref import WeakValueDictionary
from datetime import datetime, timezone
from pathlib import Path

from .externalSources import COMPOSITE_SUFFIXES, inspect_composite_references
from .formats import ALL_MESH_SUFFIXES, DATA_SUFFIXES, UPLOAD_ALL_SUFFIXES, format_fields

# Compute 布局：<任务目录>/<版本>-r<修订>/<作业>/outputs/<节点>/attempts/<尝试>/...
NAME = re.compile(r'[A-Za-z0-9][A-Za-z0-9._-]*')
VERSION_DIR = re.compile(r'(?P<version>.+)-r(?P<revision>[0-9A-Za-z]+)')
PUBLIC_FIELDS = ('artifact_id', 'project_id', 'task_id', 'version_id', 'job_id', 'submitted_at', 'status', 'name', 'relative_path')
_COMPOSITE_ORDER = {'.pvd': 0, '.vtm': 1, '.pvtu': 2, '.pvtp': 2, '.pvti': 2, '.pvtr': 2, '.pvts': 2, '.gltf': 3}
_cache, _cache_lock = {}, threading.Lock()
_job_locks = WeakValueDictionary()
# 所有任务共享上限，避免每个浏览器各自创建一批挂载盘扫描线程。
_scans = ThreadPoolExecutor(max_workers=4, thread_name_prefix='job-index')


def _version_of_dir(version_dir):
    matched = VERSION_DIR.fullmatch(version_dir)
    return matched['version'] if matched else version_dir


def _dirs(path):
    """只列合法名称的真实目录，忽略符号链接和不可读目录。"""
    try:
        return sorted(e.name for e in os.scandir(path) if e.is_dir(follow_symlinks=False) and NAME.fullmatch(e.name))
    except OSError:
        return []


def _attempt_order(name):
    """尝试目录按数字自然序比较，10 排在 9 之后。"""
    return tuple((0, int(part), '') if part.isdigit() else (1, 0, part) for part in re.split(r'(\d+)', name) if part)


def _filter_composite_companions(files: list[Path]) -> tuple[list[Path], dict[Path, int]]:
    """识别 .pvd/.vtm/.pvtu 等复合主文件及其引用的子块文件，隐藏附属文件避免重复导入。"""
    composites = sorted(
        [f for f in files if f.suffix.lower() in COMPOSITE_SUFFIXES],
        key=lambda f: (_COMPOSITE_ORDER.get(f.suffix.lower(), 9), str(f)),
    )
    if not composites:
        return files, {}
    resolved_paths = {f: f.resolve() for f in files}
    resolved_set = set(resolved_paths.values())
    companions: set[Path] = set()
    companion_counts: dict[Path, int] = {}
    for entry in composites:
        resolved = resolved_paths[entry]
        if resolved in companions:
            continue
        present, _ = inspect_composite_references(resolved)
        matched = [m for m in present if m in resolved_set and m != resolved]
        if matched:
            companion_counts[resolved] = len(matched)
            companions.update(matched)
    kept = [f for f in files if resolved_paths[f] not in companions]
    return kept, companion_counts


def _job_files(job_dir):
    """每个节点只取最新一次尝试下支持的文件；自动折叠复合 VTK 索引引用的附属子文件。"""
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
                         if Path(n).suffix.lower() in UPLOAD_ALL_SUFFIXES and not (Path(root) / n).is_symlink())
    kept, _ = _filter_composite_companions(files)
    return kept


def _temporal_step_count(path: Path) -> int:
    """轻量探测 .pvd 与 .vtkhdf/.vtkh5 的多时间步数；静态数据或读取异常返回 0。"""
    suffix = path.suffix.lower()
    try:
        if suffix == '.pvd':
            from ai4e_viz.modules.visDatasets import pvd_entries
            steps = len({t for t, _ in pvd_entries(path)})
            return steps if steps > 1 else 0
        if suffix in ('.vtkhdf', '.vtkh5'):
            from ai4e_viz.readers.mesh import vtkhdf_time_steps
            steps = len(vtkhdf_time_steps(path))
            return steps if steps > 1 else 0
    except Exception:
        return 0
    return 0


def _job_rows(task_dir, project, task, version_dir, job):
    """已结束（有运行报告）的作业才进清单；按报告修改时间缓存，未变化不重复遍历。"""
    key = (str(task_dir / version_dir / job), project, task)
    with _cache_lock:
        lock = _job_locks.setdefault(key, threading.Lock())
    with lock:
        return _read_job(task_dir, project, task, version_dir, job, key)


def _read_job(task_dir, project, task, version_dir, job, key):
    """同一作业串行核对时间戳，目录复用时也按项目和任务隔离。"""
    job_dir = task_dir / version_dir / job
    try:
        stamp = (job_dir / 'run_report.json').stat().st_mtime_ns
    except OSError:
        return []
    with _cache_lock:
        hit = _cache.get(key)
    if hit and hit[0] == stamp:
        return hit[1]
    version = _version_of_dir(version_dir)
    try:
        ok = json.loads((job_dir / 'run_report.json').read_text()).get('ok')
    except (OSError, ValueError, AttributeError):
        ok = None
    status = 'succeeded' if ok is True else 'failed' if ok is False else 'unknown'
    submitted = datetime.fromtimestamp(stamp / 1e9, timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
    rows = []
    for path in _job_files(job_dir):
        fields = format_fields(path.name)
        if not fields:
            continue
        relative = path.relative_to(task_dir).as_posix()
        extra = {}
        if path.suffix.lower() in COMPOSITE_SUFFIXES:
            present, _ = inspect_composite_references(path)
            if present:
                extra['companion_count'] = len(present)
        time_steps = _temporal_step_count(path)
        if time_steps > 1:
            extra['time_steps'] = time_steps
        elif 'transient' in fields.get('categories', []):
            # 静态单帧 .vtkhdf / .vtkh5 / 单帧 .pvd 不归入三维瞬态大类
            fields = {**fields, 'categories': [c for c in fields['categories'] if c != 'transient']}
        rows.append({'artifact_id': 'jr_' + hashlib.sha256(f'{project}/{task}/{relative}'.encode()).hexdigest()[:32],
                     'project_id': project, 'task_id': task, 'version_id': version, 'job_id': job,
                     'submitted_at': submitted, 'status': status, 'name': path.name,
                     'root_id': 'runs', 'relative_path': relative, **fields, **extra})
    with _cache_lock:
        _cache[key] = (stamp, rows)
    return rows


def scan_task_jobs(task_dir, project, task, version_ids=None, job_ids=None):
    """现场读取任务目录下已结束作业的产物；传 version_ids/job_ids 时仅扫描命中目录，不触碰无关版本。"""
    task_dir = Path(task_dir)
    wanted_versions = set(version_ids) if version_ids else None
    wanted_jobs = set(job_ids) if job_ids else None
    jobs = []
    for version_dir in _dirs(task_dir):
        if wanted_versions is not None and _version_of_dir(version_dir) not in wanted_versions:
            continue
        for job in _dirs(task_dir / version_dir):
            if wanted_jobs is not None and job not in wanted_jobs:
                continue
            jobs.append((version_dir, job))

    def read(pair):
        """并发扫描独立作业，按原目录顺序合并结果。"""
        return _job_rows(task_dir, project, task, *pair)

    if len(jobs) <= 1:
        return read(jobs[0]) if jobs else []
    return [row for group in _scans.map(read, jobs) for row in group]


def _rows(context, version_ids=None, job_ids=None):
    """宿主任务目录按需读取；否则过滤可信宿主显式登记的清单。"""
    scope = context.get('scope', {})
    root = context.get('file_roots', {}).get(context.get('job_root') or '')
    if root:
        return scan_task_jobs(root['path'], scope.get('project_id'), scope.get('task_id'),
                              version_ids=version_ids, job_ids=job_ids)
    rows = context.get('job_results', [])
    if version_ids:
        wanted_versions = set(version_ids)
        rows = [row for row in rows if row.get('version_id') in wanted_versions]
    if job_ids:
        wanted_jobs = set(job_ids)
        rows = [row for row in rows if row.get('job_id') in wanted_jobs]
    return rows


def _public_row(row):
    """返回不含 root_id 的浅拷贝视图；若缓存已带格式字段则直接复用，避免热路径 deepcopy。"""
    fields = ({'suffix': row['suffix'], 'categories': list(row['categories']), 'view': row['view']}
              if 'suffix' in row and 'categories' in row and 'view' in row else format_fields(row['name']))
    if not fields:
        return None
    item = {key: row[key] for key in PUBLIC_FIELDS}
    item.update(fields)
    if row.get('companion_count'):
        item['companion_count'] = row['companion_count']
    if row.get('time_steps'):
        item['time_steps'] = row['time_steps']
    return item


def job_results(context, version_ids=None, job_ids=None):
    """返回当前项目任务的作业产物索引（可按版本/作业过滤），不返回根身份或服务器绝对路径。"""
    scope = context.get('scope', {})
    project_id, task_id = scope.get('project_id'), scope.get('task_id')
    items = []
    for row in _rows(context, version_ids=version_ids, job_ids=job_ids):
        if row.get('project_id') != project_id or row.get('task_id') != task_id:
            raise ValueError('job_result_scope_mismatch')
        item = _public_row(row)
        if item:
            if context.get("auth_mode") == "delegated":
                from .downloads import download_info
                item["files"] = download_info(context, row)
                item["action"] = "download" if item["files"] else "unavailable"
            items.append(item)
    return {'project_id': project_id, 'task_id': task_id, 'items': items}


def job_results_summary(context):
    """返回轻量任务产物摘要：只按版本和作业聚合文件总数与各大类计数，不传输文件明细。"""
    scope = context.get('scope', {})
    project_id, task_id = scope.get('project_id'), scope.get('task_id')
    versions = {}
    total_files = 0
    for row in _rows(context):
        if row.get('project_id') != project_id or row.get('task_id') != task_id:
            raise ValueError('job_result_scope_mismatch')
        categories = row.get('categories') if 'categories' in row else format_fields(row['name']).get('categories')
        if not categories:
            continue
        total_files += 1
        vid, jid = row['version_id'], row['job_id']
        v_entry = versions.setdefault(vid, {'version_id': vid, 'file_count': 0, 'category_counts': {}, '_jobs': {}})
        v_entry['file_count'] += 1
        j_entry = v_entry['_jobs'].setdefault(jid, {
            'job_id': jid, 'status': row.get('status', 'unknown'),
            'submitted_at': row.get('submitted_at'), 'file_count': 0, 'category_counts': {},
        })
        j_entry['file_count'] += 1
        for cat in categories:
            v_entry['category_counts'][cat] = v_entry['category_counts'].get(cat, 0) + 1
            j_entry['category_counts'][cat] = j_entry['category_counts'].get(cat, 0) + 1
    result_versions = []
    for vid in sorted(versions):
        v = versions[vid]
        jobs = [v['_jobs'][jid] for jid in sorted(v['_jobs'])]
        result_versions.append({
            'version_id': v['version_id'],
            'file_count': v['file_count'],
            'category_counts': v['category_counts'],
            'jobs': jobs,
        })
    return {'project_id': project_id, 'task_id': task_id, 'total_files': total_files, 'versions': result_versions}


def job_result_bindings(context, identities):
    """全批身份和范围先验证，再解析受控根；任何失败都不改变工作区。"""
    from .serverFiles import server_file_binding
    scope = context.get('scope', {})
    project_id, task_id = scope.get('project_id'), scope.get('task_id')
    listed = _rows(context)
    for row in listed:
        if row.get('project_id') != project_id or row.get('task_id') != task_id:
            raise ValueError('job_result_scope_mismatch')
    rows = {row['artifact_id']: row for row in listed}
    if len(rows) != len(listed):
        raise ValueError('duplicate_job_artifact_identity')
    if len(identities) != len(set(identities)) or not identities:
        raise ValueError('invalid_job_artifact_selection')
    selected, data_files = [], []
    for identity in identities:
        if identity not in rows:
            raise PermissionError('job_artifact_not_authorized')
        row = rows[identity]
        fields = format_fields(row['name'])
        if not fields:
            raise ValueError('unsupported_job_artifact_format')
        if fields['suffix'] in ALL_MESH_SUFFIXES:
            selected.append((row, server_file_binding(context, row['root_id'], row['relative_path'])))
        else:
            from .serverFiles import server_path
            server_path(context, row['root_id'], row['relative_path'], suffixes=DATA_SUFFIXES)
            data_files.append({'artifact_id': identity, 'root_id': row['root_id'], 'path': row['relative_path'],
                               'name': f"{row['version_id']} / {row['job_id']} / {row['name']}",
                               'file_name': row['name'], 'version_id': row['version_id'], 'job_id': row['job_id'],
                               'view': fields['view']})
    sources, bindings = [], []
    for row, binding in selected:
        for source in binding['sources']:
            block_name = (source.get('origin') or {}).get('block_name')
            display_file = f"{row['name']} · {block_name}" if block_name else row['name']
            source['name'] = f"{row['version_id']} / {row['job_id']} / {display_file}"
            source['origin'] = {
                'kind': 'job',
                'version_id': row['version_id'],
                'job_id': row['job_id'],
                'file_name': display_file,
                'relative_path': row['relative_path'],
                **({'block_name': block_name} if block_name else {}),
            }
        sources.extend(binding['sources'])
        bindings.extend(binding['bindings'])
    return {'sources': sources, 'bindings': bindings, 'data_files': data_files}


def resolve_job_download(context, file_id):
    """按现场清单反查原件，失效后不能由旧 ID 读到替换的文件。"""
    from .downloads import file_members
    scope = context['scope']
    for row in _rows(context):
        if any(row.get(k) != scope.get(k) for k in ('project_id', 'task_id')):
            raise PermissionError('job_result_scope_mismatch')
        try:
            for info, path in file_members(context, row):
                if info['file_id'] == file_id:
                    return path
        except (OSError, KeyError, ValueError):
            continue
    from .downloads import task_uploads
    for info, path in task_uploads(context):
        if info['file_id'] == file_id:
            return path
    raise FileNotFoundError('file_reference_missing')
