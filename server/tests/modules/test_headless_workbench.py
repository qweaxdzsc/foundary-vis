"""统一无界面用例的真实VTK结果、修订、防重和科学事实回归。"""

from copy import deepcopy
import json
import pytest
import vtk
from ai4e_viz.modules.dataAssets import source_fingerprint
from ai4e_viz.modules.visPhysField import Scene, default_spec
from ai4e_viz.modules.visPhysField.workbench import WorkbenchSession
from ai4e_viz.modules.visPhysField.contracts import SessionCommand, SessionQuery


@pytest.fixture
def workbench(tmp_path):
    """建立温度=x+2y+3z和常向量的解析真实数据。"""
    grid = vtk.vtkImageData()
    grid.SetDimensions(5, 5, 5)
    scalar = vtk.vtkDoubleArray(); scalar.SetName('temperature')
    vector = vtk.vtkDoubleArray(); vector.SetName('velocity'); vector.SetNumberOfComponents(3)
    for i in range(grid.GetNumberOfPoints()):
        x, y, z = grid.GetPoint(i)
        scalar.InsertNextValue(x+2*y+3*z)
        vector.InsertNextTuple3(1, .25, .1)
    grid.GetPointData().AddArray(scalar); grid.GetPointData().AddArray(vector)
    path = tmp_path/'field.vti'
    writer = vtk.vtkXMLImageDataWriter(); writer.SetInputData(grid); writer.SetFileName(str(path)); writer.Write()
    ref = {'asset_id': 'field', 'revision': source_fingerprint(path)}
    scene = Scene([{'ref': ref, 'path': str(path)}], default_spec([{'id': 'source', 'ref': ref}]))
    session = WorkbenchSession(scene)
    try:
        yield session
    finally:
        scene.close()


def test_v2_revision_idempotency_and_failed_apply(workbench):
    """同身份重试无副作用，冲突与失败不改变场景修订。"""
    command = {'operation': 'session_command', 'request_id': 'first', 'expected_scene_revision': 0,
               'command': {'operation': 'object_rename', 'id': 'base-source', 'name': '云图'}}
    first = workbench.execute(command)
    assert first['scene_revision'] == 1
    assert workbench.execute(command) == first
    with pytest.raises(ValueError, match='request_id_conflict'):
        workbench.execute({**command, 'command': {**command['command'], 'name': 'different'}})
    with pytest.raises(ValueError, match='scene_revision_conflict'):
        workbench.execute({**command, 'request_id': 'second'})
    before = workbench.state()
    with pytest.raises(ValueError):
        workbench.execute({'operation': 'object_create', 'input': 'base-source', 'type': 'slice', 'parameters': {'normal': [0, 0, 0]}})
    assert workbench.state() == before
    assert workbench.execute({'operation': 'request_status', 'request_id': 'first'})['status'] == 'completed'
    assert workbench.execute({'operation': 'request_status', 'request_id': 'unknown'}) == {'status': 'unknown'}


