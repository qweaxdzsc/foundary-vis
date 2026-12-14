"""三维工作台的固定来源校验与配置提交用例。"""

def save_scoped(context: dict, body: dict) -> dict:
    """校验固定数据绑定后提交轻量配置，Router 不编排持久化事务。"""
    from ai4e_viz.modules.dataAssets import resolve_external
    from .save import save_asset
    for source in body['spec']['sources']:
        resolve_external(source, context['bindings'])
    actor = context.get('user_id') or context.get('username')
    return save_asset(context['scope'], body['spec'], name=body['name'], visualization_id=body.get('visualization_id'), expected_revision=body.get('expected_revision', 0), request_id=body.get('request_id'), actor_id=actor)



def list_configurations_with_exports(scope: dict) -> list[dict]:
    """仅在请求输出目录时附加同一授权范围内当前修订的成功成品摘要。"""
    from .assetRepository import list_assets
    from .exportRepository import list_exports
    from .internal import export_summary
    return [
        {**item, 'exports': export_summary(list_exports(scope, item['visualization_id'], revision=item['revision']))}
        for item in list_assets(scope)
    ]
