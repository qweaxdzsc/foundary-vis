"""Linux 方形阴影贴图与矩形业务/协议视口的真实像素和资源回归。"""

from copy import deepcopy
from types import SimpleNamespace
import sys
import time

import imageio.v3 as imageio
import numpy as np
import pytest
import vtk

from ai4e_viz.modules.dataAssets import source_fingerprint
from ai4e_viz.modules.visEngine import sync_shadow_camera_aspect
from ai4e_viz.modules.visPhysField.scene import Scene, default_spec
from ai4e_viz.modules.visPhysField.workbench import WorkbenchSession
from ai4e_viz.modules.visPhysField.producer import capture
from ai4e_viz.modules.visTaskManage import balanced_layout
from ai4e_viz.service.rendering.runtime import RenderRuntime


ASPECT_STATE = '_vis_shadow_camera_aspect'
LINUX_ONLY = pytest.mark.skipif(sys.platform != 'linux', reason='真实阴影仅支持Linux远程渲染')


class ProtocolServer:
    """提供渲染适配装配所需注册点，不创建HTTP或替换VTK实现。"""

    def add_protocol_to_configure(self, callback):
        """保留协议装配回调，本测试直接渲染真实协议窗口。"""
        self.callback = callback


def test_shadow_observer_preserves_primary_camera_and_uninstalls():
    """主相机显式比例不变，重复绑定撤旧tag，临时光相机参数可恢复。"""
    renderer = vtk.vtkRenderer()
    main = vtk.vtkCamera(); main.SetExplicitAspectRatio(1.7); main.UseExplicitAspectRatioOn()
    renderer.SetActiveCamera(main); renderer.SetPass(vtk.vtkCameraPass())
    unrelated = renderer.AddObserver(vtk.vtkCommand.ActiveCameraEvent, lambda *_: None)
    sync_shadow_camera_aspect(renderer)
    first = getattr(renderer, ASPECT_STATE)['tag']
    light = vtk.vtkCamera(); light.SetExplicitAspectRatio(.8)
    renderer.InvokeEvent(vtk.vtkCommand.StartEvent)
    renderer.SetActiveCamera(light)
    assert light.GetUseExplicitAspectRatio() and light.GetExplicitAspectRatio() == 1
    renderer.SetActiveCamera(main)
    renderer.InvokeEvent(vtk.vtkCommand.EndEvent)
    sync_shadow_camera_aspect(renderer)
    second = getattr(renderer, ASPECT_STATE)['tag']
    assert second != first and renderer.GetCommand(first) is None
    assert renderer.GetCommand(second) is not None and renderer.GetCommand(unrelated) is not None
    assert not light.GetUseExplicitAspectRatio() and light.GetExplicitAspectRatio() == .8
    assert main.GetUseExplicitAspectRatio() and main.GetExplicitAspectRatio() == 1.7
    renderer.SetPass(None); sync_shadow_camera_aspect(renderer)
    assert not hasattr(renderer, ASPECT_STATE) and renderer.GetCommand(second) is None
    assert renderer.GetCommand(unrelated) is not None


def test_shadow_callback_failure_keeps_render_configuration(monkeypatch, caplog):
    """驱动或包装器回调失败留可诊断警告，不能传播并破坏主相机。"""
    renderer = vtk.vtkRenderer(); main = renderer.GetActiveCamera()
    renderer.SetPass(vtk.vtkCameraPass()); sync_shadow_camera_aspect(renderer)
    light = vtk.vtkCamera()

    def unsupported(_ratio):
        """模拟底层临时相机拒绝参数，不替代真实阴影视觉验收。"""
        raise RuntimeError('unsupported temporary camera')

    monkeypatch.setattr(light, 'SetExplicitAspectRatio', unsupported)
    renderer.InvokeEvent(vtk.vtkCommand.StartEvent)
    renderer.SetActiveCamera(light)
    renderer.SetActiveCamera(main)
    renderer.InvokeEvent(vtk.vtkCommand.EndEvent)
    sync_shadow_camera_aspect(renderer, enabled=False)
    assert 'shadow_camera_aspect_update_failed' in caplog.text
    assert 'shadow_camera_aspect_restore_failed' in caplog.text
    assert renderer.GetActiveCamera() is main and not main.GetUseExplicitAspectRatio()
    assert renderer.GetPass() is not None and not hasattr(renderer, ASPECT_STATE)