def test_response_cache_expiry_prevents_reexecution_and_distinguishes_unknown(workbench):
    """越过128条响应边界后旧请求明确expired，相同重放与换内容复用分别拒绝且不再执行。"""
    original = {'operation':'session_command','request_id':'retired-rename','expected_scene_revision':0,
                'command':{'operation':'object_rename','id':'base-source','name':'已提交名称'}}
    committed = workbench.execute(original)
    assert committed['scene_revision'] == 1
    for index in range(127):
        workbench.execute({'operation':'session_command','request_id':f'cache-query-{index}',
                           'command':{'operation':'snapshot'}})
    assert workbench.execute({'operation':'request_status','request_id':original['request_id']})['status'] == 'completed'
    workbench.execute({'operation':'session_command','request_id':'cache-overflow','command':{'operation':'snapshot'}})
    assert workbench.execute({'operation':'request_status','request_id':original['request_id']}) == {'status':'expired'}
    assert workbench.execute({'operation':'request_status','request_id':'never-seen'}) == {'status':'unknown'}
    assert workbench.execute({'operation':'request_status','request_id':'cache-overflow'})['status'] == 'completed'
    before = workbench.state()
    # 即使客户端更新expected修订，也不能把过期身份当新请求再次执行。
    with pytest.raises(ValueError,match='^request_result_expired_conflict$'):
        workbench.execute({**original,'expected_scene_revision':before['scene_revision']})
    assert workbench.state() == before
    with pytest.raises(ValueError,match='^request_id_conflict$'):
        workbench.execute({**original,'command':{**original['command'],'name':'不应出现的名称'}})
    assert workbench.state() == before
    unknown = workbench.execute({**original,'request_id':'never-seen','expected_scene_revision':1,
                                'command':{**original['command'],'name':'真正的新请求'}})
    assert unknown['scene_revision'] == 2 and unknown['event_seq'] == before['event_seq']+1
    assert workbench.execute({'operation':'request_status','request_id':'never-seen'})['status'] == 'completed'


def test_defaults_all_scientific_tools_use_real_bounds(workbench):
    """默认值来源唯一且可实际创建相应VTK结果。"""
    for kind in ['slice', 'clip', 'glyph', 'streamline', 'isosurface', 'plot_over_line']:
        defaults = workbench.query({'operation': 'object_defaults', 'input': 'base-source', 'type': kind})
        assert defaults['bounds'] == [0, 4, 0, 4, 0, 4]
        assert defaults['available']
        workbench.execute({'operation': 'object_create', 'input': 'base-source', 'id': kind, 'type': kind, 'parameters': defaults['parameters']})
        assert workbench.scene.datasets[kind].GetNumberOfPoints() > 0
    assert any(v.get('type') == 'line_chart' for v in workbench.scene.spec['views'])
    # 等高线在切面上，云图仅改变着色，不生成等值几何。
    d = workbench.defaults('slice', 'contour')
    workbench.execute({'operation': 'object_create', 'input': 'slice', 'id': 'contour', 'type': 'contour', 'parameters': d['parameters']})
    assert workbench.scene.datasets['contour'].GetNumberOfLines() > 0
    mesh = workbench.scene.datasets['base-source']
    workbench.execute({'operation': 'display', 'id': 'base-source', 'view': 0, 'field': {'name': 'temperature'}})
    assert workbench.scene.datasets['base-source'] is mesh


def test_field_range_probe_line_table_and_chart(workbench):
    """场范围、点插值、线采样和图表CSV共享解析数值。"""
    info = workbench.query({'operation': 'field_info', 'input': 'base-source', 'field': {'name': 'temperature'}})
    assert info['range'] == [0, 24]
    rows = workbench.query({'operation': 'probe', 'input': 'base-source', 'positions': [[1, 1, 1]]})['rows']
    assert rows[0]['values']['temperature'][0] == pytest.approx(6)
    params = {'point1': [0, 1, 1], 'point2': [4, 1, 1], 'resolution': 5}
    workbench.execute({'operation': 'object_create', 'id': 'line', 'input': 'base-source', 'type': 'plot_over_line', 'parameters': params})
    chart = workbench.query({'operation': 'chart_data', 'id': 'line', 'chart': {'x_array': 'Points_X', 'y_arrays': ['point:temperature']}})
    assert len(chart['body']) == 5
    assert [row[1] for row in chart['body']] == pytest.approx([5, 6, 7, 8, 9])
    workbench.execute({'operation': 'chart_update', 'id': 'line', 'chart': {'x_array': 'index', 'y_arrays': ['point:temperature']}})
    with pytest.raises(ValueError, match='invalid_chart_axis'):
        workbench.execute({'operation': 'chart_update', 'id': 'line', 'chart': {'x_array': 'made_up', 'y_arrays': []}})


