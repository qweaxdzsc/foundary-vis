"""H03迁移准备：保留旧UI科学断言，在无UI统一用例上另行验证。"""

from copy import deepcopy
import csv

import pytest
import vtk
from vtk.util.numpy_support import vtk_to_numpy

from ai4e_viz.modules.visDatasets import describe_physical
from ai4e_viz.modules.visEngine import apply_filter
from ai4e_viz.modules.visPhysField import Scene
from ai4e_viz.modules.visPhysField.producer import capture, produce
from ai4e_viz.modules.visTaskManage import normalize_physical_spec
from .test_headless_workbench import workbench


def create(session, identity='slice', kind='slice', parent='base-source', parameters=None):
    """从真实数据默认值创建对象，所有调用进入同一无UI用例。"""
    session.execute({'operation':'object_create','id':identity,'type':kind,'input':parent,
                     'parameters':parameters or session.defaults(parent,kind)['parameters']})


def test_visibility_is_independent_across_ancestry_and_reopen(workbench):
    """移植独立显隐、三层对象不传播以及固定配置重开断言。"""
    scene = workbench.scene
    create(workbench)
    create(workbench, 'contour', 'contour', 'slice', {'field':{'name':'temperature'},'values':[12]})
    workbench.execute({'operation':'display','id':'slice','view':0,'visible':False})
    assert {layer['input']:layer['visible'] for layer in scene.spec['layers']} == {
        'base-source':True,'slice':False,'contour':True}
    workbench.execute({'operation':'display','id':'base-source','view':0,'visible':False})
    assert scene.spec['layers'][-1]['visible']
    assert scene.datasets['contour'].GetNumberOfPoints() > 0
    fixed = scene.snapshot()['spec']
    scene.apply(fixed)
    assert [layer['visible'] for layer in scene.spec['layers']] == [False,False,True]


def test_display_reuses_mapper_and_invalid_input_rolls_back(workbench):
    """移植云图真实输入、opacity映射复用及非法更新回滚断言。"""
    scene = workbench.scene
    workbench.execute({'operation':'display','id':'base-source','view':0,'field':{'name':'temperature'}})
    actor = scene.actors[scene.spec['layers'][0]['id']]
    mapper = actor.GetMapper(); mesh = mapper.GetInput()
    assert mesh.GetPointData().GetArray('__vis_scalar').GetRange() == (0,24)
    workbench.execute({'operation':'display','id':'base-source','view':0,'style':{'opacity':.3}})
    assert actor.GetMapper() is mapper and mapper.GetInput() is mesh
    assert actor.GetProperty().GetOpacity() == .3
    before = workbench.state()
    with pytest.raises(ValueError):
        workbench.execute({'operation':'display','id':'base-source','view':0,'style':{'opacity':5}})
    assert workbench.state() == before
    assert actor.GetProperty().GetOpacity() == .3


def test_profile_cache_keeps_caller_mutation_out_and_tracks_arrays(workbench, monkeypatch):
    """移植画像复用、返回值隔离以及数组变更后失效断言。"""
    mesh = workbench.scene.datasets['base-source']; original = mesh.GetCell; counts = []
    monkeypatch.setattr(mesh,'GetCell',lambda index:(counts.append(index),original(index))[1])
    first = describe_physical(mesh); counts.clear()
    first['fields'][0]['range'][0] = -999
    assert describe_physical(mesh)['fields'][0]['range'][0] == 0
    assert counts == []
    array = mesh.GetPointData().GetArray('temperature'); array.SetValue(0,-2); array.Modified()
    assert describe_physical(mesh)['fields'][0]['range'][0] == -2


def test_invalid_cut_preserves_result_and_plane_handles(workbench):
    """移植错误法向不破坏已有计算结果或平面辅助几何的断言。"""
    create(workbench)
    workbench.execute({'operation':'preview_update','kind':'slice','input':'base-source',
                       'parameters':{'origin':[2,2,2],'normal':[1,0,0]}})
    scene = workbench.scene; before = workbench.state(); result = scene.datasets['slice']
    handles = list(scene.plane_widget_actors)
    with pytest.raises(ValueError):
        workbench.execute({'operation':'object_update','id':'slice','parameters':{'origin':[2,2,2],'normal':[0,0,0]}})
    assert workbench.state() == before and scene.datasets['slice'] is result
    assert scene.plane_widget_actors == handles