def test_shadow_observer_does_not_retain_replaced_light_cameras():
    """反复替换临时相机只留弱引用，不把已被baker释放的历史相机留活。"""
    renderer = vtk.vtkRenderer(); main = renderer.GetActiveCamera()
    renderer.SetPass(vtk.vtkCameraPass()); sync_shadow_camera_aspect(renderer)
    for _ in range(100):
        renderer.InvokeEvent(vtk.vtkCommand.StartEvent)
        light = vtk.vtkCamera(); renderer.SetActiveCamera(light); renderer.SetActiveCamera(main)
        renderer.InvokeEvent(vtk.vtkCommand.EndEvent)
        assert len(getattr(renderer,ASPECT_STATE)['cameras']) <= 1
        del light
    assert all(item[0].Get() is None for item in getattr(renderer,ASPECT_STATE)['cameras'])
    sync_shadow_camera_aspect(renderer,enabled=False)
    assert not hasattr(renderer,ASPECT_STATE)


def test_shadow_observer_does_not_square_screenshot_primary_camera():
    """截图器渲染外临时主相机不被当光相机，下一轮以它为真实主相机。"""
    renderer=vtk.vtkRenderer(); primary=renderer.GetActiveCamera()
    renderer.SetPass(vtk.vtkCameraPass()); sync_shadow_camera_aspect(renderer)
    screenshot=vtk.vtkCamera(); screenshot.SetExplicitAspectRatio(1.3)
    renderer.SetActiveCamera(screenshot)
    assert not screenshot.GetUseExplicitAspectRatio() and screenshot.GetExplicitAspectRatio()==1.3
    renderer.InvokeEvent(vtk.vtkCommand.StartEvent)
    light=vtk.vtkCamera();renderer.SetActiveCamera(light);renderer.SetActiveCamera(screenshot)
    renderer.InvokeEvent(vtk.vtkCommand.EndEvent)
    assert light.GetUseExplicitAspectRatio() and light.GetExplicitAspectRatio()==1
    assert not screenshot.GetUseExplicitAspectRatio() and screenshot.GetExplicitAspectRatio()==1.3
    renderer.SetActiveCamera(primary);sync_shadow_camera_aspect(renderer,enabled=False)


def shadow_scene(tmp_path, caster, views=1, linked=False):
    """写已知尺寸平面和可选球体；沿真实资源引用和场景装配加载。"""
    plane = vtk.vtkPlaneSource()
    plane.SetOrigin(-4,-4,0); plane.SetPoint1(4,-4,0); plane.SetPoint2(-4,4,0)
    plane.SetXResolution(20); plane.SetYResolution(20); plane.Update()
    sphere = vtk.vtkSphereSource()
    sphere.SetCenter(0,0,1.05); sphere.SetRadius(1)
    sphere.SetThetaResolution(60); sphere.SetPhiResolution(60); sphere.Update()
    bindings, sources = [], []
    meshes = [('floor', plane.GetOutput())] + ([('sphere', sphere.GetOutput())] if caster else [])
    for name, mesh in meshes:
        path = tmp_path/(name+'.vtp')
        writer = vtk.vtkXMLPolyDataWriter(); writer.SetInputData(mesh); writer.SetFileName(str(path))
        assert writer.Write() == 1
        ref = {'asset_id':name,'revision':source_fingerprint(path)}
        bindings.append({'ref':ref,'path':str(path)}); sources.append({'id':name,'ref':ref})
    spec = default_spec(sources); spec['renderer'] = 'remote'
    camera = {'position':[6,-9,7],'focal_point':[0,0,.3],'view_up':[0,0,1]}
    spec['views'] = [{'id':view,'axes':False,'background':[.14,.21,.29],'camera':deepcopy(camera)} for view in range(views)]
    spec['layout'] = balanced_layout(list(range(views)))
    layers = deepcopy(spec['layers']); spec['layers'] = []
    for view in range(views):
        for layer in layers:
            item = {**deepcopy(layer),'id':layer['id']+f'-v{view}','view':view}
            item['style'] = {'color':[.72,.72,.72] if 'floor' in item['input'] else [.8,.13,.12], 'lighting':True}
            spec['layers'].append(item)
    if linked:
        spec['link_groups'] = [{'views':list(range(views))}]
    return Scene(bindings, spec)


