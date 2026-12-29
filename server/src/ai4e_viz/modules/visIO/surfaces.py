"""从当前用户可见的任务修订投影资产树，按需生成临时表面，不创建配置、导出记录或编辑会话。"""
from copy import deepcopy
import hashlib
import json
import multiprocessing as mp
import re
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import BoundedSemaphore

from ai4e_viz.infrastructure.process.supervisor import stop_process
from ai4e_viz.modules.dataAssets import format_fields, job_result_bindings, job_results
from ai4e_viz.modules.visSession import WorkspaceRestoreIncomplete
from ai4e_viz.modules.visTaskManage import extract_task_identity, read_latest_workspace, read_workspace_revision
from .contracts import SurfaceSelection
from .exports import _produce
from .save import read_asset

_slots = BoundedSemaphore(2)


def workspace(context, revision=None):
    """按已认证上下文定位任务，不接收外部项目或任务身份。"""
    scope = extract_task_identity(context)
    args = (scope['project_id'], scope['task_id'])
    hint = context['scope'].get('root')
    if revision is None:
        return read_latest_workspace(*args, scope_root_hint=hint)
    return read_workspace_revision(*args, revision, scope_root_hint=hint)


def asset_nodes(saved):
    """按输入关系展开数据源与所有派生节点，隐藏图层和未展示的源也能单独选取。"""
    spec = saved['spec']
    origins = saved.get('source_origins') or {}
    result = []
    for source in spec.get('sources') or []:
        origin = origins.get(source['id']) or source.get('origin') or {}
        result.append({'id': source['id'], 'name': source.get('name') or origin.get('file_name') or source['id'],
                       'kind': 'source', 'job_id': origin.get('job_id'), 'version_id': origin.get('version_id')})
    for node in spec.get('pipeline') or []:
        result.append({'id': node['id'], 'parent': node.get('input'), 'kind': node['type'],
                       'name': node.get('name') or node.get('label') or node['id']})
    return result


def _data_view(row):
    # 工作台自动保存文件名和路径，不一定保存打开视图。
    name = row.get('path') or row.get('file_name') or row.get('name') or ''
    return format_fields(name).get('view') or row.get('view')


def _data_identity(row):
    """工作区重排后仍能核对同一数据文件，不把存储路径暴露给报告端。"""
    fields = [row.get(key) for key in ('job_id', 'version_id', 'root_id', 'path', 'key')]
    return hashlib.sha256(json.dumps(fields, ensure_ascii=False).encode()).hexdigest()


def asset_listing(context, items):
    """命名配置与任务自动保存的修订并列，非三维数据使用修订内的序号定位。"""
    trees = []
    doc = workspace(context)
    if doc:
        data = [{'index': i, 'identity': _data_identity(row), 'name': row.get('file_name') or row.get('name') or '数据',
                 'view': _data_view(row), 'job_id': row.get('job_id'), 'version_id': row.get('version_id')}
                for i, row in enumerate((doc.get('workspace_ui') or {}).get('data_assets') or [])]
        trees.append({'visualization_id': 'workspace', 'revision': doc['workspace_revision'],
                      'name': '任务工作区', 'nodes': asset_nodes(doc), 'data': data})
    for item in items:
        saved = read_asset(context['scope'], item['visualization_id'], item['revision'])
        trees.append({key: item[key] for key in ('visualization_id', 'revision', 'name')} | {'nodes': asset_nodes(saved)})
    if context.get('auth_mode') == 'delegated':
        for tree in trees:
            for node in tree['nodes']:
                node['action'] = 'unavailable' if node['kind']=='source' and tree['visualization_id']=='workspace' else 'generate'
            if tree['visualization_id'] == 'workspace':
                for item in tree['data']:
                    item['action'] = 'unavailable'
                for key, info, _ in workspace_files(context, tree['revision']):
                    for member in tree['data'] + tree['nodes']:
                        if member.get('id', member.get('index')) == key:
                            member.setdefault('files', []).append(info)
                            member['action'] = 'download'
    return trees


