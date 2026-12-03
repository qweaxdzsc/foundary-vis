"""旧UI退役后原样保留的纯VTK几何与序列化科学门禁。"""

import pytest
import vtk
from ai4e_viz.modules.visEngine import apply_filter, move_plane, plane_widget_geometry, scalar_mesh


def test_six_handles_and_axis_rotation():
    """绕 Z 旋转九十度必须改变法向，平面边长为旧值的 2.5 倍。"""
    handles = plane_widget_geometry([0, 0, 0], [1, 0, 0], [-2, 2] * 3)
    assert set(handles) == {
        "plane",
        "border",
        "axis_x",
        "axis_y",
        "axis_z",
        "rotate_x",
        "rotate_y",
        "rotate_z",
    }
    assert handles["plane"].GetBounds()[3] - handles["plane"].GetBounds()[2] == pytest.approx(5.5)
    origin, normal = move_plane(
        [0, 0, 0], [1, 0, 0], "rotate_z", [[1, 0, 5], [1, 0, -5]], [[0, 1, 5], [0, 1, -5]]
    )
    assert origin == [0, 0, 0]
    assert normal == pytest.approx([0, 1, 0])
    with pytest.raises(ValueError):
        move_plane(origin, normal, "plane", [[0, 0, 1], [0, 0, -1]], [[1, 0, 1], [1, 0, -1]])



def test_vector_magnitude_contour_keeps_computed_scalar():
    """先插值模长与插值向量后求模不同；显示必须消费等值计算标量。"""
    mesh = vtk.vtkImageData()
    mesh.SetDimensions(3, 3, 3)
    array = vtk.vtkDoubleArray()
    array.SetName("v")
    array.SetNumberOfComponents(3)
    for i in range(mesh.GetNumberOfPoints()):
        x, y, z = mesh.GetPoint(i)
        array.InsertNextTuple3(x - 0.8, y - 0.8, z - 0.8)
    mesh.GetPointData().AddArray(array)
    field = {"name": "v", "association": "point", "component": "magnitude"}
    iso = apply_filter(
        mesh, {"type": "isosurface", "parameters": {"field": field, "values": [1.0]}}
    )
    assert iso.GetNumberOfPoints() > 0
    colored = scalar_mesh(iso, field)
    assert colored.GetPointData().GetArray("__vis_scalar").GetRange() == pytest.approx((1, 1))
    assert colored is iso
    different = scalar_mesh(iso, {**field, "component": 0})
    assert different.GetPointData().GetArray("__vis_scalar").GetRange() != (1, 1)



def test_sphere_seed_preview_and_compute_share_points():
    """独立球面点源不能借用进程全局随机状态，使预览和计算错位。"""
    from ai4e_viz.modules.visEngine import build_seed_source

    params = {"seed_type": "sphere", "seeds": 20, "seed_center": [0, 0, 0], "seed_radius": 2}
    first = build_seed_source(params)
    second = build_seed_source(params)
    assert [first.GetPoint(i) for i in range(20)] == [second.GetPoint(i) for i in range(20)]



def test_empty_renderer_is_serialized_with_old_actor_removal():
    """最后对象消失后仍发送背景、相机和旧依赖移除，不能令客户端丢失渲染器。"""
    from ai4e_viz.modules.visPhysField.rendering import install_local_serializers
    from trame_vtk.modules.vtk.serializers.serialize import serialize
    from trame_vtk.modules.vtk.serializers.synchronization_context import SynchronizationContext

    install_local_serializers()
    renderer = vtk.vtkRenderer()
    renderer.SetBackground(0.14, 0.21, 0.29)
    context = SynchronizationContext()
    context.set_new_dependency_list("empty-props", ["deleted-actor"])
    result = serialize(None, renderer, "empty", context, 0)
    assert result is not None
    assert result["properties"]["background"] == (0.14, 0.21, 0.29)
    assert ["removeViewProp", ["instance:${deleted-actor}"]] in result["calls"]
    assert len(result["dependencies"]) == 1



def test_camera_serializer_omits_pose_unless_pushed():
    """官方相机序列化默认带位姿；本地刷新不得在未声明时写出轨道。"""
    from ai4e_viz.modules.visPhysField.rendering import camera_pose_push, install_local_serializers
    from trame_vtk.modules.vtk.serializers.registry import SERIALIZERS
    from trame_vtk.modules.vtk.serializers.synchronization_context import SynchronizationContext

    install_local_serializers()
    camera = vtk.vtkCamera()
    camera.SetPosition(9, 8, 7)
    camera.SetFocalPoint(1, 2, 3)
    serializer = SERIALIZERS[camera.GetClassName()]
    context = SynchronizationContext()
    skipped = serializer(None, camera, "cam", context, 0)
    assert skipped["properties"] == {}
    with camera_pose_push():
        pushed = serializer(None, camera, "cam", context, 0)
    assert list(pushed["properties"]["position"]) == pytest.approx([9, 8, 7])

