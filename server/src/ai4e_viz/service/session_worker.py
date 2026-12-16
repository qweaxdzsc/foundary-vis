"""无完整UI的工作进程：VTK、业务命令和WSLink共用主事件循环。"""

import asyncio
from contextlib import suppress
from pathlib import Path


def _worker_name(name):
    """Linux 运维可区分未绑定的空白进程和必须保护的用户会话。"""
    with suppress(OSError):
        Path('/proc/self/comm').write_text(name, encoding='ascii')


def prepare(connection) -> None:
    """只加载依赖。收到一次已授权的启动参数后永久归该会话，不复用用户进程。"""
    try:
        from trame.app import get_server  # noqa: F401
        from ai4e_viz.modules.visPhysField import Scene  # noqa: F401
        from .rendering import RenderRuntime  # noqa: F401

        # 空白进程由父端计时或关闭管道回收，只能被分配一次。
        _worker_name('vis-standby')
        arguments = connection.recv()
        _worker_name('vis-session')
        run(connection, *arguments)
    except (EOFError, OSError):
        pass
    finally:
        connection.close()


def run(connection, bindings: list, spec: dict, port: int, secret: str) -> None:
    """启动统一业务和渲染协议；初始化失败通过IPC明确返回。"""
    scene = rendering = None
    try:
        from trame.app import get_server
        from ai4e_viz.modules.visPhysField import Scene, install_local_serializers
        from ai4e_viz.modules.visPhysField.workbench import WorkbenchSession
        from .rendering import RenderRuntime

        install_local_serializers()
        scene = Scene(bindings, spec)
        session = WorkbenchSession(scene)
        server = get_server(client_type='vue2')
        server.cli.set_defaults(authKey=secret)
        rendering = RenderRuntime(server, session)
        session.render_connections = rendering.connection

        async def service():
            """可读管道立即唤醒同一事件循环。无 add_reader 的平台沿用定时轮询。"""
            loop = asyncio.get_running_loop()
            wake = asyncio.Event()
            try:
                loop.add_reader(connection.fileno(), wake.set)
            except (NotImplementedError, OSError, ValueError):
                return await handle(None)
            try:
                await handle(wake)
            finally:
                loop.remove_reader(connection.fileno())

        async def handle(wake):
            """IPC和播放逐次执行，所有VTK访问保持同一线程。"""
            while True:
                if connection.poll():
                    request = connection.recv()
                    try:
                        before = (session.scene_revision, session.presentation_revision)
                        result = session.execute(request['body'])
                        operation = request['body'].get('command', request['body']).get('operation')
                        # 仅科学修订或渲染呈现修订变化时同步三维窗口；ui_revision（布局/数据窗）和 render_image 抓帧不触发三维重绘。
                        if before != (session.scene_revision, session.presentation_revision) or operation == 'temporal':
                            rendering.sync()
                            rendering.publish()
                        response = {'request_id': request['request_id'], 'result': result}
                    except Exception as exc:  # noqa: BLE001 - 进程边界必须返回可见错误。
                        response = {'request_id': request['request_id'], 'error': str(exc)}
                    connection.send(response)
                if session.tick():
                    rendering.sync()
                    rendering.publish()
                if wake is None:
                    await asyncio.sleep(.02)
                else:
                    wake.clear()
                    if not connection.poll():
                        with suppress(TimeoutError):
                            async with asyncio.timeout(.02):
                                await wake.wait()
                    else:
                        await asyncio.sleep(0)

        @server.controller.add('on_server_ready')
        def ready(**kwargs):
            """真实协议就绪后发布会话，页面不再参与业务初始化。"""
            connection.send({'state': session.state()})
            asyncio.create_task(service())

        server.start(host='127.0.0.1', port=port, open_browser=False, show_connection_info=False, timeout=0)
    except Exception as exc:  # noqa: BLE001 - 初始化错误须回传监督器。
        connection.send({'error': str(exc)})
    finally:
        if rendering:
            rendering.close()
        if scene:
            scene.close()
        connection.close()