def test_probe_default_and_selected_values_are_the_same_in_label_and_query(workbench):
    """默认一个标量；标签、侧栏和显式查询不泄露未选物理量，空选择保持空。"""
    fields = workbench.defaults('base-source', 'probe')['parameters']['fields']
    assert fields == ['point:temperature']
    workbench.execute({'operation':'probe_create','id':'probe-selected','input':'base-source',
                       'position':[1,1,1],'fields':fields})
    row = workbench.scene.probe_rows['probe-selected']
    assert row['fields'] == {'point:temperature':[6]}
    for selected in [fields, ['point:velocity'], []]:
        workbench.execute({'operation':'probe_update','id':'probe-selected','fields':selected})
        row = workbench.scene.probe_rows['probe-selected']
        queried = workbench.query({'operation':'probe','input':'base-source','positions':[[1,1,1]],'fields':selected})['rows'][0]
        assert set(row['fields']) == set(queried['fields']) == set(queried['values']) == set(selected)
    # 未传字段的脚本调用保留原全字段查询契约；域外仍为无效。
    assert len(workbench.query({'operation':'probe','input':'base-source','positions':[[1,1,1]]})['rows'][0]['fields']) == 2
    assert not workbench.query({'operation':'probe','input':'base-source','positions':[[100,1,1]],'fields':fields})['rows'][0]['valid']


@pytest.mark.parametrize('kind',['line','sphere','plane','surface'])
def test_seed_preview_has_shape_and_real_integration_points_without_integrating(workbench, kind):
    """四类种子同时交付形状和真实采样点，刷新不积分、不提交草稿。"""
    workbench.execute({'operation':'object_create','id':'seed-face','input':'base-source','type':'slice',
                       'parameters':{'origin':[1,1,1],'normal':[1,0,0]}})
    scene = workbench.scene
    params = {**workbench.defaults('base-source','streamline')['parameters'],'seed_type':kind,'seeds':8,
              'seed_surface':{'kind':'object','id':'seed-face'}}
    before = deepcopy(scene.spec);cache = dict(scene.filter_cache);revision=workbench.scene_revision
    workbench.execute({'operation':'preview_update','kind':'streamline','input':'base-source','parameters':params})
    assert len(scene.preview_actors) == 2
    meshes = [actor.GetMapper().GetInput() for actor in scene.preview_actors]
    assert any(mesh.GetNumberOfVerts() == 8 for mesh in meshes)
    assert any(mesh.GetNumberOfLines()+mesh.GetNumberOfPolys() > 0 for mesh in meshes)
    workbench.execute({'operation':'preview_update','kind':'streamline','input':'base-source','parameters':{**params,'seeds':5}})
    assert len(scene.preview_actors) == 2
    assert any(actor.GetMapper().GetInput().GetNumberOfVerts() == 5 for actor in scene.preview_actors)
    assert scene.spec == before and scene.filter_cache == cache and workbench.scene_revision == revision
    workbench.execute({'operation':'preview_clear'})
    assert not scene.preview_actors


def test_line_preview_draws_endpoints_without_sampling_or_committing(workbench):
    """线预览只有几何，两端及隐藏更新不创建采样结果或正式修订。"""
    scene=workbench.scene;before=deepcopy(scene.spec);cache=dict(scene.filter_cache)
    params={'point1':[0,1,1],'point2':[4,1,1],'resolution':1000}
    workbench.execute({'operation':'preview_update','kind':'plot_over_line','input':'base-source','parameters':params})
    assert len(scene.preview_actors)==2
    assert scene.preview_actors[0].GetMapper().GetInput().GetNumberOfLines()==1
    assert scene.preview_actors[1].GetMapper().GetInput().GetNumberOfVerts()==2
    assert scene.spec==before and scene.filter_cache==cache and workbench.scene_revision==0
    workbench.execute({'operation':'preview_clear'})
    assert not scene.preview_actors


