"""无业务含义的可视化内核、缓存和抽样原语测试。"""

import math

import pytest
import vtk
from vtk.util.numpy_support import vtk_to_numpy

from ai4e_viz.modules.visEngine import (
    KernelCache,
    apply_paraview_light_kit,
    evenly_spaced_indices,
    paraview_light_kit_defaults,
    scalar_range,
)


def test_engine_cache_evicts_least_recently_used_value() -> None:
    """缓存到达容量后应淘汰最久未访问项。"""

    cache = KernelCache[int](capacity=2)
    cache.put("a", 1)
    cache.put("b", 2)
    assert cache.get("a") == 1
    cache.put("c", 3)
    assert cache.get("b") is None
    assert cache.get("c") == 3


def test_engine_numeric_primitives_cover_boundaries() -> None:
    """抽样覆盖首尾，标量范围忽略非有限值。"""

    indices = evenly_spaced_indices(11, 4)
    assert indices[0] == 0 and indices[-1] == 10
    assert scalar_range([math.nan, -2.0, 4.5, math.inf]) == (-2.0, 4.5)
    assert scalar_range([math.nan]) is None
    with pytest.raises(ValueError):
        evenly_spaced_indices(-1, 4)


def _light_items(renderer):
    """按集合顺序取出当前灯，便于核对类型与强度。"""

    lights = renderer.GetLights()
    return [lights.GetItemAsObject(index) for index in range(lights.GetNumberOfItems())]


def _visible_luminance_range(renderer):
    """离屏拍一帧，取非背景像素的最暗/最亮亮度。"""

    window = vtk.vtkRenderWindow()
    window.SetOffScreenRendering(1)
    window.SetSize(160, 160)
    window.AddRenderer(renderer)
    window.Render()
    capture = vtk.vtkWindowToImageFilter()
    capture.SetInput(window)
    capture.ReadFrontBufferOff()
    capture.Update()
    pixels = vtk_to_numpy(capture.GetOutput().GetPointData().GetScalars()).reshape(-1, 3)
    visible = [
        0.299 * row[0] + 0.587 * row[1] + 0.114 * row[2]
        for row in pixels
        if not (row[0] == 0 and row[1] == 0 and row[2] == 0)
    ]
    window.Finalize()
    assert visible
    return min(visible), max(visible)


def test_paraview_light_kit_replaces_automatic_headlight() -> None:
    """默认套件是五灯，强度按 VTK/ParaView 比例，且不会叠上自动头灯。"""

    defaults = paraview_light_kit_defaults()
    renderer = vtk.vtkRenderer()
    first = apply_paraview_light_kit(renderer)
    second = apply_paraview_light_kit(renderer)
    lights = _light_items(renderer)
    assert first is second
    assert renderer.GetAutomaticLightCreation() == 0
    assert len(lights) == 5
    types = sorted(light.GetLightType() for light in lights)
    assert types == [1, 2, 2, 2, 2]
    intensities = sorted(round(light.GetIntensity(), 6) for light in lights)
    expected = sorted(
        round(value, 6)
        for value in (
            defaults["key_intensity"],
            defaults["key_intensity"] / defaults["key_to_fill"],
            defaults["key_intensity"] / defaults["key_to_head"],
            defaults["key_intensity"] / defaults["key_to_back"],
            defaults["key_intensity"] / defaults["key_to_back"],
        )
    )
    assert intensities == expected
    extra = vtk.vtkLight()
    renderer.AddLight(extra)
    renderer.RemoveAllLights()
    apply_paraview_light_kit(renderer)
    assert len(_light_items(renderer)) == 5


def test_paraview_light_kit_lifts_grazing_faces() -> None:
    """与 VTK 单头灯相比，套件应抬高可见掠射面亮度，而不是把背光洗成纯黑。"""

    source = vtk.vtkSphereSource()
    source.SetThetaResolution(48)
    source.SetPhiResolution(48)
    source.Update()

    def scene(use_kit: bool):
        mapper = vtk.vtkPolyDataMapper()
        mapper.SetInputConnection(source.GetOutputPort())
        actor = vtk.vtkActor()
        actor.SetMapper(mapper)
        actor.GetProperty().SetColor(1, 1, 1)
        actor.GetProperty().SetAmbient(0)
        actor.GetProperty().SetDiffuse(1)
        actor.GetProperty().SetSpecular(0)
        renderer = vtk.vtkRenderer()
        renderer.SetBackground(0, 0, 0)
        renderer.AddActor(actor)
        camera = renderer.GetActiveCamera()
        camera.SetPosition(0, -3, 0.6)
        camera.SetFocalPoint(0, 0, 0)
        camera.SetViewUp(0, 0, 1)
        renderer.ResetCameraClippingRange()
        if use_kit:
            apply_paraview_light_kit(renderer)
        return renderer

    default_min, default_max = _visible_luminance_range(scene(False))
    kit_min, kit_max = _visible_luminance_range(scene(True))
    # 单头灯把掠射面压得很暗；套件用补光/轮廓光抬最暗可见面，同时不高光过曝。
    assert kit_min > default_min
    assert kit_min > 8
    assert kit_max < default_max


