"""任务目录导出记录；成功文件与配置摘要分开保存，兼容旧个人目录只读回落。"""
from ai4e_viz.infrastructure.storage.atomic import contained, identity, write_json, read_json
from .assetRepository import asset_root, asset_root_for_read, get_asset, readable_roots, scope_root


def export_root(scope, asset_id, export_id, *, for_read: bool = False):
    """解析资产内受控输出位置；读取时支持从历史个人目录回落。"""
    eid = identity(export_id)
    if for_read and asset_id != 'workspace':
        aid = identity(asset_id)
        for root in readable_roots(scope):
            cand = contained(contained(root, aid), 'exports/' + eid)
            if (cand / 'manifest.json').is_file():
                return cand
        return contained(asset_root_for_read(scope, asset_id), 'exports/' + eid)
    return contained(asset_root(scope, asset_id), 'exports/' + eid)


def put_export(scope, asset_id, record):
    """原子发布导出状态，不修改 asset.json。"""
    scope_root(scope, write=True)
    if asset_id == 'workspace':
        record = {**record, 'project_id': scope['project_id'], 'task_id': scope['task_id']}
    write_json(contained(export_root(scope, asset_id, record['export_id']), 'manifest.json'), record)


def get_export(scope, asset_id, export_id):
    """先核验资产所属项目任务，再按明确导出身份读取状态。"""
    # 不同上下文可共享底层存储卷，物理路径相同不代表拥有其他任务的导出权限。
    if asset_id == 'workspace':
        doc = read_json(contained(export_root(scope, asset_id, export_id), 'manifest.json'))
        if any(not scope.get(k) or doc.get(k) != scope[k] for k in ('project_id','task_id')):
            raise PermissionError('workspace_export_scope_mismatch')
        return doc
    get_asset(scope, asset_id)
    return read_json(contained(export_root(scope, asset_id, export_id, for_read=True), 'manifest.json'))


def list_exports(scope, asset_id, *, revision: int | None = None, verify_asset: bool = True) -> list[dict]:
    """列出指定可视化资产（或任务工作区）的全部已记录导出清单。"""
    if verify_asset:
        get_asset(scope, asset_id)
    aid = identity(asset_id)
    merged: dict[str, dict] = {}
    for root in readable_roots(scope):
        exp_dir = contained(root, aid) / 'exports'
        if not exp_dir.is_dir():
            continue
        for folder in sorted(exp_dir.iterdir()):
            manifest_file = folder / 'manifest.json'
            if folder.name.startswith('.') or not folder.is_dir() or not manifest_file.is_file():
                continue
            try:
                rec = read_json(manifest_file)
            except (OSError, ValueError):
                continue
            if not isinstance(rec, dict) or not rec.get('export_id'):
                continue
            if revision is not None and rec.get('revision') != revision:
                continue
            eid = str(rec['export_id'])
            if eid not in merged:
                merged[eid] = rec
    return list(merged.values())