def workspace_data(context, revision, index, job_id, version_id, kind):
    """仅按固定修订及序号从工作区恢复数据项，重新验证来源访问权限。"""
    from ai4e_viz.modules.visSession import prepare_restore_plan
    doc = workspace(context, revision)
    data = ((doc or {}).get('workspace_ui') or {}).get('data_assets') or []
    if not 0 <= index < len(data):
        raise ValueError('workspace_data_missing')
    row = data[index]
    if (row.get('job_id') and row['job_id'] != job_id or
            row.get('version_id') and row['version_id'] != version_id):
        raise PermissionError('workspace_job_mismatch')
    view = _data_view(row)
    if kind != (view if view in ('image', 'video') else 'table'):
        raise ValueError('workspace_type_mismatch')
    plan = prepare_restore_plan(context, {'workspace_ui': {'data_assets': [row]}})
    assets = plan['workspace_ui'].get('data_assets') or []
    if len(assets) != 1:
        raise PermissionError('workspace_data_unavailable')
    return assets[0]


def _selected_scene(context, selection):
    """只还原目标的依赖链，不把相邻图层、其他作业数据或失效源写入选中对象。"""
    from ai4e_viz.modules.visSession import prepare_restore_plan
    if not (selection.visualization_id and selection.revision and selection.node):
        raise ValueError('surface_selection_required')
    saved = (workspace(context, selection.revision) if selection.visualization_id == 'workspace'
             else read_asset(context['scope'], selection.visualization_id, selection.revision))
    if not saved:
        raise ValueError('surface_revision_missing')
    nodes = {n['id']: n for n in asset_nodes(saved)}
    current, chain = selection.node, set()
    while True:
        if current not in nodes or current in chain:
            raise ValueError('surface_node_missing')
        chain.add(current)
        node = nodes[current]
        if not node.get('parent'):
            break
        current = node['parent']
    if context.get('auth_mode')=='delegated' and (not node.get('job_id') or not node.get('version_id')):
        raise PermissionError('surface_job_scope_missing')
    if (node.get('job_id') and node['job_id'] != selection.job_id or
            node.get('version_id') and node['version_id'] != selection.version_id):
        raise PermissionError('surface_job_mismatch')
    spec = deepcopy(saved['spec'])
    spec['sources'] = [s for s in spec['sources'] if s['id'] == current]
    spec['pipeline'] = [n for n in spec.get('pipeline', []) if n['id'] in chain]
    layers = [layer for layer in spec['layers'] if layer['input'] == selection.node]
    layer = next((l for l in layers if l.get('visible', True)), layers[0] if layers else None)
    view = spec['views'][0]['id']
    if layer is None:
        layer = {'id': 'selected', 'input': selection.node, 'view': view}
    spec['layers'] = [{**layer, 'visible': True}]
    plan = prepare_restore_plan(context, {'spec': spec, 'source_origins': saved.get('source_origins')})
    if len(plan['bindings']) != 1 or len(plan['spec']['sources']) != 1:
        raise PermissionError('surface_source_unavailable')
    before, after = spec['sources'][0], plan['spec']['sources'][0]
    revision = (before.get('ref') or {}).get('revision')
    if re.fullmatch('[a-f0-9]{64}', str(revision)) and revision != (after.get('ref') or {}).get('revision'):
        raise ValueError('surface_source_changed')
    if before.get('data_revision') and before['data_revision'] != after.get('data_revision'):
        raise ValueError('surface_source_changed')
    return plan['bindings'], plan['spec'], layer.get('view', view)


def _resolve(context, selection):
    """直接选择作业网格时再次核验作业清单，解析只使用服务端绑定。"""
    if not selection.artifact_id:
        return _selected_scene(context, selection)
    from ai4e_viz.modules.visPhysField import default_spec
    listed = job_results(context, version_ids=[selection.version_id], job_ids=[selection.job_id])
    if not any(item['artifact_id'] == selection.artifact_id for item in listed['items']):
        raise PermissionError('surface_job_mismatch')
    bundle = job_result_bindings(context, [selection.artifact_id])
    if not bundle['sources']:
        raise ValueError('surface_mesh_required')
    return bundle['bindings'], default_spec(bundle['sources']), 0