def test_local_serializer_emits_camera_lights_auto_light_off_and_probe_geometry_updated() -> None:
    """本地序列化须关闭自动补灯、将 HeadLight 转为视图空间 CameraLight，且 Probe 几何在 copy_renderer 前已更新。"""
    from trame_vtk.modules.vtk.serializers import SynchronizationContext, serialize

    from ai4e_viz.modules.dataAssets.serverFiles import example_binding
    from ai4e_viz.modules.visPhysField.rendering import install_local_serializers, pixel_scale
    from ai4e_viz.modules.visPhysField.scene import Scene, default_spec
    from ai4e_viz.service.rendering.runtime import RenderRuntime
    from ai4e_viz.service.runtime import Runtime

    install_local_serializers()
    rt = Runtime()
    try:
        reg = rt.register(example_binding("mesh-vti-plume"))
        ctx = rt.context(reg["context_id"])
        scene = Scene([], default_spec([]))
        s1 = scene.command({"operation": "append_sources", "sources": ctx["sources"], "bindings": ctx["bindings"]})
        base_id = s1["spec"]["pipeline"][0]["id"]
        scene.command({"operation": "view_create", "view": 0})
        scene.command({
            "operation": "probe_create",
            "id": "p1",
            "name": "Probe 1",
            "input": base_id,
            "view": 0,
            "position": [0.5, 0.5, 0.5],
            "fields": ["point:temperature"],
        })

        # 1. 多窗口 copy_renderer 保留 AutomaticLightCreation=False，序列化输出 5 盏 CameraLight 且无 HeadLight
        w = vtk.vtkRenderWindow()
        w.SetOffScreenRendering(1)
        target = vtk.vtkRenderer()
        w.AddRenderer(target)
        RenderRuntime.copy_renderer(scene.renderers[1], target, (0, 0, 1, 1))
        assert not target.GetAutomaticLightCreation()
        state = serialize(w, target, "r1", SynchronizationContext(), 0)
        assert state["properties"]["automaticLightCreation"] is False
        lights = [dep for dep in state["dependencies"] if "Light" in dep["type"]]
        assert len(lights) == 5
        assert all(light["properties"]["lightType"] == "CameraLight" for light in lights)

        # 2. 未渲染窗口下 pixel_scale 保持合理物理尺度，且 Probe 球/背景/文字/引线在 copy_renderer 后均非空
        scale = pixel_scale(scene.renderers[0], [0.5, 0.5, 0.5], 5)
        assert 0 < scale < 0.2
        ann_clone = vtk.vtkRenderer()
        w.AddRenderer(ann_clone)
        RenderRuntime.copy_renderer(scene.decorations[0], ann_clone, (0, 0, 1, 1))
        props = ann_clone.GetViewProps()
        props.InitTraversal()
        counts = []
        for _ in range(props.GetNumberOfItems()):
            prop = props.GetNextProp()
            inp = prop.GetMapper().GetInputDataObject(0, 0)
            counts.append(inp.GetNumberOfPoints() if inp is not None else 0)
        assert counts and all(c > 0 for c in counts), f"Empty probe/annotation geometry: {counts}"
    finally:
        rt.shutdown()


def test_probe_boundary_surface_uses_float64_precision() -> None:
    """贴在三维体网格外表面（如 z=0.05，float32 会向上舍入越界）的拾取点应命中网格并返回有效数值，域外点仍判无效。"""
    from ai4e_viz.modules.visEngine.sampling import probe

    image = vtk.vtkImageData()
    image.SetDimensions(11, 11, 6)
    image.SetOrigin(0.0, 0.0, 0.0)
    image.SetSpacing(0.031, 0.015, 0.01)  # bounds: x=[0, 0.31], y=[0, 0.15], z=[0, 0.05]
    n_pts = image.GetNumberOfPoints()
    arr = vtk.vtkDoubleArray()
    arr.SetName("pressure")
    arr.SetNumberOfValues(n_pts)
    for i in range(n_pts):
        x, y, z = image.GetPoint(i)
        arr.SetValue(i, x + y + z)
    image.GetPointData().AddArray(arr)

    rows = probe(image, [[0.155, 0.075, 0.05], [0.155, 0.075, 0.06]])
    assert len(rows) == 2
    assert rows[0]["valid"] is True
    assert rows[0]["position"] == [0.155, 0.075, 0.05]
    assert abs(rows[0]["fields"]["point:pressure"][0] - (0.155 + 0.075 + 0.05)) < 1e-4
    assert abs(rows[0]["values"]["pressure"][0] - (0.155 + 0.075 + 0.05)) < 1e-4
    assert rows[1]["valid"] is False