def light_signature(renderer):
    """记录五灯科学配置，排除靠改光照掩盖阴影伪影。"""
    lights = renderer.GetLights(); lights.InitTraversal(); values = []
    for _ in range(lights.GetNumberOfItems()):
        light = lights.GetNextItem()
        values.append((light.GetLightType(), light.GetPositional(), light.GetIntensity(),
                       light.GetDiffuseColor(), light.GetPosition(), light.GetFocalPoint()))
    return values


def image_pixels(scene, path, size):
    """业务导出与生产WebApplication两条真实出图路径分别读回PNG。"""
    if isinstance(scene, Scene):
        capture(scene, path, *size)
    else:
        from vtk.util.numpy_support import vtk_to_numpy
        scene.window.SetSize(*size)
        application = scene.application
        application.SetImageCompression(application.COMPRESSION_PNG)
        application.InvalidateCache(scene.window)
        data = application.StillRenderToBuffer(scene.window,0,100)
        deadline=time.monotonic()+5
        while application.GetHasImagesBeingProcessed(scene.window) and time.monotonic()<deadline:
            time.sleep(.005)
            data=application.StillRenderToBuffer(scene.window,0,100)
        assert not application.GetHasImagesBeingProcessed(scene.window), '最新协议帧压缩未完成'
        path.write_bytes(vtk_to_numpy(data).tobytes())
    return imageio.imread(path)[...,:3].astype(int)


def assert_shadow_pixels(before, after, caster):
    """无caster不应产生黑条；有球体时必须有局部清晰投影。"""
    floor = (np.ptp(before,axis=2)<22)&(before.mean(axis=2)>45)&(before.mean(axis=2)<230)
    assert floor.sum() > 20000
    dark = (before-after).mean(axis=2)[floor]
    if caster:
        assert np.count_nonzero(dark>12) > 200
        assert np.count_nonzero(dark>12) < floor.sum()*.2
        # 真阴影不得把球体或整个科学场景按视口比例拉伸。
        boxes=[]
        for pixels in (before,after):
            # 以色相区分物体，阴影下的暗红仍属于球体，不能按亮度裁掉其轮廓。
            red=(pixels[...,0]>pixels[...,1]*1.5)&(pixels[...,0]>pixels[...,2]*1.5)
            y,x=np.where(red)
            boxes.append(np.array([x.min(),y.min(),x.max(),y.max()]))
        assert np.abs(boxes[0]-boxes[1]).max() <= 3
    else:
        assert np.abs((before-after)[floor]).mean() < 1
        assert np.count_nonzero(dark>12) < floor.sum()*.002


