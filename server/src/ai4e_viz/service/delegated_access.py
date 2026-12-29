"""将已存在的 VIS HTTP 接口映射到委托动作，不开放内部通道、渲染连接或 WS。"""
import os
import re

from starlette.datastructures import QueryParams

from ai4e_viz.modules.dataAssets import AccessDenied
from ai4e_viz.modules.dataAssets.delegation import Denied, Grant, bearer

# 与 Control 白名单逐条匹配。未登记的入口没有委托权限。
_SESSION = r'phys/sessions/[^/]+'
_EXPORT = r'visualizations/[^/]+/exports'
_ROUTES = (
    ('POST','V01','read','access-contexts'),
    ('GET','V09','read',r'contexts/[^/]+'),
    ('GET','V13','read','job-results'),
    ('GET','V14','read','job-results/summary'),
    ('POST','V16','edit','phys/sessions'),
    ('DELETE','V17','edit',_SESSION),
    ('GET','V18','read',_SESSION),
    ('POST','V20','edit',_SESSION+'/commands/batch'),
    ('POST','V23','edit',_SESSION+'/heartbeat'),
    ('POST','V24','edit',_SESSION+'/job-imports'),
    ('GET','V25','read',_SESSION+r'/job-imports/[^/]+'),
    ('POST','V26','read',_SESSION+'/queries'),
    ('POST','V27','render',_SESSION+'/render'),
    ('POST','V31','edit',_SESSION+'/workspace/lock'),
    ('POST','V32','edit',_SESSION+'/workspace/release'),
    ('POST','V34','edit',_SESSION+'/workspace/save'),
    ('GET','V39','download','server-files/media'),
    ('GET','V41','read','server-files/preview'),
    ('GET','V43','read','task-workspace'),
    ('GET','V44','read','task-workspace/data'),
    ('POST','V45','read','task-workspace/surface'),
    ('GET','V46','read','visualizations'),
    ('POST','V47','edit','visualizations'),
    ('GET','V48','read',r'visualizations/[^/]+'),
    ('POST','V49','export',_EXPORT),
    ('GET','V50','read',_EXPORT+r'/[^/]+'),
    ('GET','V52','download',_EXPORT+r'/[^/]+/files/[^/]+'),
    ('GET','V56','read',r'task-workspace/operations/[^/]+'),
    ('GET','V57','download',r'task-workspace/files/[^/]+'),
)
SELECTORS = {'job_id', 'version_id', 'node_id', 'node', 'artifact_id', 'index', 'object_id', 'revision', 'workspace_revision',
             'visualization_id', 'source_id', 'root_id', 'path', 'field', 'action', 'directory',
             'context_id', 'read_only', 'strict_restore', 'restore_task_workspace', 'request_id', 'expected_workspace_revision', 'artifact_ids', 'export_id', 'asset_id', 'ref', 'member', 'kind'}


def delegated_headers(scope, path, headers):
    """从实际路径、请求方法及对象选择器构造核验信息，禁止令牌自报权限。"""
    try:
        token = bearer(headers, 'AI4E_VIS', os.getenv('AI4E_VIS_PUBLIC_ORIGIN', '').rstrip('/'))
    except Denied as exc:
        raise AccessDenied(exc.status, 'vis_delegation_rejected') from None
    method = scope.get('method')
    route, action = next(((r, a) for m, r, a, pattern in _ROUTES
                          if method == m and re.fullmatch(pattern, path.removeprefix('/api/'))),
                         (None, None))
    if not action or scope['type'] != 'http':
        raise AccessDenied(403, 'vis_delegation_forbidden')
    query = QueryParams(scope.get('query_string', b''))
    body = scope.get('state', {}).get('vis_selectors', {})
    operation = None
    if route == 'V16' and body.get('read_only') is True:
        action = 'read'
    if route == 'V17' and query.get('read_only') == 'true':
        action = 'read'
    if route == 'V44' and query.get('kind') in ('image', 'video'):
        action = 'download'
    if route == 'V31':
        operation = body.get('action')
        if operation not in ('acquire', 'renew'):
            raise AccessDenied(403, 'delegated_takeover_forbidden')
    if route == 'V20' and any(cmd.get('operation') in ('object_delete','source_remove')
                              for cmd in body.get('commands', [])):
        raise AccessDenied(403, 'confirmation_required')
    resource = {**body, 'endpoint': route, 'operation': operation}
    return {'grant': Grant('vis', token, 'vis.' + action, resource)}
