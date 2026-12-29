"""本地/远程显示约定：色标手动布局、方向轴相机和角注记不漂移。"""

from types import SimpleNamespace
import pytest

from ai4e_viz.modules.visPhysField.rendering import install_local_serializers
from ai4e_viz.service.rendering import RenderRuntime
from trame_vtk.modules.vtk.serializers.serialize import serialize
from trame_vtk.modules.vtk.serializers.synchronization_context import SynchronizationContext
from .test_headless_workbench import workbench


@pytest.mark.parametrize('style',[
    {'orientation':'horizontal','position':'bottom','title_font_size':22,'label_font_size':17},
    {'orientation':'vertical','position':'right','title_font_size':19,'label_font_size':14},
    {'orientation':'horizontal','position':'custom','x':.2,'y':.3,'title_font_size':16,'label_font_size':13},
])
def test_scalar_bar_serialization_uses_real_layout_and_fonts(workbench, style):
    """序列化不能用vtk.js自动布局吞掉声明，实际VTK方向位置和字体一致。"""
    install_local_serializers()
    workbench.execute({'operation':'display','id':'base-source','view':0,
                       'field':{'name':'temperature'},'color':{'legend_style':style}})
    scene = workbench.scene
    legend = scene.actors[scene.spec['layers'][0]['id']]._legend
    state = serialize(scene.renderers[0],legend,'legend',SynchronizationContext(),0)
    props = state['properties']; x,y = legend.GetPosition()
    assert props['automated'] is False and props['orientation'] == style['orientation']
    assert props['boxPosition'] == pytest.approx([2*x-1,2*y-1])
    assert props['boxSize'] == pytest.approx([2*legend.GetWidth(),2*legend.GetHeight()])
    assert props['axisTextStyle']['fontSize'] == style['title_font_size']
    assert props['tickTextStyle']['fontSize'] == style['label_font_size']
    assert props['axisTextStyle']['fontFamily'] == 'Arial'


def test_orientation_marker_has_real_parallel_camera_and_label_geometry(workbench):
    """方向轴不能掉入默认透视相机；三维文字XYZ均在标记视口内。"""
    install_local_serializers()
    marker = next(renderer for renderer in workbench.scene.decorations if renderer.GetLayer() == 2)
    camera = marker.GetActiveCamera()
    state = serialize(marker,camera,'marker-camera',SynchronizationContext(),0)
    assert state['properties']['parallelProjection'] is True
    assert state['properties']['parallelScale'] == pytest.approx(1.4)
    assert list(state['properties']['position']) == list(camera.GetPosition())
    # VTK轴本体关闭标签，XYZ是跨端均可序列化的独立文本几何。
    actors = marker.GetViewProps(); actors.InitTraversal()
    labels = [actors.GetNextProp() for _ in range(actors.GetNumberOfItems())]
    labels = [actor for actor in labels if hasattr(actor,'_vis_axis_label')]
    assert {actor._vis_axis_label['text'] for actor in labels} == {'X','Y','Z'}
    before = [actor._text_transform.GetMatrix().GetElement(0,0) for actor in labels]
    workbench.scene.renderers[0].GetActiveCamera().Azimuth(40)
    after = [actor._text_transform.GetMatrix().GetElement(0,0) for actor in labels]
    assert after != before
    state = serialize(workbench.scene.window, marker, 'marker', SynchronizationContext(), 0)
    assert {label['text'] for label in state['orientationLabels']} == {'X','Y','Z'}
    for label in state['orientationLabels']:
        assert len(label['basis']) == 9 and label['scale'] == .34


def test_axis_labels_follow_their_own_view_camera(workbench):
    """分窗的相机观察器必须捕获自己的三字母，不能全指向最后一窗。"""
    workbench.execute({'operation':'view_create','view':0,'view_type':'render'})
    markers = [renderer for renderer in workbench.scene.decorations if renderer.GetLayer()==2]
    assert len(markers)==2
    def matrices(marker):
        """仅读每窗三字母的真实矩阵。"""
        props=marker.GetViewProps();props.InitTraversal()
        actors=[props.GetNextProp() for _ in range(props.GetNumberOfItems())]
        return [[actor._text_transform.GetMatrix().GetElement(i,j) for i in range(3) for j in range(3)]
                for actor in actors if hasattr(actor,'_vis_axis_label')]
    before=[matrices(marker) for marker in markers]
    workbench.scene.renderers[0].GetActiveCamera().Azimuth(35)
    after=[matrices(marker) for marker in markers]
    assert before[0]!=after[0] and before[1]==after[1]


@pytest.mark.parametrize('size',[(640,480),(320,600),(1000,300)])
def test_runtime_corner_annotation_reflows_to_actual_window(workbench,size):
    """独立窗口宽高变化后时间角注记保持完整，不能沿旧source宽高比越界。"""
    runtime = RenderRuntime(SimpleNamespace(add_protocol_to_configure=lambda _:None),workbench)
    try:
        entry = runtime.views[0]; entry['window'].SetSize(*size); runtime.sync()
        annotation = next(renderer for renderer in entry['overlays'] if renderer.GetLayer() == 1)
        props = annotation.GetViewProps(); props.InitTraversal()
        corner = next(actor for actor in [props.GetNextProp() for _ in range(props.GetNumberOfItems())]
                      if hasattr(actor,'_vis_corner_text'))
        assert corner._vis_corner_text == 'Static'
        bounds = corner._text_bounds
        pixels = []
        for x in (bounds[0],bounds[1]):
            for y in (bounds[2],bounds[3]):
                point = corner._text_transform.TransformPoint(x,y,0)
                annotation.SetWorldPoint(*point,1); annotation.WorldToDisplay()
                pixels.append(annotation.GetDisplayPoint())
        assert min(point[0] for point in pixels) >= 0
        assert max(point[0] for point in pixels) <= size[0]
        assert min(point[1] for point in pixels) >= 0
        assert max(point[1] for point in pixels) <= size[1]
    finally:
        runtime.close()