@LINUX_ONLY
@pytest.mark.parametrize('size', [(640,480),(480,640),(640,640)])
@pytest.mark.parametrize('caster', [False,True])
def test_linux_shadow_scene_and_protocol_rectangular_pixels(tmp_path, size, caster):
    """横竖方视口沿真实Scene及协议clone显示投影，关闭完全恢复。"""
    scene = shadow_scene(tmp_path, caster); workbench = WorkbenchSession(scene)
    scene.window.SetSize(*size); scene.add_annotations()
    runtime = RenderRuntime(ProtocolServer(),workbench)
    entry = runtime.views[0]; entry['window'].SetSize(*size); runtime.sync()
    clone = SimpleNamespace(window=entry['window'], renderers=[entry['renderer']],application=runtime.app)
    try:
        before = image_pixels(scene,tmp_path/'before.png',size)
        protocol_before = image_pixels(clone,tmp_path/'protocol-before.png',size)
        lights = light_signature(scene.renderers[0])
        assert len(lights) == 5
        camera = deepcopy(scene.snapshot()['spec']['views'][0]['camera'])
        workbench.execute({'operation':'view_update','view':0,'settings':{'shadows':True}}); runtime.sync()
        assert_shadow_pixels(before,image_pixels(scene,tmp_path/'after.png',size),caster)
        assert_shadow_pixels(protocol_before,image_pixels(clone,tmp_path/'protocol-after.png',size),caster)
        assert light_signature(scene.renderers[0]) == lights
        assert scene.snapshot()['spec']['views'][0]['camera'] == camera
        assert not scene.renderers[0].GetActiveCamera().GetUseExplicitAspectRatio()
        workbench.execute({'operation':'view_update','view':0,'settings':{'shadows':False}}); runtime.sync()
        assert np.array_equal(before,image_pixels(scene,tmp_path/'restored.png',size))
        assert np.array_equal(protocol_before,image_pixels(clone,tmp_path/'protocol-restored.png',size))
        assert not hasattr(scene.renderers[0],ASPECT_STATE) and not hasattr(entry['renderer'],ASPECT_STATE)
    finally:
        renderers = scene.renderer_pool+[entry['renderer']]
        runtime.close(); scene.close()
        assert all(not hasattr(renderer,ASPECT_STATE) for renderer in renderers)


def test_protocol_display_mapper_ownership_pick_and_reuse(tmp_path):
    """独立GPU显示副本共享科学网格，拾取仍返回原业务身份且重复同步有界。"""
    import gc
    import weakref
    scene=shadow_scene(tmp_path,True); workbench=WorkbenchSession(scene)
    runtime=RenderRuntime(ProtocolServer(),workbench)
    workbench.render_connections=runtime.connection
    try:
        target=runtime.views[0]['renderer']; window=runtime.views[0]['window']
        source_actor=scene.actors['layer-sphere-v0']
        clone=next(actor for actor in target._vis_display_props.values() if actor._vis_source_actor is source_actor)
        assert clone is not source_actor and clone.GetMapper() is not source_actor.GetMapper()
        assert clone.GetMapper().GetInputDataObject(0,0) is source_actor.GetMapper().GetInputDataObject(0,0)
        window.Render();target.SetWorldPoint(0,0,1.05,1);target.WorldToDisplay()
        x,y,_=target.GetDisplayPoint();width,height=window.GetSize()
        picked=workbench.query({'operation':'scene_pick','view':0,'x':x/width,'y':y/height})
        assert picked['hit'] and picked['id']=='base-sphere'
        for _ in range(30):
            runtime.sync()
            assert clone in target._vis_display_props.values()
            assert len(target._vis_display_props)==2
        workbench.execute({'operation':'display','id':'base-sphere','view':0,'style':{'opacity':.35}})
        runtime.sync()
        visible=next(actor for actor in target._vis_display_props.values() if actor._vis_source_actor is scene.actors['layer-sphere-v0'])
        assert visible.GetProperty().GetOpacity()==.35
    finally:
        targets=[entry['renderer'] for entry in runtime.views.values()]
        windows=[(entry['window'],entry['interactor'],int(runtime.window_id(entry['window'])))
                 for entry in runtime.views.values()]
        runtime.close();scene.close();gc.collect()
        assert all(not renderer._vis_display_props for renderer in targets)
        assert workbench.view_renderer is None and workbench.render_connections is None
        for window, interactor, identity in windows:
            assert runtime.app.GetObjectIdMap().GetVTKObject(identity) is None
            assert not window.HasObserver(vtk.vtkCommand.AnyEvent)
            assert interactor.GetRenderWindow() is None
        reference=weakref.ref(runtime)
        del runtime;gc.collect()
        assert reference() is None


