"""逐业务视图渲染窗口，共享科学数据和相机，独占各自OpenGL显示资源。"""

import vtk
from wslink import register as export_rpc
from trame_vtk.modules.vtk.protocols import (
    vtkWebLocalRendering, vtkWebMouseHandler, vtkWebPublishImageDelivery, vtkWebViewPort,
)
from ai4e_viz.modules.visEngine import enable_shadows, sync_shadow_camera_aspect


class RenderRuntime:
    """一个会话拥有一个科学场景和多个可独立订阅的协议窗口。"""

    def __init__(self, server, workbench):
        """注册完整标准协议，禁止回落到任意 active view。"""
        from vtkmodules.vtkWebCore import vtkWebApplication
        self.server, self.workbench = server, workbench
        self.scene = workbench.scene
        workbench.view_renderer = self.renderer_for_view
        workbench.render_capture = self.capture_png
        self.app = vtkWebApplication()
        self.app.SetImageEncoding(0)
        self.views = {}
        self.retired_window_ids = set()
        self.protocol = None
        self.protocol_parts = []
        self.last_camera_poses = {}
        self.sync()
        server.add_protocol_to_configure(self.configure)

    def renderer_for_view(self, identity):
        """向业务拾取用例注入当前视图显示renderer，不暴露协议依赖。"""
        return self.views[identity]['renderer']

    def window_id(self, window):
        """返回仅此会话对象表中的窗口身份。"""
        return str(self.app.GetObjectIdMap().GetGlobalId(window))

    @staticmethod
    def copy_renderer(source, target, viewport, layer_settings=None):
        """共享网格及显示语义，mapper/actor/FBO各窗口独占，防止跨EGL资源失效。"""
        from ai4e_viz.modules.visPhysField.rendering import corner_text_actor, arrange_legends, copy_display_mapper
        sync_shadow_camera_aspect(target, enabled=False)
        previous = getattr(target, '_vis_display_props', {})
        current = {}
        target.RemoveAllViewProps()
        target.SetActiveCamera(source.GetActiveCamera())
        target.SetViewport(viewport)
        props = source.GetViewProps()
        props.InitTraversal()
        for _ in range(props.GetNumberOfItems()):
            actor = props.GetNextProp()
            if hasattr(actor, '_vis_corner_text'):
                # 屏幕角注必须先按实际协议窗口重排，不能沿源布局的像素坐标浅拷贝。
                target.AddViewProp(corner_text_actor(actor._vis_corner_text, target))
                continue
            if isinstance(actor, vtk.vtkActor) and actor.GetMapper() is not None:
                original = actor
                key = original.GetAddressAsString('')
                actor = previous.get(key)
                mapper = actor.GetMapper() if actor is not None else None
                if actor is None:
                    actor = original.NewInstance()
                actor.ShallowCopy(original)
                # ShallowCopy也会交接源actor的渲染键与OpenGL材质；这些不能跨上下文。
                actor.SetPropertyKeys(None)
                material = original.GetProperty().NewInstance()
                material.DeepCopy(original.GetProperty())
                actor.SetProperty(material)
                shader = original.GetShaderProperty().NewInstance()
                shader.DeepCopy(original.GetShaderProperty())
                actor.SetShaderProperty(shader)
                if mapper is None or mapper.GetClassName() != original.GetMapper().GetClassName():
                    mapper = original.GetMapper().NewInstance()
                mapper.ShallowCopy(original.GetMapper())
                # 只建立新的GPU mapper，仍使用权威场景已经算好的同一完整网格。
                mapper.SetInputDataObject(original.GetMapper().GetInputDataObject(0, 0))
                copy_display_mapper(mapper, original.GetMapper(), (layer_settings or {}).get(key))
                actor.SetMapper(mapper)
                actor._vis_source_actor = original
                if hasattr(actor, 'SetCamera'):
                    actor.SetCamera(target.GetActiveCamera())
                current[key] = actor
            target.AddViewProp(actor)
        window = target.GetRenderWindow()
        if window is not None:
            window.MakeCurrent()
            for key, actor in previous.items():
                if key not in current:
                    actor.ReleaseGraphicsResources(window)
        target._vis_display_props = current
        arrange_legends(target)
        target.SetBackground(source.GetBackground())
        target.SetLayer(source.GetLayer())
        target.SetInteractive(source.GetInteractive())
        target.SetPreserveColorBuffer(source.GetPreserveColorBuffer())
        target.SetPreserveDepthBuffer(source.GetPreserveDepthBuffer())
        target.SetDraw(source.GetDraw())
        if target.GetPass() is not None and window is not None:
            target.GetPass().ReleaseGraphicsResources(window)
        # 每个协议窗口拥有独立OpenGL上下文，不能共享baker的FBO和纹理对象。
        if source.GetPass() is not None:
            enable_shadows(target)
        else:
            target.SetPass(None)
        target.SetAutomaticLightCreation(source.GetAutomaticLightCreation())
        target.RemoveAllLights()
        lights = source.GetLights()
        lights.InitTraversal()
        for _ in range(lights.GetNumberOfItems()):
            target.AddLight(lights.GetNextItem())
        sync_shadow_camera_aspect(target)

    def sync(self):
        """每次成功业务操作后同步显示引用，不复制科学网格或执行过滤。"""
        ids = {v['id'] for v in self.scene.spec['views'] if v.get('type', 'render') == 'render'}
        for identity in set(self.views) - ids:
            entry = self.views[identity]
            self.drop_view_subscriptions(entry['window'])
            self.views.pop(identity)
            self.release_view(entry)
            self.app.GetObjectIdMap().FreeObject(entry['window'])
            entry['window'].Finalize()
        for index, view in enumerate(self.scene.spec['views']):
            if view['id'] not in ids:
                continue
            entry = self.views.get(view['id'])
            if entry is None:
                window = vtk.vtkRenderWindow()
                window.SetOffScreenRendering(1)
                window.SetSize(640, 480)
                window.SetMultiSamples(0)
                window.SetNumberOfLayers(3)
                interactor = vtk.vtkRenderWindowInteractor()
                interactor.SetRenderWindow(window)
                interactor.SetInteractorStyle(vtk.vtkInteractorStyleTrackballCamera())
                interactor.Initialize()
                renderer = vtk.vtkRenderer()
                window.AddRenderer(renderer)
                entry = self.views[view['id']] = {'window': window, 'renderer': renderer, 'interactor': interactor, 'overlays': [], 'mode': self.scene.spec.get('renderer', 'local')}
                self.retired_window_ids.discard(self.window_id(window))
            source = self.scene.renderers[index]
            layers = {self.scene.actors[layer['id']].GetAddressAsString(''): layer
                      for layer in self.scene.spec['layers'] if layer['id'] in self.scene.actors}
            self.copy_renderer(source, entry['renderer'], (0, 0, 1, 1), layers)
            for overlay in entry['overlays']:
                overlay.ReleaseGraphicsResources(entry['window'])
                entry['window'].RemoveRenderer(overlay)
            entry['overlays'] = []
            # 注记和方向轴仍使用同一相机/actor；只转换显示viewport，原布局不变。
            x0, y0, x1, y1 = source.GetViewport()
            for overlay in self.scene.decorations:
                a, b, c, d = overlay.GetViewport()
                if a < x0 - 1e-8 or b < y0 - 1e-8 or c > x1 + 1e-8 or d > y1 + 1e-8:
                    continue
                clone = vtk.vtkRenderer()
                viewport = ((a-x0)/(x1-x0), (b-y0)/(y1-y0), (c-x0)/(x1-x0), (d-y0)/(y1-y0))
                entry['window'].AddRenderer(clone)
                self.copy_renderer(overlay, clone, viewport)
                entry['overlays'].append(clone)
            self.app.InvalidateCache(entry['window'])

    def drop_view_subscriptions(self, window):
        """窗口回收前撤掉全部协议回调，迟到动画不能继续访问已释放对象。"""
        identity = self.window_id(window)
        # 只记本会话实际回收过的协议窗口，供迟到的取消订阅做幂等确认。
        # 记录不参与get_view解析，不能授权读回或交互已释放窗口。
        self.retired_window_ids.add(identity)
        for part in self.protocol_parts:
            tracked = getattr(part,'tracking_views',{})
            for key in list(tracked):
                if str(key) == identity:
                    for tag in tracked.pop(key).get('tags',[]):
                        self.app.RemoveObserver(tag)
            for name in ('last_stale_time','stale_handler_count'):
                getattr(part,name,{}).pop(identity,None)
            if hasattr(part,'views_in_animations'):
                part.views_in_animations = [key for key in part.views_in_animations if str(key) != identity]

    @staticmethod
    def release_view(entry):
        """在所属上下文仍有效时释放窗口GPU对象及相机观察器。"""
        window = entry['window']; window.MakeCurrent()
        for renderer in [entry['renderer'], *entry['overlays']]:
            sync_shadow_camera_aspect(renderer, enabled=False)
            renderer.ReleaseGraphicsResources(window)
            renderer._vis_display_props = {}
        # VTK9.7 WebApplication的ImageCache析构不会撤window的AnyEvent裸指针回调。
        # 窗口回收必须先断开这些本实例回调，不能让后续DeleteEvent写已释放缓存。
        window.RemoveAllObservers()
        entry['interactor'].RemoveAllObservers()
        entry['interactor'].SetRenderWindow(None)

    def connection(self, body):
        """只为合法业务视图返回其协议窗口和模式能力。"""
        identity, mode = body['view_id'], body['mode']
        if identity not in self.views:
            raise ValueError('render_view_missing')
        if mode not in ('local', 'remote'):
            raise ValueError('invalid_renderer')
        view = next(v for v in self.scene.spec['views'] if v['id'] == identity)
        layers = [l for l in self.scene.spec['layers'] if l['view'] == identity and l.get('visible', True)]
        if mode == 'local' and (view.get('shadows') or any(l.get('style', {}).get('mode') == 'surface_lic' for l in layers)):
            raise ValueError('view_requires_remote_renderer')
        if view.get('renderer', self.scene.spec.get('renderer', 'local')) != mode:
            self.workbench.execute({'operation': 'view_update', 'view': identity, 'settings': {'renderer': mode}})
        self.views[identity]['mode'] = mode
        return {'view_id': identity, 'mode': mode,
                'render_window_id': self.window_id(self.views[identity]['window']), 'protocol_version': '1'}

    def publish(self):
        """通知已订阅的几何和图像客户端，协议在同一事件循环运行。"""
        if self.protocol is not None:
            self.app.InvokeEvent('UpdateEvent')

    def camera_changed(self, identity, origin=''):
        """推送完整相机姿态及关联远程图像；不广播/重建整份科学几何。"""
        from ai4e_viz.modules.visPhysField import camera_spec
        entry = self.views[identity]
        camera = entry['renderer'].GetActiveCamera()
        affected = [key for key, value in self.views.items() if value['renderer'].GetActiveCamera() is camera]
        if len(affected) < 2 or self.protocol is None:
            return
        pose = camera_spec(camera)
        if self.last_camera_poses.get(identity) == pose:
            return
        self.last_camera_poses[identity] = pose
        self.protocol.publish('viewport.camera.subscription', {'view_id': identity, 'views': affected, 'camera': pose, 'origin': origin})
        for key in affected:
            target = self.views[key]
            self.app.InvalidateCache(target['window'])
            for part in self.protocol_parts:
                if isinstance(part, vtkWebPublishImageDelivery):
                    window_id = self.window_id(target['window'])
                    if window_id in part.tracking_views:
                        part.push_render(window_id, ignore_animation=True)

    def configure(self, protocol):
        """装配库协议并约束有效窗口；所有处理在worker主事件循环。"""
        runtime = self

        class ScopedViews:
            """第三方协议只准访问本会话公开的实际窗口。"""
            def get_view(self, view_id):
                """无效ID明确拒绝，不回退至默认窗口或非窗口VTK对象。"""
                value = str(view_id)
                for entry in runtime.views.values():
                    if runtime.window_id(entry['window']) == value:
                        return entry['window']
                raise ValueError('render_view_missing')

        class Local(ScopedViews, vtkWebLocalRendering):
            """几何协议保持标准RPC名称和数组附件传输。"""
            @export_rpc('viewport.geometry.view.observer.remove')
            def remove_view_observer(self, view_id):
                """已正常回收的本会话窗口允许重复撤订阅，未知ID仍严格拒绝。"""
                if str(view_id) in runtime.retired_window_ids:
                    return {'result': 'success'}
                return super().remove_view_observer(view_id)

        class Mouse(ScopedViews, vtkWebMouseHandler):
            """鼠标事件改变同一联动相机后立即同步其他窗口，不等mouseup。"""
            @export_rpc('viewport.mouse.interaction')
            def mouse_interaction(self, event):
                """保留标准VTK鼠标操作；每次姿态变化后推送联动窗口。"""
                result = super().mouse_interaction(event)
                window = self.get_view(event['view'])
                identity = next(key for key, value in runtime.views.items() if value['window'] is window)
                runtime.camera_changed(identity)
                return result

            @export_rpc('viewport.mouse.zoom.wheel')
            def update_zoomFromWheel(self, event):
                """滚轮缩放与旋转、平移使用同一实时相机通道。"""
                result = super().update_zoomFromWheel(event)
                window = self.get_view(event['view'])
                identity = next(key for key, value in runtime.views.items() if value['window'] is window)
                runtime.camera_changed(identity)
                return result

        class Image(ScopedViews, vtkWebPublishImageDelivery):
            """图像订阅使用标准二进制附件协议。"""
            @export_rpc('viewport.image.push.observer.remove')
            def remove_render_observer(self, view_id):
                """关闭窗口时已撤回回调，迟到客户端清理不再解引用释放对象。"""
                if str(view_id) in runtime.retired_window_ids:
                    return {'result': 'success'}
                return super().remove_render_observer(view_id)

            @export_rpc('viewport.image.push.original.size')
            def set_view_size(self, view_id, width, height):
                """两种模式均同步真实视口尺寸，重排色标和角注记。"""
                if isinstance(width, bool) or isinstance(height, bool) or not 1 <= width <= 16384 or not 1 <= height <= 16384:
                    raise ValueError('invalid_viewport_size')
                window = self.get_view(view_id)
                if list(window.GetSize()) != [int(width), int(height)]:
                    window.SetSize(int(width), int(height))
                    runtime.sync()
                    runtime.publish()
                identity = str(self.get_global_id(window))
                if identity in self.tracking_views:
                    return super().set_view_size(view_id, width, height)
                return {'result':'success'}

            def still_render(self, options):
                """远程编码比例改变实际尺寸后，在出图前重排屏幕注记。"""
                window = self.get_view(options['view'])
                size = options.get('size',window.GetSize())
                if list(window.GetSize()) != list(size) and min(size) > 10:
                    window.SetSize(*size)
                    runtime.sync()
                return super().still_render(options)

        class Viewport(ScopedViews, vtkWebViewPort):
            """标准视口协议补齐第三方未实现的轴开关。"""
            @export_rpc('viewport.camera.pose')
            def live_camera(self, view_id, declaration, origin=''):
                """完整位姿经过统一业务校验，保留标准camera.update协议兼容。"""
                window = self.get_view(view_id)
                if not isinstance(origin, str) or len(origin) > 128:
                    raise ValueError('invalid_camera_origin')
                identity = next(key for key, value in runtime.views.items() if value['window'] is window)
                pose = runtime.workbench.live_camera(identity, declaration)
                runtime.camera_changed(identity, origin)
                return pose

            @export_rpc('viewport.axes.orientation.visibility.update')
            def update_orientation_axes_visibility(self, view_id, visible):
                """轴开关写统一场景后重建注记，不能保留第三方FIXME空实现。"""
                window = self.get_view(view_id)
                identity = next(k for k, v in runtime.views.items() if v['window'] is window)
                runtime.workbench.execute({'operation': 'view_update', 'view': identity, 'settings': {'axes': bool(visible)}})
                runtime.sync()
                runtime.publish()
                return str(view_id)

        self.protocol = protocol
        protocol.setSharedObject('app', self.app)
        self.protocol_parts = [Mouse(), Viewport(), Image(decode=False), Local()]
        for part in self.protocol_parts:
            protocol.registerLinkProtocol(part)
        # Local构造会重置官方注册表；必须最后安装项目显示契约，避免被覆盖。
        from ai4e_viz.modules.visPhysField.rendering import install_local_serializers
        install_local_serializers()

    def capture_png(self, *, view_id=None, width=1280, height=720, transparent=False, camera=None, direction=None) -> bytes:
        """从活跃会话内存窗口无头抓帧返回 PNG，严格复原尺寸、透明通道与临时相机，不触碰场景修订。"""
        from vtk.util.numpy_support import vtk_to_numpy
        from ai4e_viz.modules.visPhysField.modules.fieldVisualization.view import camera_spec, set_camera

        width, height = int(width), int(height)
        if not 64 <= width <= 8192 or not 64 <= height <= 8192:
            raise ValueError('export_size_out_of_range')
        if not isinstance(transparent, bool):
            raise ValueError('invalid_transparent_background')

        if view_id is not None:
            entry = self.views.get(view_id)
            if entry is None:
                raise ValueError('render_view_missing')
            window = entry['window']
            primary = entry['renderer']
            renderers = [entry['renderer'], *entry['overlays']]
        else:
            window = self.scene.window
            primary = self.scene.renderers[0] if self.scene.renderers else None
            renderers = [*self.scene.renderers, *self.scene.decorations]

        orig_size = tuple(window.GetSize())
        orig_alpha_planes = window.GetAlphaBitPlanes()
        orig_bg_alphas = [(ren, ren.GetBackgroundAlpha()) for ren in renderers]
        active_cam = primary.GetActiveCamera() if primary is not None else None
        orig_cam = camera_spec(active_cam) if (active_cam is not None and (camera or direction)) else None

        try:
            window.MakeCurrent()
            if active_cam is not None and (camera or direction):
                if direction:
                    vectors = {
                        '+x': (1, 0, 0), '-x': (-1, 0, 0),
                        '+y': (0, 1, 0), '-y': (0, -1, 0),
                        '+z': (0, 0, 1), '-z': (0, 0, -1),
                        'iso': (1, 1, 1),
                    }
                    delta = vectors.get(direction)
                    if delta is None:
                        raise ValueError('invalid_camera_direction')
                    focal = active_cam.GetFocalPoint()
                    distance = max(active_cam.GetDistance(), 1.0)
                    active_cam.SetPosition([focal[i] + delta[i] * distance for i in range(3)])
                    active_cam.SetViewUp(0, 0, 1) if direction.endswith(('x', 'y')) else active_cam.SetViewUp(0, 1, 0)
                    primary.ResetCamera()
                if camera:
                    set_camera(active_cam, camera)

            window.SetSize(width, height)
            window.SetAlphaBitPlanes(1 if transparent else 0)
            for ren in renderers:
                ren.SetBackgroundAlpha(0.0 if transparent else 1.0)
            if primary is not None:
                sync_shadow_camera_aspect(primary)
            window.Render()

            image = vtk.vtkWindowToImageFilter()
            image.SetInput(window)
            if transparent:
                image.SetInputBufferTypeToRGBA()
            image.ReadFrontBufferOff()
            image.Update()
            writer = vtk.vtkPNGWriter()
            writer.WriteToMemoryOn()
            writer.SetInputConnection(image.GetOutputPort())
            writer.Write()
            raw = writer.GetResult()
            if raw is None or raw.GetNumberOfTuples() == 0:
                raise ValueError('image_export_failed')
            return bytes(vtk_to_numpy(raw).tobytes())
        finally:
            if active_cam is not None and orig_cam is not None:
                set_camera(active_cam, orig_cam)
            for ren, alpha in orig_bg_alphas:
                ren.SetBackgroundAlpha(alpha)
            window.SetAlphaBitPlanes(orig_alpha_planes)
            if orig_size[0] > 0 and orig_size[1] > 0:
                window.SetSize(*orig_size)
            if primary is not None:
                sync_shadow_camera_aspect(primary)
            self.app.InvalidateCache(window)

    def close(self):
        """释放本会话全部协议窗口，原科学场景由所属业务关闭。"""
        for entry in self.views.values():
            self.drop_view_subscriptions(entry['window'])
            self.release_view(entry)
            self.app.GetObjectIdMap().FreeObject(entry['window'])
            entry['window'].Finalize()
        self.views.clear()
        if getattr(self.workbench.view_renderer, '__self__', None) is self:
            self.workbench.view_renderer = None
        if getattr(self.workbench.render_capture, '__self__', None) is self:
            self.workbench.render_capture = None
        if getattr(self.workbench.render_connections, '__self__', None) is self:
            self.workbench.render_connections = None
        self.protocol_parts.clear()
        self.protocol = None
        self.server = None
