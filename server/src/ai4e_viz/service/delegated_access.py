"""将已存在的 VIS HTTP 接口映射到委托动作，不开放内部通道、渲染连接或 WS。"""
import os
import re

from starlette.datastructures import QueryParams

from ai4e_viz.modules.dataAssets import AccessDenied
from ai4e_viz.modules.dataAssets.delegation import Denied, Grant, bearer

_ROUTES = (
    ('GET', 'read', r'capabilities|formats|examples|task-workspace|phys/sessions|contexts/[^/]+|artifacts|job-results(?:/summary)?'),
    ('GET', 'read', r'server-files(?:/(?:preview|media|media-meta|tensor|locate))?|task-workspace/data'),
    ('GET', 'read', r'visualizations(?:/[^/]+(?:/exports/[^/]+)?)?|phys/sessions/[^/]+(?:/job-imports/[^/]+)?'),
    ('GET', 'download', r'visualizations/[^/]+/exports/[^/]+/files/[^/]+'),
    ('POST', 'read', r'access-contexts|task-workspace/surface|phys/sessions/[^/]+/queries'),
    ('POST', 'render', r'phys/sessions/[^/]+/render'),
    ('POST', 'edit', r'artifacts|visualizations|phys/sessions|phys/sessions/[^/]+/(?:commands(?:/batch)?|heartbeat|sources|files|examples|job-imports|workspace/(?:lock|release|save|restore))'),
    ('PUT', 'edit', r'phys/sessions/[^/]+/workspace-ui'),
    ('POST', 'export', r'visualizations/[^/]+/(?:exports(?:/[^/]+/cancel)?|recordings)'),
    ('DELETE', 'edit', r'phys/sessions/[^/]+|access-contexts/[^/]+'),
)
SELECTORS = {'job_id', 'version_id', 'node_id', 'node', 'artifact_id', 'index', 'object_id', 'revision', 'workspace_revision',
             'visualization_id', 'source_id', 'root_id', 'path', 'field', 'action', 'directory',
             'context_id', 'read_only', 'expected_workspace_revision', 'artifact_ids', 'export_id', 'asset_id', 'ref', 'member', 'kind'}


def delegated_headers(scope, path, headers):
    """从实际路径、请求方法及对象选择器构造核验信息，禁止令牌自报权限。"""
    try:
        token = bearer(headers, 'AI4E_VIS', os.getenv('AI4E_VIS_PUBLIC_ORIGIN', '').rstrip('/'))
    except Denied as exc:
        raise AccessDenied(exc.status, 'vis_delegation_rejected') from None
    method = scope.get('method')
    action = next((a for m, a, pattern in _ROUTES
                   if method == m and re.fullmatch(pattern, path.removeprefix('/api/'))), None)
    if not action or scope['type'] != 'http':
        raise AccessDenied(403, 'vis_delegation_forbidden')
    query = QueryParams(scope.get('query_string', b''))
    body = scope.get('state', {}).get('vis_selectors', {})
    if path == '/api/phys/sessions' and method == 'POST' and body.get('read_only') is True:
        action = 'read'
    if method == 'DELETE' and path.startswith('/api/phys/sessions/') and query.get('read_only') == 'true':
        action = 'read'
    if path.endswith('/workspace/lock') and body.get('action') == 'takeover':
        action = 'takeover'
    resource = {'method': method, 'path': path, 'body': body,
                'query': {key: query[key] for key in SELECTORS if key in query}}
    return {'grant': Grant('vis', token, 'vis.' + action, resource)}