def test_probe_visibility_labels_are_per_view_without_pipeline_rebuild(workbench, monkeypatch):
    """移植Probe真实数值、逐视图点/标签显隐及不重算断言。"""
    scene = workbench.scene
    workbench.execute({'operation':'probe_create','id':'p','input':'base-source','position':[1,1,1],
                       'fields':['point:temperature'],'view':0})
    assert scene.probe_rows['p']['values']['temperature'][0] == pytest.approx(6)
    workbench.execute({'operation':'view_create','view':0})
    monkeypatch.setattr(scene,'apply',lambda *_:pytest.fail('Probe显隐不得重算管线'))
    workbench.execute({'operation':'probe_visibility','id':'p','view':0,'visible':False,'label':False})
    assert not scene.spec['probes'][0]['views']['0']['visible']
    assert scene.spec['probes'][0]['views']['1']['visible']
    assert not scene.spec['probes'][0]['views']['0']['label']
    workbench.execute({'operation':'display','id':'base-source','view':0,'visible':False})
    workbench.execute({'operation':'probe_visibility','id':'p','view':0,'visible':True})
    assert scene.spec['probes'][0]['views']['0']['visible']
    assert not scene.spec['layers'][0]['visible']


@pytest.mark.parametrize('kind',['line','sphere','plane'])
def test_seed_preview_has_no_filter_side_effects(workbench, kind):
    """移植三类流线种子预览的注记归属和不创建计算对象断言。"""
    scene = workbench.scene; before = dict(scene.filter_cache)
    parameters = {**workbench.defaults('base-source','streamline')['parameters'],'seed_type':kind}
    workbench.execute({'operation':'preview_update','kind':'streamline','input':'base-source','parameters':parameters})
    assert scene.preview_actors
    scene.add_annotations()
    assert all(scene.annotation_pool[0].HasViewProp(actor) for actor in scene.preview_actors)
    assert scene.filter_cache == before and len(scene.spec['pipeline']) == 1
    workbench.execute({'operation':'preview_clear'})
    assert not scene.preview_actors


def test_probe_candidate_cancel_never_registers_probe(workbench):
    """移植候选球坐标及取消不留下正式探针断言。"""
    scene = workbench.scene
    for position in ([2,2,2],[1,2,2]):
        workbench.execute({'operation':'preview_update','kind':'probe','input':'base-source','parameters':{'position':position}})
        assert len(scene.preview_actors) == 1
        assert scene.preview_actors[0].GetMapper().GetInput().GetCenter()[0] == pytest.approx(position[0])
        assert scene.spec['probes'] == []
    workbench.execute({'operation':'preview_clear'})
    assert scene.preview_actors == []


@pytest.mark.parametrize('shape',['arrow','cone','line'])
@pytest.mark.parametrize('mode',['constant','vector','scalar'])
def test_glyph_shapes_scaling_spatial_sampling(workbench, shape, mode):
    """移植箭头、圆锥、线与三种缩放模式的真实采样几何断言。"""
    mesh = workbench.scene.datasets['base-source']
    params = {'field':{'name':'velocity'},'scale':.2,'scale_mode':mode,
              'scale_field':{'name':'temperature'},'shape':{'type':shape},
              'sampling':{'mode':'spatial','spacing':2}}
    result = apply_filter(mesh,{'type':'glyph','parameters':params})
    assert result.GetNumberOfPoints() > 0
    assert len(result._vis_sampled_ids) == 27 and len(set(result._vis_sampled_ids)) == 27
    again = apply_filter(mesh,{'type':'glyph','parameters':params})
    assert again._vis_sampled_ids == result._vis_sampled_ids
    assert mesh.GetPointData().GetArray('__vis_glyph_scale') is None


