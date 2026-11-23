"""三维工作台的固定来源校验与配置提交用例。"""

def save_scoped(context: dict, body: dict) -> dict:
    """校验固定数据绑定后提交轻量配置，Router 不编排持久化事务。"""
    from ai4e_viz.modules.dataAssets import resolve_external
    from .save import save_asset
    for source in body['spec']['sources']:
        resolve_external(source, context['bindings'])
    return save_asset(context['scope'], body['spec'], name=body['name'], visualization_id=body.get('visualization_id'), expected_revision=body.get('expected_revision', 0), request_id=body.get('request_id'))