def test_applied_seed_preview_replaces_only_its_own_seed_and_restores_visibility(workbench):
    """新种子不能叠旧形状；关闭后遵守最新显隐，不影响其他流线或科学修订。"""
    params=workbench.defaults('base-source','streamline')['parameters']
    for identity in ['flow-a','flow-b']:
        workbench.execute({'operation':'object_create','id':identity,'type':'streamline','input':'base-source','parameters':params})
    workbench.execute({'operation':'view_create','view':0})
    scene=workbench.scene;layers={layer['input']:layer for layer in scene.spec['layers'] if layer['view']==0}
    other_view=next(layer for layer in scene.spec['layers'] if layer['input']=='flow-a' and layer['view']==1)
    before=deepcopy(scene.spec);revision=workbench.scene_revision
    workbench.execute({'operation':'preview_update','kind':'streamline','id':'flow-a','input':'base-source',
                       'parameters':{**params,'seed_type':'sphere'}})
    assert not any(actor.GetVisibility() for actor in scene.seed_actors[layers['flow-a']['id']])
    assert all(actor.GetVisibility() for actor in scene.seed_actors[layers['flow-b']['id']])
    assert all(actor.GetVisibility() for actor in scene.seed_actors[other_view['id']])
    assert scene.actors[layers['flow-a']['id']].GetVisibility()
    assert scene.spec==before and workbench.scene_revision==revision
    workbench.execute({'operation':'preview_clear'})
    assert all(actor.GetVisibility() for actor in scene.seed_actors[layers['flow-a']['id']])
    workbench.execute({'operation':'display','id':'flow-a','view':0,'helpers':{'seeds_visible':False}})
    workbench.execute({'operation':'preview_update','kind':'streamline','id':'flow-a','input':'base-source','parameters':params})
    workbench.execute({'operation':'preview_clear'})
    assert not any(actor.GetVisibility() for actor in scene.seed_actors[layers['flow-a']['id']])
    # 换着色字段也不能复活独立关闭的正式种子。
    workbench.execute({'operation':'display','id':'flow-a','view':0,'field':{'name':'temperature'}})
    assert not any(actor.GetVisibility() for actor in scene.seed_actors[layers['flow-a']['id']])


@pytest.mark.parametrize('selected',[['point:temperature'],[]])
def test_probe_csv_and_reopen_keep_selected_fields(workbench, tmp_path, selected):
    """保存重开及CSV消费同一字段清单，不再次导出全部物理量。"""
    import csv
    from ai4e_viz.modules.visPhysField.producer import produce
    scene=workbench.scene
    workbench.execute({'operation':'probe_create','id':'saved-point','input':'base-source',
                       'position':[1,1,1],'fields':selected})
    saved=json.loads(json.dumps(scene.spec))
    reopened=Scene(scene.bindings,saved)
    try:
        assert set(reopened.probe_rows['saved-point']['fields'])==set(selected)
    finally:
        reopened.close()
    output=produce(scene.bindings,saved,{'format':'csv','operation':'probe','input':'base-source',
                   'positions':[[1,1,1],[100,1,1]],'fields':selected},tmp_path)[0]
    with output.open(newline='') as stream:
        rows=list(csv.DictReader(stream))
    assert list(rows[0])==['time','x','y','z','valid',*selected]
    assert rows[1]['valid']=='False'
    if selected:
        assert rows[0]['point:temperature']=='6.0' and rows[1]['point:temperature']==''


def test_preview_presentation_and_camera_do_not_commit_science(workbench):
    """拖动预览和相机不增加科学修订或修改正式参数。"""
    before = deepcopy(workbench.scene.spec)
    filters = dict(workbench.scene.filter_cache)
    preview = workbench.execute({'operation': 'preview_update', 'kind': 'slice', 'input': 'base-source', 'view': 0, 'parameters': {'origin': [2, 2, 2], 'normal': [1, 0, 0]}})
    assert preview['plane_widget']['visible']
    assert len(preview['plane_widget']['hit_geometry']) == 6
    assert workbench.scene.spec == before and workbench.scene.filter_cache == filters
    workbench.execute({'operation': 'preview_clear'})
    assert not workbench.scene.plane_widget_handles
    workbench.execute({'operation': 'camera', 'direction': '+x'})
    assert workbench.scene_revision == 0 and workbench.presentation_revision == 3
    assert workbench.execute({'operation': 'visibility', 'visible': False}) == {'visible': False}