def test_legend_background_and_scalar_range_persist_in_spec(workbench):
    """移植色标样式、范围和背景写入、显示对象身份及重开断言。"""
    scene = workbench.scene
    workbench.execute({'operation':'display','id':'base-source','view':0,'field':{'name':'temperature'},
                       'color':{'range':[2,10],'legend_style':{'position':'custom','orientation':'horizontal','title_font_size':22,'x':.1}}})
    actor = scene.actors[scene.spec['layers'][0]['id']]; mapper = actor.GetMapper()
    assert mapper.GetScalarRange() == (2,10)
    assert actor._legend.GetTitleTextProperty().GetFontSize() == 22
    assert actor._legend.GetOrientation() == 0
    renderer = scene.renderers[0]; camera = renderer.GetActiveCamera()
    workbench.execute({'operation':'view_update','view':0,'settings':{'background':[16/255,32/255,48/255]}})
    assert scene.renderers[0] is renderer and renderer.GetActiveCamera() is camera
    assert renderer.GetBackground() == pytest.approx([16/255,32/255,48/255])
    restored = Scene(scene.bindings,scene.snapshot()['spec'])
    try:
        assert restored.spec['layers'][0]['color']['range'] == [2,10]
        assert restored.renderers[0].GetBackground() == pytest.approx([16/255,32/255,48/255])
    finally:
        restored.close()


@pytest.mark.parametrize('changes',[{'background':[2,0,0]},{'background':[0,0]}])
def test_invalid_background_is_rejected(workbench,changes):
    """移植背景RGB维度和范围校验断言。"""
    spec = deepcopy(workbench.scene.spec); spec['views'][0].update(changes)
    with pytest.raises(ValueError,match='background'):
        normalize_physical_spec(spec)


def test_transparent_png_reads_real_alpha_and_video_rejects_transparency(workbench,tmp_path):
    """移植真实透明PNG读回和视频透明限制断言。"""
    path = tmp_path/'transparent.png'; scene = workbench.scene
    capture(scene,path,320,240,True)
    reader = vtk.vtkPNGReader(); reader.SetFileName(str(path)); reader.Update()
    pixels = vtk_to_numpy(reader.GetOutput().GetPointData().GetScalars())
    assert pixels.shape[1] == 4 and pixels[:,3].min() == 0 and pixels[:,3].max() > 0
    with pytest.raises(ValueError,match='transparent_format'):
        produce(scene.bindings,scene.snapshot()['spec'],{'format':'mp4','transparent_background':True},tmp_path)


def test_chart_axis_csv_and_line_sampling_stay_consistent(workbench,tmp_path):
    """移植线段点数、弧长、图表窗口、换轴不重算及CSV读回断言。"""
    create(workbench,'line','plot_over_line',parameters={'point1':[0,2,2],'point2':[4,2,2],'resolution':11})
    scene = workbench.scene; mesh = scene.datasets['line']; rows = mesh._vis_line_rows
    assert mesh.GetNumberOfPoints() == 11 and len(rows) == 11
    assert rows[0]['distance'] == 0 and rows[-1]['distance'] == 4 and rows[5]['distance'] == 2
    assert all(rows[index]['distance'] <= rows[index+1]['distance'] for index in range(10))
    assert any(view.get('type') == 'line_chart' for view in scene.spec['views'])
    workbench.execute({'operation':'chart_update','id':'line','chart':{'x_array':'index','y_arrays':['point:temperature','Points_Z']}})
    assert scene.datasets['line'] is mesh and mesh._vis_line_rows is rows
    chart = workbench.query({'operation':'chart_data','id':'line'})
    assert chart['headers'] == ['index','point:temperature','Points_Z']
    assert chart['body'][1][0] == 1 and len(chart['body'][0]) == 3
    output = tmp_path/'out'; output.mkdir()
    files = produce(scene.bindings,scene.snapshot()['spec'],chart['export_options'],output)
    with files[0].open() as stream:
        reader = csv.DictReader(stream); assert reader.fieldnames == chart['headers']
        assert len(list(reader)) == 11


def test_line_sampling_at_four_render_views_preserves_windows(workbench):
    """四个真实渲染窗已满时仍能线采样，首次及重复Apply不创建第五窗或覆盖原窗。"""
    for _ in range(3):
        workbench.execute({'operation':'view_create','view':0})
    scene = workbench.scene
    before = scene.snapshot()['spec']
    renderers = list(scene.renderers)
    cameras = [renderer.GetActiveCamera() for renderer in renderers]
    source = scene.datasets['base-source']
    parameters = {'point1':[0,2,2],'point2':[4,2,2],'resolution':5}
    create(workbench,'full-line','plot_over_line',parameters=parameters)
    for resolution in (5,9):
        if resolution == 9:
            workbench.execute({'operation':'object_update','id':'full-line',
                               'parameters':{**parameters,'resolution':resolution}})
        spec = scene.snapshot()['spec']
        assert len(spec['views']) == 4
        assert spec['views'] == before['views'] and spec['layout'] == before['layout']
        assert scene.renderers == renderers
        assert [renderer.GetActiveCamera() for renderer in scene.renderers] == cameras
        assert scene.datasets['base-source'] is source
        assert scene.datasets['full-line'].GetNumberOfPoints() == resolution
        chart = workbench.query({'operation':'chart_data','id':'full-line'})
        assert len(chart['body']) == resolution
        assert chart['body'][0][1] == pytest.approx(10)
        assert chart['body'][-1][1] == pytest.approx(14)


