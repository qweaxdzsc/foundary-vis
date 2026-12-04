#!/usr/bin/env python3
"""按 AWF_RUNS_ROOT 布局 <project_id>/<task_id>/<version>-r<revision>/<job> 生成 VIS 任务目录策略和作业结果索引。

作业结果索引只收已结束作业（有 run_report.json）各节点最新一次尝试下的可视化文件；
状态和提交时间由 Studio 以 Control 为准，这里只给出占位值。结果按作业目录与报告修改时间缓存，
未变化的作业不重新遍历 OSS。
"""
import hashlib, json, os, re, sys, tempfile
from datetime import datetime, timezone
HOST = os.getenv('VIS_RUNS_HOST', '/mnt/oss-airflow/staging/ai4e/workflow/runs/id')   # allow_other 挂载，容器用户 10001 可读
CONTAINER = os.getenv('VIS_RUNS_CONTAINER', '/mnt/oss/staging/ai4e/workflow/runs/id')  # 容器内只读挂载点
OUT = os.getenv('VIS_POLICY_OUT', '/opt/AI4E/dojo-vis/config/access/access-policy.json')
CACHE = os.path.join(os.path.dirname(OUT), '.job-results-cache.json')
NAME = re.compile(r'[A-Za-z0-9][A-Za-z0-9._-]*')
VERSION_DIR = re.compile(r'(?P<version>.+)-r(?P<revision>[0-9A-Za-z]+)')
# 与 serverFiles.MESH_SUFFIXES 一致：只索引工作台能打开的文件。
MESH_SUFFIXES = ('.vtk', '.vtu', '.vtp', '.vti', '.vts', '.vtr', '.vtkhdf', '.vtkh5', '.vtm', '.pvd')


def dirs(path):
    """仅列出合法的真实目录，忽略符号链接。"""
    return sorted(e.name for e in os.scandir(path) if e.is_dir(follow_symlinks=False) and NAME.fullmatch(e.name))


def latest_attempts(job_dir):
    """每个节点只取最新一次尝试，重试留下的旧结果不进索引。"""
    outputs = os.path.join(job_dir, 'outputs')
    if not os.path.isdir(outputs):
        return []
    found = []
    for node in dirs(outputs):
        attempts = os.path.join(outputs, node, 'attempts')
        if os.path.isdir(attempts) and (names := dirs(attempts)):
            found.append(os.path.join(attempts, max(names, key=lambda name: tuple(int(part) if part.isdigit() else part for part in re.split(r'(\d+)', name)))))
    return found


def job_files(job_dir):
    """只列最新尝试的可视化文件，不把符号链接当成产物。"""
    files = []
    for attempt in latest_attempts(job_dir):
        for root, subdirs, names in os.walk(attempt, followlinks=False):
            subdirs.sort()
            files.extend(os.path.join(root, n) for n in sorted(names) if n.lower().endswith(MESH_SUFFIXES) and not os.path.islink(os.path.join(root, n)))
    return files


def job_rows(project, task, version_dir, job, cache):
    """一个已结束作业的索引行；artifact_id 由任务内相对路径摘要得出，重复生成保持不变。"""
    task_dir = os.path.join(HOST, project, task)
    job_dir = os.path.join(task_dir, version_dir, job)
    report = os.path.join(job_dir, 'run_report.json')
    try:
        stamp = os.stat(report).st_mtime_ns
    except FileNotFoundError:
        return []   # 未结束的作业不索引，结束后下一轮自动出现
    key = f'{project}/{task}/{version_dir}/{job}'
    if (hit := cache.get(key)) and hit['stamp'] == stamp:
        return hit['rows']
    matched = VERSION_DIR.fullmatch(version_dir)
    version = matched['version'] if matched else version_dir
    try:
        ok = json.load(open(report)).get('ok')
    except (OSError, ValueError):
        ok = None
    status = 'succeeded' if ok is True else 'failed' if ok is False else 'unknown'
    submitted = datetime.fromtimestamp(stamp / 1e9, timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
    rows = []
    for path in job_files(job_dir):
        relative = os.path.relpath(path, task_dir).replace(os.sep, '/')
        rows.append({'artifact_id': 'jr_' + hashlib.sha256(f'{project}/{task}/{relative}'.encode()).hexdigest()[:32],
                     'project_id': project, 'task_id': task, 'version_id': version, 'job_id': job,
                     'submitted_at': submitted, 'status': status, 'name': os.path.basename(path),
                     'root_id': 'runs', 'relative_path': relative})
    cache[key] = {'stamp': stamp, 'rows': rows}
    return rows


try:
    cache = json.load(open(CACHE))
except (OSError, ValueError):
    cache = {}
fresh = {}
rows = []
for project in dirs(HOST):
    for task in dirs(os.path.join(HOST, project)):
        results = []
        for version_dir in dirs(os.path.join(HOST, project, task)):
            for job in dirs(os.path.join(HOST, project, task, version_dir)):
                results.extend(job_rows(project, task, version_dir, job, cache))
                key = f'{project}/{task}/{version_dir}/{job}'
                if key in cache:
                    fresh[key] = cache[key]
        rows.append({'project_id': project, 'task_id': task, 'job_results': results,
                     'file_roots': {'runs': {'name': '作业结果', 'path': f'{CONTAINER}/{project}/{task}'}}})


def write(path, text, mode):
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), prefix='.policy-')
    with os.fdopen(fd, 'w') as f: f.write(text)
    os.chmod(tmp, mode); os.replace(tmp, path)


write(CACHE, json.dumps(fresh, ensure_ascii=False) + '\n', 0o600)
data = json.dumps({'tasks': rows}, ensure_ascii=False, indent=1) + '\n'
try:
    if open(OUT).read() == data: sys.exit(0)
except FileNotFoundError:
    pass
write(OUT, data, 0o644)
print(f"{len(rows)} tasks, {sum(len(r['job_results']) for r in rows)} job results")
