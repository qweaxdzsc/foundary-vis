"""可信宿主登记的作业产物索引；浏览器只提交产物身份，不提交路径。"""
from copy import deepcopy


def job_results(context):
    """返回当前项目任务的显式清单，不扫描磁盘或推断作业目录。"""
    scope = context.get('scope', {})
    items = []
    for row in context.get('job_results', []):
        if row.get('project_id') != scope.get('project_id') or row.get('task_id') != scope.get('task_id'):
            raise ValueError('job_result_scope_mismatch')
        # 物理路径仅由既有服务器文件门面解析；公开索引不包含绝对目录。
        items.append({key: deepcopy(row[key]) for key in ('artifact_id', 'project_id', 'task_id', 'version_id', 'job_id', 'submitted_at', 'status', 'name', 'relative_path')})
    return {'project_id': scope.get('project_id'), 'task_id': scope.get('task_id'), 'items': items}


def job_result_bindings(context, identities):
    """全批身份和范围先验证，再解析受控根；任何失败都不改变工作区。"""
    from .serverFiles import server_file_binding
    job_results(context)
    rows = {row['artifact_id']: row for row in context.get('job_results', [])}
    if len(rows) != len(context.get('job_results', [])):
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