def test_protocol_lic_mapper_preserves_style_and_input_identity():
    """LIC显示副本保留向量输入与算法参数，不跨窗口共享GPU mapper。"""
    plane=vtk.vtkPlaneSource();plane.Update()
    mapper=vtk.vtkSurfaceLICMapper();mapper.SetInputData(plane.GetOutput());mapper.ScalarVisibilityOff()
    actor=vtk.vtkActor();actor.SetMapper(mapper)
    source=vtk.vtkRenderer();source.AddActor(actor);target=vtk.vtkRenderer()
    layer={'style':{'mode':'surface_lic','lic':{'number_of_steps':17,'step_size':.12,'intensity':.35,
           'enhanced_lic':False,'enhance_contrast':'lic','color_mode':'multiply'}}}
    RenderRuntime.copy_renderer(source,target,(0,0,1,1),{actor.GetAddressAsString(''):layer})
    clone=next(iter(target._vis_display_props.values()));actual=clone.GetMapper()
    assert actual is not mapper and actual.GetInputDataObject(0,0) is mapper.GetInputDataObject(0,0)
    assert not actual.GetScalarVisibility()
    settings=actual.GetLICInterface()
    assert settings.GetNumberOfSteps()==17 and settings.GetStepSize()==pytest.approx(.12)
    assert settings.GetLICIntensity()==pytest.approx(.35) and not settings.GetEnhancedLIC()
    assert settings.GetEnhanceContrast()==1 and settings.GetColorMode()==1


@LINUX_ONLY
@pytest.mark.parametrize('linked',[False,True])
def test_linux_linked_multiwindow_shadow_observer_cleanup(tmp_path, linked):
    """多窗联动后绑定主相机；重复apply无旧observer，关闭无残留。"""
    scene = shadow_scene(tmp_path,False,views=2,linked=linked); workbench = WorkbenchSession(scene)
    scene.window.SetSize(1280,480); scene.add_annotations()
    runtime = RenderRuntime(ProtocolServer(),workbench)
    try:
        before = image_pixels(scene,tmp_path/'multi-before.png',(1280,480))
        for view in (0,1):
            workbench.execute({'operation':'view_update','view':view,'settings':{'shadows':True}})
        runtime.sync()
        tags = [(renderer,getattr(renderer,ASPECT_STATE)['tag']) for renderer in scene.renderers]
        assert_shadow_pixels(before,image_pixels(scene,tmp_path/'multi-on.png',(1280,480)),False)
        for index, renderer in enumerate(scene.renderers):
            main = renderer.GetActiveCamera()
            assert (main is scene.renderers[0].GetActiveCamera()) == (linked or index==0)
            assert not main.GetUseExplicitAspectRatio()
        scene.apply(scene.snapshot()['spec']); runtime.sync()
        assert all(renderer.GetCommand(tag) is None for renderer,tag in tags)
        for view in (0,1):
            entry = runtime.views[view]; single = SimpleNamespace(window=entry['window'],renderers=[entry['renderer']],application=runtime.app)
            pixels = image_pixels(single,tmp_path/f'protocol-view-{view}.png',(640,480))
            assert pixels.shape == (480,640,3)
            assert not entry['renderer'].GetActiveCamera().GetUseExplicitAspectRatio()
            workbench.execute({'operation':'view_update','view':view,'settings':{'shadows':False}})
        runtime.sync()
        assert np.array_equal(before,image_pixels(scene,tmp_path/'multi-restored.png',(1280,480)))
    finally:
        renderers = scene.renderer_pool+[entry['renderer'] for entry in runtime.views.values()]
        runtime.close(); scene.close()
        assert all(not hasattr(renderer,ASPECT_STATE) for renderer in renderers)


@LINUX_ONLY
def test_linux_shadow_continuous_camera_rotation_is_bounded(tmp_path):
    """实际连续旋转重烘焙只保留当前四个光相机，不积累observer或强引用。"""
    scene = shadow_scene(tmp_path,True); workbench = WorkbenchSession(scene)
    try:
        workbench.execute({'operation':'view_update','view':0,'settings':{'shadows':True}})
        renderer = scene.renderers[0]; main = renderer.GetActiveCamera()
        tag = getattr(renderer,ASPECT_STATE)['tag']
        for _ in range(30):
            main.Azimuth(1); scene.window.Render()
            state = getattr(renderer,ASPECT_STATE)
            assert state['tag'] == tag and 0 < len(state['cameras']) <= 4
            assert all(item[0].Get() is not None for item in state['cameras'])
            assert renderer.GetActiveCamera() is main and not main.GetUseExplicitAspectRatio()
    finally:
        scene.close()
        assert not hasattr(renderer,ASPECT_STATE)
