"""独立Scene多视图、布局、颜色及相机联动的原有科学门禁。"""

from copy import deepcopy
import vtk
import pytest
from ai4e_viz.modules.dataAssets import source_fingerprint
from ai4e_viz.modules.visPhysField import default_spec
from ai4e_viz.modules.visPhysField.scene import Scene


def test_layers_views_and_shared_camera(tmp_path):
    source = vtk.vtkRTAnalyticSource(); source.SetWholeExtent(-3,3,-3,3,-3,3); source.Update()
    path = tmp_path/'volume.vti'
    writer = vtk.vtkXMLImageDataWriter(); writer.SetInputData(source.GetOutput()); writer.SetFileName(str(path)); writer.Write()
    ref = {'asset_id':'a','revision':source_fingerprint(path)}
    spec = default_spec([{'id':'a','ref':ref}, {'id':'b','ref':{**ref,'asset_id':'b'}}])
    from ai4e_viz.modules.visTaskManage import balanced_layout
    spec['layout'] = balanced_layout([0,1])
    spec['views'] = [{'id':0},{'id':1}]
    spec['layers'][1].update(view=1, visible=False)
    spec['layers'][0].update(field={'name':'RTData'}, color={'preset':'coolwarm','bands':8,'range':[30,270]}, style={'opacity':.5,'mode':'surface_edges'})
    scene = Scene([{'ref':ref,'path':str(path)}, {'ref':{**ref,'asset_id':'b'},'path':str(path)}], spec)
    try:
        assert len(scene.renderers) == 2
        assert not scene.actors['layer-b'].GetVisibility()
        assert scene.actors['layer-a'].GetProperty().GetOpacity() == .5
        assert scene.actors['layer-a'].GetMapper().GetLookupTable().GetNumberOfTableValues() == 8
        linked = deepcopy(spec); linked['link_groups']=[{'views':[0,1]}]
        scene.apply(linked)
        assert scene.renderers[0].GetActiveCamera() is scene.renderers[1].GetActiveCamera()
        assert scene.snapshot()["camera_link_notice"] == ""
        mixed = deepcopy(linked)
        mixed['sources'][0]['coordinate_space'] = {'id': 'frame-a', 'unit': 'm'}
        mixed['sources'][1]['coordinate_space'] = {'id': 'frame-b', 'unit': 'mm'}
        scene.apply(mixed)
        assert scene.renderers[0].GetActiveCamera() is scene.renderers[1].GetActiveCamera()
        assert 'm' in scene.snapshot()['camera_link_notice'] and 'mm' in scene.snapshot()['camera_link_notice']
        bad = deepcopy(linked)
        bad['link_groups'] = [{'views': [0, 99]}]
        with pytest.raises(ValueError, match='invalid_camera_link'):
            scene.apply(bad)
        four=deepcopy(linked)
        four['views']=[{'id':i} for i in range(4)]
        four['layout']=balanced_layout([0,1,2,3])
        scene.apply(four)
        assert len(scene.renderers)==4
        bad=deepcopy(linked);bad['layers'][0]['style']['opacity']=2
        with pytest.raises(ValueError, match='opacity'):
            scene.apply(bad)
        assert scene.actors['layer-a'].GetProperty().GetOpacity()==.5
    finally:
        scene.close()



def test_window_tab_layout_sequence():
    """新增窗口按 1 全幅、2 横排、3 上二下一、4 田字格排列。"""
    from ai4e_viz.modules.visTaskManage import balanced_layout, layout_rectangles, view_overlay_frames

    one = layout_rectangles(balanced_layout([0]))
    assert one[0] == (0.0, 0.0, 1.0, 1.0)
    two = layout_rectangles(balanced_layout([0, 1]))
    assert two[0][2] == pytest.approx(0.5)
    assert two[1][0] == pytest.approx(0.5)
    three = layout_rectangles(balanced_layout([0, 1, 2]))
    assert three[0][1] == pytest.approx(0.5)
    assert three[1][1] == pytest.approx(0.5)
    assert three[2] == pytest.approx((0.0, 0.0, 1.0, 0.5))
    four = layout_rectangles(balanced_layout([0, 1, 2, 3]))
    assert four[0][2] == pytest.approx(0.5) and four[0][1] == pytest.approx(0.5)
    assert four[3][0] == pytest.approx(0.5) and four[3][3] == pytest.approx(0.5)
    frames = view_overlay_frames(balanced_layout([0, 1, 2]), [{"id": i, "name": f"RenderView{i + 1}"} for i in range(3)])
    assert frames[2]["name"] == "RenderView3"
    assert frames[2]["view_type"] == "render"
    assert frames[2]["css"].startswith("left:0.0000%;top:50.0000%;")
    chart_frames = view_overlay_frames(
        balanced_layout([0, 1]),
        [{"id": 0, "name": "RenderView1"}, {"id": 1, "name": "LineChartView2", "type": "line_chart"}],
    )
    assert chart_frames[1]["view_type"] == "line_chart"



def test_create_view_links_all_windows(tmp_path):
    """已开启联动时新增窗口必须加入全体相机组。"""
    source = vtk.vtkRTAnalyticSource(); source.SetWholeExtent(-3,3,-3,3,-3,3); source.Update()
    path = tmp_path/'volume.vti'
    writer = vtk.vtkXMLImageDataWriter(); writer.SetInputData(source.GetOutput()); writer.SetFileName(str(path)); writer.Write()
    ref = {'asset_id':'a','revision':source_fingerprint(path)}
    spec = default_spec([{'id':'a','ref':ref}])
    scene = Scene([{'ref':ref,'path':str(path)}], spec)
    try:
        scene.command({"operation": "view_create", "view": 0})
        scene.command({"operation": "link_views", "views": [0, 1]})
        scene.command({"operation": "view_create", "view": 0})
        assert scene.spec["link_groups"][0]["views"] == [0, 1, 2]
        assert scene.renderers[0].GetActiveCamera() is scene.renderers[2].GetActiveCamera()
        scene.command({"operation": "view_create", "view": 2})
        assert scene.spec["link_groups"][0]["views"] == [0, 1, 2, 3]
        assert len(scene.renderers) == 4
    finally:
        scene.close()