def test_source_chart_update_syncs_every_bound_view_and_preserves_other_sources(workbench):
    """源级轴更新同步所有引用窗，显式单窗覆盖隔离且下一次源级更新重新统一。"""
    from ai4e_viz.modules.visPhysField.workbench import WorkbenchSession
    parameters = {'point1':[0,2,2],'point2':[4,2,2],'resolution':9}
    create(workbench,'line-a','plot_over_line',parameters=parameters)
    create(workbench,'line-b','plot_over_line',parameters=parameters)
    scene = workbench.scene
    default_a = {'source':'line-a','x_array':'arc_length','y_arrays':['point:temperature']}
    default_b = {'source':'line-b','x_array':'arc_length','y_arrays':['point:temperature']}
    workbench.execute({'operation':'view_update','view':1,'settings':{'chart':default_a}})
    workbench.execute({'operation':'view_create','view':0,'view_type':'line_chart',**default_a})
    workbench.execute({'operation':'view_create','view':0,'view_type':'line_chart',**default_b})
    mesh = scene.datasets['line-a']; rows = mesh._vis_line_rows
    changed = {'x_array':'index','y_arrays':['point:temperature','Points_Z']}
    result = workbench.execute({'operation':'chart_update','id':'line-a','view':0,'chart':changed})
    charts = {view['id']:view['chart'] for view in result['spec']['views'] if view.get('type') == 'line_chart'}
    assert charts[1] == charts[2] == {'source':'line-a',**changed}
    assert charts[3] == default_b
    assert scene.datasets['line-a'] is mesh and mesh._vis_line_rows is rows
    for view in (1,2):
        data = workbench.query({'operation':'chart_data','id':'line-a','chart':charts[view]})
        assert data['headers'] == ['index','point:temperature','Points_Z']
        assert [row[0] for row in data['body']] == list(range(9))
    override = {'source':'line-a','x_array':'Points_X','y_arrays':['Points_Z']}
    workbench.execute({'operation':'view_update','view':2,'settings':{'chart':override}})
    assert scene.spec['pipeline'][-2]['chart'] == changed
    assert scene.spec['views'][1]['chart'] == charts[1]
    assert scene.spec['views'][2]['chart'] == override
    assert scene.spec['views'][3]['chart'] == default_b
    assert scene.datasets['line-a'] is mesh and mesh._vis_line_rows is rows
    restored_scene = Scene(scene.bindings,scene.snapshot()['spec'])
    restored = WorkbenchSession(restored_scene)
    try:
        restored_chart = restored_scene.spec['views'][2]['chart']
        assert restored_chart == override
        assert restored.query({'operation':'chart_data','id':'line-a','chart':restored_chart})['headers'] == ['Points_X','Points_Z']
    finally:
        restored_scene.close()
    before = workbench.state()
    for command in (
        {'operation':'chart_update','id':'line-a','view':999,'chart':changed},
        {'operation':'chart_update','id':'line-a','view':0,'chart':{'x_array':'invalid','y_arrays':[]}},
    ):
        with pytest.raises(ValueError):
            workbench.execute(command)
        assert workbench.state() == before
    unified = {'x_array':'arc_length','y_arrays':['point:temperature']}
    workbench.execute({'operation':'chart_update','id':'line-a','view':0,'chart':unified})
    assert scene.spec['views'][1]['chart'] == scene.spec['views'][2]['chart'] == {'source':'line-a',**unified}
    assert scene.spec['views'][3]['chart'] == default_b
    assert scene.datasets['line-a'] is mesh and mesh._vis_line_rows is rows