def surface_bytes(context, selection: SurfaceSelection):
    """隔离进程沿用 VIS 表面生产器，首行清单加定长 VTP 字节，不落长期输出。"""
    with _slots, TemporaryDirectory(prefix='vis-surface-') as folder:
        bindings, spec, view = _resolve(context, selection)
        ctx = mp.get_context('spawn')
        parent, child = ctx.Pipe(duplex=False)
        process = ctx.Process(target=_produce, args=(child, bindings, spec, {'format': 'scene3d', 'view': view}, folder))
        process.start()
        child.close()
        try:
            if not parent.poll(50):
                raise ValueError('surface_timeout')
            result = parent.recv()
            if 'error' in result:
                raise ValueError('surface_generation_failed')
        finally:
            parent.close()
            stop_process(process)
        root = Path(folder)
        scene = json.loads((root / 'scene.json').read_text())
        chunks, files, total = [], [], 0
        for obj in scene['objects']:
            name = obj['file']
            if Path(name).name != name or name not in result['files']:
                raise ValueError('surface_file_missing')
            total += (root / name).stat().st_size
            if total > 128 * 1024 * 1024:
                raise ValueError('surface_size_limit')
            raw = (root / name).read_bytes()
            files.append({'name': name, 'size': len(raw), 'sha256': hashlib.sha256(raw).hexdigest()})
            chunks.append(raw)
        header = json.dumps({'scene': scene, 'files': files}, allow_nan=False).encode()
        return b''.join([header, b'\n', *chunks])

def workspace_files(context, revision):
    """逐项恢复任务引用，失效对象不影响其他文件的下载。"""
    from ai4e_viz.modules.dataAssets import file_members
    doc = workspace(context, revision)
    if not doc:
        return
    for i, row in enumerate((doc.get('workspace_ui') or {}).get('data_assets') or []):
        try:
            view = _data_view(row)
            checked = workspace_data(context, revision, i, row.get('job_id'), row.get('version_id'),
                                     view if view in ('image','video') else 'table')
            for info, path in file_members(context, checked):
                yield i, info, path
        except (ValueError, KeyError, OSError, WorkspaceRestoreIncomplete):
            continue
    from ai4e_viz.modules.visSession import prepare_restore_plan
    from ai4e_viz.modules.dataAssets import UPLOAD_ROOT_ID
    for source in doc['spec'].get('sources', []):
        sid = source['id']
        origin = (doc.get('source_origins') or {}).get(sid) or source.get('origin') or {}
        try:
            # 对固定修订先做来源、任务和数据版本校验，不能把旧文件替换成当前同名文件。
            plan = prepare_restore_plan(context, {'spec': {'sources':[source]},
                                                  'source_origins':{sid:origin}})
            if len(plan['bindings']) != 1 or plan['restore_warnings']:
                continue
            if origin.get('kind') == 'job':
                row = {**origin, 'root_id':context.get('job_root') or 'runs'}
            elif origin.get('kind') == 'upload':
                row = {'root_id':UPLOAD_ROOT_ID,'path':origin.get('artifact_id') or origin.get('oss_key')}
                if not row['path']:
                    continue
            else:
                continue
            for info, path in file_members(context, row):
                yield sid, info, path
        except (ValueError, KeyError, OSError, WorkspaceRestoreIncomplete):
            continue


def selected_export(runtime, context, asset_id, payload):
    """仅导出指定对象，依赖链和数据版本与报告表面读取保持一致。"""
    from .internal import _workspace_record
    options = payload['options']
    revision = payload.get('revision')
    if (not payload.get('request_id') or type(revision) is not int or revision < 1
            or not all(isinstance(options.get(k),str) and options[k] for k in ('node','job_id','version_id'))):
        raise ValueError('invalid_surface_export')
    if not re.fullmatch(r'[a-zA-Z0-9_-]{1,128}', asset_id) or any(
            len(options[key]) > size for key, size in [('node',1024),('job_id',256),('version_id',256)]):
        raise ValueError('invalid_surface_export')
    selection = SurfaceSelection(context_id=payload['context_id'], visualization_id=asset_id,
                                 revision=revision, node=options.get('node'),
                                 job_id=options.get('job_id'), version_id=options.get('version_id'))
    bindings, spec, view = _selected_scene(context, selection)
    saved = (workspace(context, revision) if asset_id == 'workspace'
             else read_asset(context['scope'], asset_id, revision))
    if asset_id == 'workspace':
        saved = _workspace_record(saved['project_id'], saved['task_id'], saved)
    return runtime.exports.create({**context, 'bindings':bindings}, asset_id, revision,
                                  {'format':'vtp', 'view':view, 'node':selection.node},
                                  saved_override={**saved, 'spec':spec}, request_id=payload.get('request_id'))
