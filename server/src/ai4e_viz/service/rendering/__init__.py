"""把统一场景接到受控的逐视口 VTK/WSLink 协议。"""

from .runtime import RenderRuntime

__all__ = ['RenderRuntime']


def protocol_capabilities():
    """生成渲染契约快照的唯一声明源，与实际适配保持同仓测试。"""
    return {
        'protocol_version': '1', 'transport': 'wslink-msgpack-chunked',
        'view_identity': 'session-scoped-render-window', 'render_modes': ['local', 'remote'],
        'connection_fields': ['view_id', 'mode', 'render_window_id', 'ws_url', 'secret', 'protocol_version', 'revision'],
        'geometry': {'state': 'viewport.geometry.view.get.state', 'array': 'viewport.geometry.array.get',
                     'subscribe': 'viewport.geometry.view.observer.add', 'unsubscribe': 'viewport.geometry.view.observer.remove',
                     'topic': 'viewport.geometry.view.subscription'},
        'image': {'subscribe': 'viewport.image.push.observer.add', 'unsubscribe': 'viewport.image.push.observer.remove',
                  'push': 'viewport.image.push', 'topic': 'viewport.image.push.subscription', 'format': 'jpeg'},
        'camera': {'update': 'viewport.camera.update', 'reset': 'viewport.camera.reset', 'mouse': 'viewport.mouse.interaction',
                   'pose': 'viewport.camera.pose', 'topic': 'viewport.camera.subscription'},
        'axes': 'viewport.axes.orientation.visibility.update',
        'remote_only': ['surface_lic', 'shadows'],
        'invalid_view': 'reject-no-active-fallback',
    }