def test_hover_highlights_only_real_handle_without_filter_or_spec_change(workbench):
    """真实命中高亮只属预览，不污染法向、正式配置或计算缓存。"""
    scene = workbench.scene; before = deepcopy(scene.spec); cache = dict(scene.filter_cache)
    parameters = {'origin':[2,2,2],'normal':[1,0,0],'handle_hover':'axis_x'}
    workbench.execute({'operation':'preview_update','kind':'slice','input':'base-source','parameters':parameters})
    selected = next(actor for actor in scene.plane_widget_actors if actor._plane_handle == 'axis_x')
    assert selected.GetProperty().GetColor() == (1,1,.15)
    assert scene.spec == before and scene.filter_cache == cache
    workbench.execute({'operation':'preview_update','kind':'slice','input':'base-source','parameters':{**parameters,'handle_hover':None}})
    selected = next(actor for actor in scene.plane_widget_actors if actor._plane_handle == 'axis_x')
    assert selected.GetProperty().GetColor() != (1,1,.15)


def test_transport_forbids_unknown_fields_and_internal_commands():
    """边界模型拒绝拼错字段和冒充受控来源绑定。"""
    with pytest.raises(ValueError):
        SessionCommand(context_id='ctx', command={'operation': 'snapshot'}, protocol_version=2)
    with pytest.raises(ValueError):
        SessionCommand(context_id='ctx', command={'operation': 'append_sources'})
    with pytest.raises(ValueError):
        SessionQuery(context_id='ctx', query={'operation': 'object_delete', 'id': 'x'})
    with pytest.raises(ValueError):
        SessionQuery(context_id='ctx', query={'operation': 'snapshot', 'unexpected': 1})


@pytest.mark.parametrize('ray',[
    [{'0':0,'1':0,'2':1},{'0':0,'1':0,'2':-1}],
    [[0,0],[0,0,-1]], [[0,0,float('nan')],[0,0,-1]],
    [[0,0,1],[0,0,float('inf')]],
])
def test_bad_plane_rays_are_rejected_at_transport_and_numeric_kernel(ray):
    """typed-array对象、坏维度和非有限坐标在传输及纯几何边界均明确拒绝。"""
    from ai4e_viz.modules.visPhysField.contracts import Version2SessionCommand
    from ai4e_viz.modules.visEngine import move_plane
    command = {'operation':'plane_drag','origin':[0,0,0],'normal':[1,0,0],
               'handle':'axis_x','start':ray,'end':[[0,0,2],[0,0,-2]]}
    with pytest.raises(ValueError):
        Version2SessionCommand.model_validate({'context_id':'ctx','protocol_version':2,'request_id':'invalid','command':command})
    with pytest.raises(ValueError,match='invalid_pick_ray'):
        move_plane([0,0,0],[1,0,0],'axis_x',ray,[[0,0,2],[0,0,-2]])


def test_csv_export_reconstructs_fixed_source_and_rejects_forgery(workbench, tmp_path):
    """统一输出以固定采样对象重建，不能导出任意客户端表格。"""
    import csv
    from ai4e_viz.modules.visPhysField.producer import produce
    workbench.execute({'operation': 'object_create', 'id': 'line', 'input': 'base-source', 'type': 'plot_over_line',
                       'parameters': {'point1': [0,1,1], 'point2': [4,1,1], 'resolution': 5}})
    chart = workbench.query({'operation': 'chart_data', 'id': 'line', 'chart': {'x_array': 'Points_X', 'y_arrays': ['point:temperature']}})
    output = tmp_path/'output'; output.mkdir()
    files = produce(workbench.scene.bindings, workbench.scene.snapshot()['spec'], chart['export_options'], output)
    with files[0].open() as stream:
        rows = list(csv.reader(stream))
    assert [float(row[1]) for row in rows[1:]] == pytest.approx([5,6,7,8,9])
    malicious = {**chart['export_options'], 'chart': {'headers': chart['headers'], 'body': [[0,999]]}}
    with pytest.raises(ValueError, match='line_chart_data_conflict'):
        produce(workbench.scene.bindings, workbench.scene.snapshot()['spec'], malicious, output)


