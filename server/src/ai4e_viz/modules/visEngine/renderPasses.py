"""远程渲染阴影原语，以及与 ParaView 对齐的默认 Light Kit。"""

from __future__ import annotations

import sys
import logging

import vtk

# VTK `vtkLightKit` 构造默认值；ParaView Light Inspector 默认套件同源。
# 文档示例里改过的 K:F=2.5 / K:H=2.0 是演示值，不是默认。
PARAVIEW_LIGHT_KIT = {
    "key_intensity": 0.75,
    "key_to_fill": 3.0,
    "key_to_back": 3.5,
    "key_to_head": 3.0,
    "key_warmth": 0.6,
    "fill_warmth": 0.4,
    "back_warmth": 0.5,
    "head_warmth": 0.5,
    "key_elevation": 50.0,
    "key_azimuth": 10.0,
    "fill_elevation": -75.0,
    "fill_azimuth": -10.0,
    "back_elevation": 0.0,
    "back_azimuth": 110.0,
}

_LIGHT_KIT_ATTR = "_vis_light_kit"
_SHADOW_ASPECT_ATTR = "_vis_shadow_camera_aspect"


def sync_shadow_camera_aspect(renderer, *, enabled: bool | None = None) -> None:
    """使方形阴影贴图的临时光相机使用方形投影，并回收旧观察器。

    VTK 9.7 的 baker 在方形 FBO 中仍按业务视口比例计算投影，读取贴图时
    却固定按 1:1 重投影。只修改 baker 切入的临时相机，保留真实主相机，
    包括用户显式指定的比例；重新装配主相机或关闭窗口前须先撤旧观察器。
    """

    state = getattr(renderer, _SHADOW_ASPECT_ATTR, None)
    if state is not None:
        for tag in state["tags"]:
            renderer.RemoveObserver(tag)
        for reference, explicit, ratio in state["cameras"]:
            camera = reference.Get()
            if camera is None:
                continue
            try:
                camera.SetExplicitAspectRatio(ratio)
                camera.SetUseExplicitAspectRatio(explicit)
            except (AttributeError, RuntimeError, TypeError, ValueError):
                logging.getLogger(__name__).warning("shadow_camera_aspect_restore_failed", exc_info=True)
        delattr(renderer, _SHADOW_ASPECT_ATTR)
    if enabled is False or renderer.GetPass() is None:
        return

    state = {"main": renderer.GetActiveCamera(), "cameras": [], "rendering": False}

    def begin_main_render(owner, _event):
        """每轮识别真实主相机，兼容截图器在渲染前替换临时主相机。"""
        state["main"] = owner.GetActiveCamera()
        state["rendering"] = True

    def end_main_render(_owner, _event):
        """停止光相机识别，渲染外的截图/联动相机切换不是阴影烘焙。"""
        state["rendering"] = False

    def square_light_camera(owner, _event):
        """光相机切入后修正投影，不改变场景相机或默认五灯参数。"""
        camera = owner.GetActiveCamera()
        if not state["rendering"]:
            state["main"] = camera
            return
        if camera is state["main"]:
            return
        try:
            # baker拥有临时相机；弱引用不延长其寿命，灯数变化时及时清掉旧项。
            state["cameras"] = [item for item in state["cameras"] if item[0].Get() is not None]
            if not any(camera is item[0].Get() for item in state["cameras"]):
                reference = vtk.vtkWeakReference()
                reference.Set(camera)
                state["cameras"].append(
                    (reference, camera.GetUseExplicitAspectRatio(), camera.GetExplicitAspectRatio())
                )
            camera.SetExplicitAspectRatio(1.0)
            camera.UseExplicitAspectRatioOn()
        except (AttributeError, RuntimeError, TypeError, ValueError):
            # 回调失败不能打断整个 VTK 渲染；保留警告以便定位驱动或版本差异。
            logging.getLogger(__name__).warning("shadow_camera_aspect_update_failed", exc_info=True)

    state["tag"] = renderer.AddObserver(vtk.vtkCommand.ActiveCameraEvent, square_light_camera)
    state["tags"] = [state["tag"], renderer.AddObserver(vtk.vtkCommand.StartEvent, begin_main_render),
                     renderer.AddObserver(vtk.vtkCommand.EndEvent, end_main_render)]
    setattr(renderer, _SHADOW_ASPECT_ATTR, state)


def paraview_light_kit_defaults() -> dict[str, float]:
    """返回 ParaView/VTK 默认 Light Kit 强度、比例、色温与方位。"""

    return dict(PARAVIEW_LIGHT_KIT)


def apply_paraview_light_kit(renderer) -> vtk.vtkLightKit:
    """用五灯套件替换 VTK 自动单头灯，避免可见背光面全黑。

    套件含主光、补光、两盏轮廓光和一盏相机头灯，强度按 Key 与 K:F/K:B/K:H
    比例计算。材质 Ambient/Diffuse 仍走科学着色，不在这里抬环境系数。
    已挂过的套件复用同一组灯对象，避免本地序列化身份抖动。
    """

    if renderer is None:
        raise ValueError("light_kit_requires_renderer")
    kit = getattr(renderer, _LIGHT_KIT_ATTR, None)
    if kit is None:
        defaults = PARAVIEW_LIGHT_KIT
        kit = vtk.vtkLightKit()
        kit.SetKeyLightIntensity(defaults["key_intensity"])
        kit.SetKeyToFillRatio(defaults["key_to_fill"])
        kit.SetKeyToBackRatio(defaults["key_to_back"])
        kit.SetKeyToHeadRatio(defaults["key_to_head"])
        kit.SetKeyLightWarmth(defaults["key_warmth"])
        kit.SetFillLightWarmth(defaults["fill_warmth"])
        kit.SetBackLightWarmth(defaults["back_warmth"])
        kit.SetHeadLightWarmth(defaults["head_warmth"])
        kit.SetKeyLightAngle(defaults["key_elevation"], defaults["key_azimuth"])
        kit.SetFillLightAngle(defaults["fill_elevation"], defaults["fill_azimuth"])
        kit.SetBackLightAngle(defaults["back_elevation"], defaults["back_azimuth"])
        kit.Modified()
        renderer.AutomaticLightCreationOff()
        renderer.RemoveAllLights()
        kit.AddLightsToRenderer(renderer)
        setattr(renderer, _LIGHT_KIT_ATTR, kit)
        return kit
    renderer.AutomaticLightCreationOff()
    if renderer.GetLights().GetNumberOfItems() == 0:
        kit.AddLightsToRenderer(renderer)
    return kit


def enable_shadows(renderer) -> None:
    """只在受支持的 Linux 远程路径启用阴影通道；默认关闭。"""

    if sys.platform != "linux":
        raise ValueError("shadows_require_supported_linux_rendering")
    shadows = vtk.vtkShadowMapPass()
    sequence = vtk.vtkSequencePass()
    passes = vtk.vtkRenderPassCollection()
    passes.AddItem(shadows.GetShadowMapBakerPass())
    passes.AddItem(shadows)
    sequence.SetPasses(passes)
    camera = vtk.vtkCameraPass()
    camera.SetDelegatePass(sequence)
    renderer.SetPass(camera)
    sync_shadow_camera_aspect(renderer)