def test_unified_playback_step_reverse_hide_stop_and_missing_frames(tmp_path):
    """没有PythonUI定时器也能按真实时间播放并保留缺帧语义。"""
    frames = []
    for time in range(3):
        grid = vtk.vtkImageData(); grid.SetDimensions(3,3,3)
        field = vtk.vtkDoubleArray(); field.SetName('t')
        for _ in range(27): field.InsertNextValue(time)
        grid.GetPointData().AddArray(field)
        path = tmp_path/f'{time}.vti'
        writer = vtk.vtkXMLImageDataWriter(); writer.SetInputData(grid); writer.SetFileName(str(path)); writer.Write()
        frames.append({'time': float(time), 'path': str(path), 'revision': source_fingerprint(path)})
    ref = {'asset_id': 'series', 'revision': frames[0]['revision']}
    scene = Scene([{'ref':ref,'path':frames[0]['path'],'frames':frames}], default_spec([{'id':'s','ref':ref}]))
    session = WorkbenchSession(scene)
    try:
        session.execute({'operation':'playback','action':'step','direction':1})
        assert scene.spec['time']['value'] == 1
        assert session.scene_revision == 1
        session.execute({'operation':'playback','action':'play','direction':-1})
        session.tick()
        assert scene.spec['time']['value'] == 0
        session.execute({'operation':'visibility','visible':False})
        assert not session.presentation['playing']
        session.execute({'operation':'time','value':2})
        session.execute({'operation':'playback','action':'stop'})
        assert scene.spec['time']['value'] == 0
        result = session.execute({'operation':'time','value':.5})
        assert result['missing'] == ['s','base-s']
    finally:
        scene.close()


def test_every_public_v2_command_runs_through_one_authoritative_session(workbench):
    """公开判别联合每一操作均经真实场景执行，并检查拒绝夹带字段及安全重试。"""
    from ai4e_viz.modules.visPhysField.contracts import Version2SessionCommand, _OPERATIONS
    binding = workbench.scene.bindings[0]
    binding['frames'] = [{'time':float(time),'path':binding['path'],'revision':binding['ref']['revision']} for time in range(2)]
    commands = [
        {'operation':'snapshot'},
        {'operation':'apply','spec':workbench.scene.snapshot()['spec']},
        {'operation':'object_create','id':'cut','input':'base-source','type':'slice','parameters':{'origin':[2,2,2],'normal':[1,0,0]}},
        {'operation':'object_update','id':'cut','parameters':{'origin':[1,2,2],'normal':[1,0,0]}},
        {'operation':'object_rename','id':'cut','name':'截面'},
        {'operation':'object_copy','id':'cut'},
        {'operation':'delete_preview','id':'cut'},
        {'operation':'probe_create','id':'point','input':'base-source','position':[1,1,1]},
        {'operation':'probe_update','id':'point','position':[2,1,1]},
        {'operation':'probe_visibility','id':'point','view':0,'visible':False,'label':False},
        {'operation':'display','id':'base-source','view':0,'style':{'representation':'wireframe'}},
        {'operation':'camera','direction':'+x','view':0},
        {'operation':'view_create','view':0,'direction':'horizontal'},
        {'operation':'view_layout','layout':{'direction':'vertical','ratio':.5,'children':[{'view':0},{'view':1}]}},
        {'operation':'view_update','view':1,'settings':{'axes':False,'background':[.1,.2,.3]}},
        {'operation':'link_views','views':[0,1]},
        {'operation':'time','value':0},
        {'operation':'preview_update','kind':'slice','input':'base-source','view':0,'parameters':{'origin':[2,2,2],'normal':[1,0,0]}},
        {'operation':'plane_drag','origin':[2,2,2],'normal':[1,0,0],'handle':'axis_x','start':[[0,0,10],[0,0,-10]],'end':[[1,0,10],[1,0,-10]],'input':'base-source','view':0},
        {'operation':'preview_update','kind':'probe','input':'base-source','parameters':{'position':[2,2,2]},'view':0},
        {'operation':'preview_clear'},
        {'operation':'presentation_update','settings':{'active_view':1}},
        {'operation':'visibility','visible':True},
        {'operation':'playback','action':'pause'},
        {'operation':'object_create','id':'line','input':'base-source','type':'plot_over_line','parameters':{'point1':[0,1,1],'point2':[4,1,1],'resolution':5}},
        {'operation':'chart_update','id':'line','chart':{'x_array':'Points_X','y_arrays':['point:temperature']}},
        {'operation':'probe','input':'base-source','positions':[[1,1,1]]},
        {'operation':'temporal','input':'source','positions':[[1,1,1]]},
        {'operation':'entity','input':'base-source','association':'point','id':0},
        {'operation':'pick','input':'base-source','ray':[[-1,1,1],[5,1,1]]},
        {'operation':'plot_over_line','input':'base-source','point1':[0,1,1],'point2':[4,1,1],'resolution':5},
        {'operation':'view_close','view':1},
        {'operation':'object_delete','id':'cut','cascade':True},
        {'operation':'source_remove','id':'source','cascade':True},
    ]
    assert {command['operation'] for command in commands} == set(_OPERATIONS)
    for index, command in enumerate(commands):
        wrapper = {'context_id':'ctx','protocol_version':2,'request_id':f'command-{index}','command':command}
        typed = Version2SessionCommand.model_validate(wrapper)
        with pytest.raises(ValueError):
            Version2SessionCommand.model_validate({**wrapper,'command':{**command,'unexpected':True}})
        body = {**typed.model_dump(exclude_unset=True), 'operation':'session_command'}
        response = workbench.execute(body)
        assert response['status'] == 'ready'
        assert workbench.execute(body) == response
        assert workbench.execute({'operation':'request_status','request_id':body['request_id']})['status'] == 'completed'
    assert workbench.scene.spec['sources'] == []
    assert workbench.scene.spec['pipeline'] == []
    assert workbench.scene.spec['probes'] == []


def test_live_camera_shares_full_pose_without_rebuilding_or_committing_science(workbench, monkeypatch):
    """帧级姿态修改同一联动相机；投影/缩放/平移完整，不重算科学结果。"""
    workbench.execute({'operation':'view_create','view':0})
    workbench.execute({'operation':'link_views','views':[0,1]})
    scene=workbench.scene;revision=workbench.scene_revision;datasets=dict(scene.datasets)
    def unexpected(*args, **kwargs):
        """相机帧不得重建科学场景。"""
        raise AssertionError('camera rebuilt scene')
    monkeypatch.setattr(scene,'apply',unexpected)
    pose={'position':[3,4,8],'focal_point':[1,2,0],'view_up':[0,1,0],
          'parallel_scale':3,'parallel_projection':True,'clipping_range':[.1,100],'view_angle':30}
    assert workbench.live_camera(0,pose)==pose
    cameras=[view['camera'] for view in scene.snapshot()['spec']['views']]
    assert cameras==[pose,pose]
    assert workbench.scene_revision==revision and scene.datasets==datasets
    for invalid in ({**pose,'position':[float('nan'),0,1]}, {**pose,'parallel_scale':0}, {**pose,'clipping_range':[5,1]}, {**pose,'position':[1,2]}):
        with pytest.raises(ValueError,match='invalid_camera_pose'):
            workbench.live_camera(0,invalid)
        assert scene.snapshot()['spec']['views'][0]['camera']==pose
