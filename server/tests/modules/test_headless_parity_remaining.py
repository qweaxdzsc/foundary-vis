"""H03退役前的科学断言迁移；不导入旧UI，使用同一无界面会话和真实VTK。

保留旧测试的解析场 temperature=x+y+z、数值和对象身份断言；表单草稿、
晚到响应和React呈现由前端/浏览器测试负责，不能以这些后端测试替代。
"""

from copy import deepcopy
from pathlib import Path

import numpy as np
import pytest
import vtk
from vtk.util.numpy_support import numpy_to_vtk, vtk_to_numpy

from ai4e_viz.modules.dataAssets import source_fingerprint
from ai4e_viz.modules.visEngine import apply_filter, scalar_mesh, seed_preview_mesh
from ai4e_viz.modules.visPhysField import Scene, default_spec
from ai4e_viz.modules.visPhysField.producer import capture, produce
from ai4e_viz.modules.visPhysField.workbench import WorkbenchSession
from ai4e_viz.modules.visTaskManage import normalize_physical_spec


@pytest.fixture
def parity(tmp_path):
    """与原workspace数值相同，但只装配统一业务会话，不创建Trame UI。"""
    mesh = vtk.vtkImageData()
    mesh.SetDimensions(5, 5, 5)
    values = vtk.vtkDoubleArray(); values.SetName('temperature')
    for index in range(mesh.GetNumberOfPoints()):
        values.InsertNextValue(sum(mesh.GetPoint(index)))
    mesh.GetPointData().AddArray(values)
    path = tmp_path / 'volume.vti'
    writer = vtk.vtkXMLImageDataWriter(); writer.SetFileName(str(path)); writer.SetInputData(mesh); writer.Write()
    ref = {'asset_id': 'volume', 'revision': source_fingerprint(path)}
    scene = Scene([{'ref': ref, 'path': str(path)}], default_spec([{'id': 's', 'ref': ref}]))
    session = WorkbenchSession(scene)
    try:
        yield session
    finally:
        scene.close()


def create(session, identity='slice', kind='slice', parameters=None, **extra):
    """所有正式变更通过统一会话，保持原场景事务。"""
    session.execute({'operation': 'object_create', 'id': identity, 'type': kind,
                     'input': 'base-s', 'parameters': parameters or session.defaults('base-s', kind)['parameters'], **extra})


def layer(session, identity='base-s', view=0):
    """按稳定身份定位逐视图显示声明。"""
    return next(item for item in session.scene.spec['layers'] if item['input'] == identity and item['view'] == view)


def velocity(scene, persist=False):
    """使用原测试的常向量，并可写回实际来源以验证保存重开。"""
    mesh = scene.datasets['base-s']
    values = vtk.vtkDoubleArray(); values.SetName('velocity'); values.SetNumberOfComponents(3)
    for _ in range(mesh.GetNumberOfPoints()):
        values.InsertNextTuple3(1, 0, 0)
    mesh.GetPointData().AddArray(values)
    if persist:
        path = scene.bindings[0]['path']
        writer = vtk.vtkXMLImageDataWriter(); writer.SetFileName(path); writer.SetInputData(mesh); writer.Write()
        digest = source_fingerprint(Path(path))
        scene.bindings[0]['ref']['revision'] = digest
        scene.spec['sources'][0]['ref']['revision'] = digest
    return mesh


def test_surface_seed_preview_reuses_scene_resolution_and_matches_committed_seeds(parity, monkeypatch):
    """v4真实请求回归：对象面预览与正式积分同用Scene解析器，不丢type。"""
    scene = parity.scene
    velocity(scene)
    create(parity)
    parameters = {**parity.defaults('base-s', 'streamline')['parameters'],
                  'seed_type': 'surface', 'seed_surface': {'kind': 'object', 'id': 'slice'}, 'seeds': 9}
    original = scene.resolve_seed_mesh; resolved = []

    def tracked(node, datasets, spec):
        result = original(node, datasets, spec)
        if node.get('type') == 'streamline':
            resolved.append(result)
        return result

    monkeypatch.setattr(scene, 'resolve_seed_mesh', tracked)
    before = deepcopy(scene.spec); cache = dict(scene.filter_cache)
    parity.execute({'operation': 'preview_update', 'kind': 'streamline', 'input': 'base-s',
                    'view': 0, 'parameters': parameters})
    preview = scene.preview_actors[0].GetMapper().GetInput()
    expected = seed_preview_mesh(parameters, scene.datasets['slice'])
    assert resolved[-1] is scene.datasets['slice']
    assert [preview.GetPoint(i) for i in range(preview.GetNumberOfPoints())] == [expected.GetPoint(i) for i in range(expected.GetNumberOfPoints())]
    assert scene.spec == before and scene.filter_cache == cache
    parity.execute({'operation': 'preview_clear'})
    create(parity, 'flow', 'streamline', parameters)
    seeds = scene.seed_actors[layer(parity, 'flow')['id']][0].GetMapper().GetInput()
    assert [seeds.GetPoint(i) for i in range(seeds.GetNumberOfPoints())] == [expected.GetPoint(i) for i in range(expected.GetNumberOfPoints())]
    assert scene.datasets['flow'].GetNumberOfPoints() > 0


def test_first_display_in_second_view_shares_real_filter_result(parity):
    """原display_updates::first_display：新增显示不复制或重算已得结果。"""
    parity.execute({'operation': 'view_create', 'view': 0})
    create(parity, view=1)
    result = parity.scene.datasets['slice']
    parity.execute({'operation': 'display', 'id': 'slice', 'view': 0, 'visible': True})
    assert parity.scene.datasets['slice'] is result
    assert {item['view'] for item in parity.scene.spec['layers'] if item['input'] == 'slice'} == {0, 1}
    parity.execute({'operation': 'display', 'id': 'slice', 'view': 0, 'visible': False})
    assert layer(parity, 'slice', 1)['visible']


def test_base_visibility_does_not_snapshot_build_or_apply(parity, monkeypatch):
    """原objects::hide_base：显隐不读盘、不重建mapper或整场景。"""
    scene = parity.scene; current = layer(parity); actor = scene.actors[current['id']]; mapper = actor.GetMapper()
    for method in ('snapshot', 'build_display', 'apply'):
        monkeypatch.setattr(scene, method, lambda *_, **__: pytest.fail('显隐不得重建/读取'))
    parity.execute({'operation': 'display', 'id': 'base-s', 'view': 0, 'visible': False})
    assert not actor.GetVisibility() and current['visible'] is False
    parity.execute({'operation': 'display', 'id': 'base-s', 'view': 0, 'visible': True})
    assert actor.GetVisibility() and current['visible'] is True and actor.GetMapper() is mapper


def test_new_child_display_preserves_parent_and_delete_preserves_camera(parity):
    """原display_updates::new_child/delete：新分析成功仅隐藏当前窗输入，删对象保留父映射与相机。"""
    scene = parity.scene; parent = deepcopy(layer(parity))
    create(parity, display={'field': {'name': 'temperature'}})
    assert layer(parity, 'slice')['field']['name'] == 'temperature' and layer(parity) == {**parent, 'visible': False}
    parity.execute({'operation': 'display', 'id': 'base-s', 'view': 0, 'visible': False})
    renderer = scene.renderers[0]; camera = renderer.GetActiveCamera()
    mapper = scene.actors[layer(parity)['id']].GetMapper()
    before = camera.GetPosition(), camera.GetClippingRange(), renderer.GetBackground()
    parity.execute({'operation': 'object_delete', 'id': 'slice'})
    assert scene.renderers[0] is renderer and scene.actors[layer(parity)['id']].GetMapper() is mapper
    assert (camera.GetPosition(), camera.GetClippingRange(), renderer.GetBackground()) == before
    assert len(scene.spec['pipeline']) == 1 and not layer(parity)['visible']


def test_scalar_cache_separates_components_and_invalidates_modified_values(parity):
    """保留原3-4-5单元向量分量、快照隔离和Modified失效数值。"""
    mesh = parity.scene.datasets['base-s']
    values = numpy_to_vtk(np.tile([3., 4., 0.], (mesh.GetNumberOfCells(), 1)), deep=True)
    values.SetName('velocity'); mesh.GetCellData().AddArray(values)
    field = {'association': 'cell', 'name': 'velocity'}
    first = scalar_mesh(mesh, field)
    assert scalar_mesh(mesh, field) is first
    assert vtk_to_numpy(first.GetCellData().GetArray('__vis_scalar'))[0] == 5
    component = scalar_mesh(mesh, {**field, 'component': 0})
    assert vtk_to_numpy(component.GetCellData().GetArray('__vis_scalar'))[0] == 3
    values.SetTuple3(0, 0, 0, 0); values.Modified()
    assert vtk_to_numpy(scalar_mesh(mesh, field).GetCellData().GetArray('__vis_scalar'))[0] == 0
    assert vtk_to_numpy(first.GetCellData().GetArray('__vis_scalar'))[0] == 5


def test_probe_label_actor_visibility_is_per_view_without_rebuild(parity, monkeypatch):
    """保留原label真实actor断言，不能只验证spec布尔值。"""
    scene = parity.scene
    parity.execute({'operation': 'probe_create', 'id': 'p', 'input': 'base-s', 'position': [2, 2, 2], 'view': 0})
    parity.execute({'operation': 'view_create', 'view': 0})
    monkeypatch.setattr(scene, 'apply', lambda *_: pytest.fail('显隐不得重建管线'))
    parity.execute({'operation': 'probe_visibility', 'id': 'p', 'view': 0, 'label': False})
    assert not any(actor.GetVisibility() for actor in scene.probe_actors[('p', 0)]['labels'])
    assert all(actor.GetVisibility() for actor in scene.probe_actors[('p', 1)]['labels'])
    parity.execute({'operation': 'probe_visibility', 'id': 'p', 'view': 0, 'label': True})
    assert all(actor.GetVisibility() for actor in scene.probe_actors[('p', 0)]['labels'])


@pytest.mark.parametrize('mode,expected', [('constant', .5), ('vector', 1.), ('scalar', 1.5)])
def test_glyph_length_direction_and_zero_vector(mode, expected):
    """原精确glyph断言：不是仅看有输出点，而是实际方向/长度。"""
    mesh = vtk.vtkPolyData(); points = vtk.vtkPoints(); points.InsertNextPoint(0, 0, 0); mesh.SetPoints(points)
    vector = vtk.vtkDoubleArray(); vector.SetName('v'); vector.SetNumberOfComponents(3); vector.InsertNextTuple3(0, 2, 0)
    scalar = vtk.vtkDoubleArray(); scalar.SetName('s'); scalar.InsertNextValue(-3)
    mesh.GetPointData().AddArray(vector); mesh.GetPointData().AddArray(scalar)
    result = apply_filter(mesh, {'type': 'glyph', 'parameters': {'field': {'name': 'v'}, 'shape': {'type': 'line'},
                         'scale_mode': mode, 'scale': .5, 'scale_field': {'name': 's'}}})
    assert result.GetBounds() == pytest.approx((0, 0, 0, expected, 0, 0), abs=1e-7)
    vector.SetTuple3(0, 0, 0, 0)
    zero = apply_filter(mesh, {'type': 'glyph', 'parameters': {'field': {'name': 'v'}, 'shape': {'type': 'line'}, 'scale': .5}})
    assert max(abs(value) for value in zero.GetBounds()) < 1e-8


@pytest.mark.parametrize('parameter', [
    {'shape': []}, {'sampling': []}, {'scale': float('nan')}, {'stride': 1.5},
    {'shape': {'type': 'arrow', 'tip_length': 2}}, {'sampling': {'mode': 'spatial', 'spacing': 0}},
])
def test_invalid_glyph_declarations_leave_scene_unchanged(parity, parameter):
    """原六组非法声明必须拒绝，且正式会话原子不变。"""
    before = parity.state()
    spec = deepcopy(parity.scene.spec)
    spec['pipeline'].append({'id': 'glyph', 'input': 'base-s', 'type': 'glyph', 'parameters': parameter})
    with pytest.raises(ValueError, match='glyph'):
        normalize_physical_spec(spec)
    # NaN在公开会话先由文件JSON边界拒绝；原normalizer的glyph断言仍在上面保留。
    with pytest.raises(ValueError):
        create(parity, 'glyph', 'glyph', parameter)
    assert parity.state() == before


def test_cone_allows_legacy_arrow_residue_and_plain_cone_uses_real_geometry(parity):
    """原cone残留尺寸兼容保留；新cone声明不要求隐藏的arrow参数。"""
    spec = deepcopy(parity.scene.spec)
    spec['pipeline'].append({'id': 'glyph', 'input': 'base-s', 'type': 'glyph', 'parameters': {
        'field': {'name': 'temperature'}, 'shape': {'type': 'cone', 'tip_length': 2}}})
    normalize_physical_spec(spec)
    velocity(parity.scene)
    create(parity, 'glyph', 'glyph', {'field': {'name': 'velocity'}, 'shape': {'type': 'cone'}, 'scale_mode': 'constant'})
    assert parity.scene.spec['pipeline'][-1]['parameters']['shape'] == {'type': 'cone'}
    assert parity.scene.datasets['glyph'].GetNumberOfPoints() > 0


def test_solid_color_real_mapper_and_equal_range_atomicity(parity):
    """原纯色actor断言及range相等允许、倒置拒绝均保留。"""
    parity.execute({'operation': 'display', 'id': 'base-s', 'view': 0, 'field': None, 'style': {'color': [1, 0, 0]}})
    current = layer(parity); actor = parity.scene.actors[current['id']]
    assert current.get('field') is None and current['style']['color'] == pytest.approx([1, 0, 0])
    assert actor.GetMapper().GetScalarVisibility() == 0 and actor.GetProperty().GetColor() == (1, 0, 0)
    assert actor._legend is None
    parity.execute({'operation': 'display', 'id': 'base-s', 'view': 0, 'field': {'name': 'temperature'}, 'color': {'range': [5, 5]}})
    assert layer(parity)['color']['range'] == [5, 5]
    before = parity.state()
    with pytest.raises(ValueError):
        parity.execute({'operation': 'display', 'id': 'base-s', 'view': 0, 'color': {'range': [5, 4]}})
    assert parity.state() == before


def test_color_changes_real_central_model_pixels(parity, tmp_path):
    """保留原2000像素阈值；新增色标不能冒充模型着色。"""
    def pixels(name):
        path = tmp_path / name; capture(parity.scene, path, 320, 240)
        reader = vtk.vtkPNGReader(); reader.SetFileName(str(path)); reader.Update()
        return vtk_to_numpy(reader.GetOutput().GetPointData().GetScalars()).copy()
    plain = pixels('plain.png')
    parity.execute({'operation': 'display', 'id': 'base-s', 'view': 0, 'field': {'name': 'temperature'}})
    colored = pixels('colored.png')
    delta = np.abs(plain.reshape(240, 320, 3).astype(int) - colored.reshape(240, 320, 3).astype(int))
    assert (delta[60:180, 100:220].max(axis=2) > 30).sum() > 2000


def test_transparent_sequence_preserves_workspace(parity, tmp_path):
    """保留原逐张RGBA读回、透明/不透明像素与正式spec不变。"""
    scene = parity.scene; before = deepcopy(scene.spec)
    files = produce(scene.bindings, scene.spec, {'format': 'png_sequence', 'width': 320, 'height': 240,
                                               'transparent_background': True}, tmp_path)
    assert files
    for path in files:
        reader = vtk.vtkPNGReader(); reader.SetFileName(str(path)); reader.Update()
        pixels = vtk_to_numpy(reader.GetOutput().GetPointData().GetScalars())
        assert pixels.shape[1] == 4 and pixels[:, 3].min() == 0 and pixels[:, 3].max() > 0
    assert scene.spec == before


def test_contour_line_width_does_not_recompute(parity):
    """原等高线线宽改实际actor，不重新提取等值。"""
    create(parity, 'contour', 'contour', {'field': {'name': 'temperature'}, 'levels': {'mode': 'automatic', 'count': 3}})
    scene = parity.scene; before = scene.filter_cache['contour'][1]
    parity.execute({'operation': 'display', 'id': 'contour', 'view': 0, 'style': {'line_width': 4}})
    current = layer(parity, 'contour')
    assert current['style']['line_width'] == 4 and scene.actors[current['id']].GetProperty().GetLineWidth() == 4
    assert scene.filter_cache['contour'][1] is before and scene.datasets['contour'] is before


def test_streamline_tube_style_does_not_reintegrate_and_legacy_stays_line(parity):
    """原圆管多边形、积分缓存身份、历史缺键读取均保留。"""
    velocity(parity.scene); create(parity, 'flow', 'streamline')
    scene = parity.scene; current = layer(parity, 'flow')
    before = scene.filter_cache['flow'][1]
    line_polys = scene.actors[current['id']].GetMapper().GetInput().GetNumberOfPolys()
    parity.execute({'operation': 'display', 'id': 'flow', 'view': 0,
                    'style': {'streamline': {'shape': 'tube', 'thickness': .05, 'sides': 6}}})
    current = layer(parity, 'flow')
    assert current['style']['streamline'] == {'shape': 'tube', 'thickness': .05, 'sides': 6}
    assert scene.filter_cache['flow'][1] is before and scene.datasets['flow'] is before
    assert scene.actors[current['id']].GetMapper().GetInput().GetNumberOfPolys() > line_polys
    stored = deepcopy(scene.spec)
    next(item for item in stored['layers'] if item['id'] == current['id'])['style'].pop('streamline')
    assert 'streamline' not in next(item for item in normalize_physical_spec(stored)['layers'] if item['id'] == current['id']).get('style', {})


def test_lic_requires_point_vector_and_build_failure_is_atomic(parity, monkeypatch):
    """原无向量拒绝/建图失败回滚；renderer切换事务另由runtime测试。"""
    scene = parity.scene; before = parity.state()
    with pytest.raises(ValueError):
        parity.execute({'operation': 'display', 'id': 'base-s', 'view': 0, 'style': {'mode': 'surface_lic'}})
    assert parity.state() == before and not scene.uses_surface_lic()
    velocity(scene)
    from ai4e_viz.modules.visPhysField import rendering

    def fail(*_, **__):
        raise RuntimeError('mapper boom')

    monkeypatch.setattr(rendering, 'build_lic_display', fail)
    before = parity.state()
    with pytest.raises(RuntimeError, match='mapper boom'):
        parity.execute({'operation': 'display', 'id': 'base-s', 'view': 0, 'field': {'name': 'velocity'},
                        'style': {'mode': 'surface_lic'}})
    assert parity.state() == before and not scene.uses_surface_lic() and scene.window is not None


def test_lic_scalar_coloring_keeps_direction_and_parameters_restore(parity):
    """原LIC真实mapper、方向场与着色场分离及保存重开。"""
    scene = parity.scene; velocity(scene, persist=True)
    parity.execute({'operation': 'display', 'id': 'base-s', 'view': 0, 'field': {'name': 'velocity'},
                    'style': {'mode': 'surface_lic', 'lic': {'vectors': {'name': 'velocity'}, 'number_of_steps': 22, 'intensity': .4}}})
    assert scene.uses_surface_lic()
    parity.execute({'operation': 'display', 'id': 'base-s', 'view': 0, 'field': {'name': 'temperature'}})
    current = layer(parity); mapper = scene.actors[current['id']].GetMapper()
    assert 'LIC' in mapper.GetClassName() and mapper.GetScalarVisibility()
    assert mapper.GetArrayName() == '__vis_scalar' and mapper.GetInput().GetPointData().GetVectors().GetName() == 'velocity'
    low, high = mapper.GetInput().GetPointData().GetArray('__vis_scalar').GetRange()
    assert high - low > 1 and mapper.GetScalarRange() == (low, high)
    assert current['field']['name'] == 'temperature' and current['style']['lic']['vectors']['name'] == 'velocity'
    restored = Scene(scene.bindings, normalize_physical_spec(deepcopy(scene.spec)))
    try:
        stored = restored.spec['layers'][0]
        assert stored['style']['mode'] == 'surface_lic'
        assert stored['style']['lic']['number_of_steps'] == 22 and stored['style']['lic']['intensity'] == .4
        assert 'LIC' in restored.actors[stored['id']].GetMapper().GetClassName()
    finally:
        restored.close()
    parity.execute({'operation': 'display', 'id': 'base-s', 'view': 0, 'style': {'mode': 'surface'}})
    assert not scene.uses_surface_lic()


@pytest.mark.parametrize('lighting', [True, False])
def test_lic_real_model_and_texture_survive_lighting_setting(parity, lighting):
    """独占LIC模型中央区域必须有纹理；色标/方向轴不能代替科学像素。"""
    scene = parity.scene
    velocity(scene)
    parity.execute({'operation': 'camera', 'direction': '+z'})
    # 复现旧表面先关光照，再切LIC的浏览器顺序，不能靠前端重新勾选掩盖。
    parity.execute({'operation': 'display', 'id': 'base-s', 'view': 0,
                    'style': {'lighting': lighting}})
    lic_display(parity, style={**layer(parity)['style'], 'mode': 'surface_lic',
                              'lic': {'vectors': {'name': 'velocity'}}})
    current = layer(parity)
    actor = scene.actors[current['id']]
    assert current['style']['lighting'] is lighting
    if not lighting:
        prop = actor.GetProperty()
        assert prop.GetLighting() and prop.GetAmbient() == 1
        assert prop.GetDiffuse() == 0 and prop.GetSpecular() == 0

    def pixels():
        """只读回中央科学模型，排除边缘色标及左下方向轴。"""
        scene.window.SetSize(320, 240)
        scene.window.Render()
        image = vtk.vtkWindowToImageFilter()
        image.SetInput(scene.window)
        image.ReadFrontBufferOff()
        image.Update()
        return vtk_to_numpy(image.GetOutput().GetPointData().GetScalars()).reshape(240, 320, -1)[80:160, 120:200, :3].copy()

    textured = pixels()
    background = np.array(scene.renderers[0].GetBackground()) * 255
    assert (np.abs(textured.astype(float) - background).max(axis=2) > 20).sum() > 4000
    interface = actor.GetMapper().GetLICInterface()
    interface.SetEnable(False)
    smooth = pixels()
    assert (np.abs(textured.astype(int) - smooth.astype(int)).max(axis=2) > 10).sum() > 1000
    interface.SetEnable(True)
    # 退出LIC后继续服从原普通表面的光照语义，不能把材质兼容方案泄漏到普通mapper。
    parity.execute({'operation': 'display', 'id': 'base-s', 'view': 0,
                    'style': {**current['style'], 'mode': 'surface'}})
    assert bool(actor.GetProperty().GetLighting()) is lighting
    assert actor.GetProperty().GetAmbient() == 0 and actor.GetProperty().GetDiffuse() == 1


def test_default_five_lights_no_shadows_does_not_rewrite_history(parity):
    """原五灯套件默认及旧spec只读兼容断言。"""
    scene = parity.scene; view = scene.spec['views'][0]; renderer = scene.renderers[0]
    assert 'shadows' not in view and 'light_kit' not in view
    assert renderer.GetAutomaticLightCreation() == 0 and renderer.GetLights().GetNumberOfItems() == 5
    assert renderer.GetPass() is None
    before = deepcopy(scene.spec); parity.execute({'operation': 'apply', 'spec': before})
    assert scene.spec['views'][0] == before['views'][0] and scene.renderers[0].GetLights().GetNumberOfItems() == 5


def test_automatic_contour_values_and_conflicting_legacy_declaration(parity):
    """原x+y+z内部等值3/6/9逐值保留，不以非空替代。"""
    create(parity, 'contour', 'contour', {'field': {'name': 'temperature'}, 'levels': {'mode': 'automatic', 'count': 3}})
    array = parity.scene.datasets['contour'].GetPointData().GetArray('__vis_scalar')
    assert sorted({round(array.GetValue(i), 8) for i in range(array.GetNumberOfTuples())}) == [3, 6, 9]
    spec = deepcopy(parity.scene.spec); spec['pipeline'][-1]['parameters']['values'] = [3]
    with pytest.raises(ValueError, match='levels'):
        normalize_physical_spec(spec)


@pytest.mark.parametrize('count', [0, 257, True, 1.5])
def test_invalid_automatic_contour_count(parity, count):
    """原边界不静默取整或生成空几何。"""
    with pytest.raises(ValueError, match='invalid_contour_count'):
        apply_filter(apply_filter(parity.scene.datasets['base-s'], {'type': 'surface'}),
                     {'type': 'contour', 'parameters': {'field': {'name': 'temperature'}, 'levels': {'mode': 'automatic', 'count': count}}})


def test_constant_contour_rejected_and_legacy_values_retained(parity):
    """原常量场失败与历史显式值读取兼容。"""
    mesh = parity.scene.datasets['base-s'].NewInstance(); mesh.DeepCopy(parity.scene.datasets['base-s'])
    mesh.GetPointData().GetArray('temperature').Fill(1)
    with pytest.raises(ValueError, match='constant'):
        apply_filter(apply_filter(mesh, {'type': 'surface'}), {'type': 'contour', 'parameters': {
            'field': {'name': 'temperature'}, 'levels': {'mode': 'automatic', 'count': 10}}})
    create(parity, 'legacy-contour', 'contour', {'field': {'name': 'temperature'}, 'values': [3., 6.]})
    params = parity.scene.spec['pipeline'][-1]['parameters']
    assert params['values'] == [3, 6] and 'levels' not in params


def test_resize_keeps_all_six_real_plane_handles(parity):
    """原注记重排后六轴手柄仍在对应renderer。"""
    parity.execute({'operation': 'preview_update', 'kind': 'slice', 'input': 'base-s',
                    'parameters': parity.defaults('base-s', 'slice')['parameters']})
    scene = parity.scene; scene.window.SetSize(1440, 900); scene.add_annotations()
    handles = [actor for actor in scene.plane_widget_actors if actor._plane_handle.startswith(('axis_', 'rotate_'))]
    assert len(handles) == 6
    assert all(scene.annotation_pool[0].HasViewProp(actor) for actor in handles)


def test_saved_helper_switch_and_rebuilt_export_exclude_transient_actors(parity, tmp_path):
    """原持久开关保留，但导出场景不带预览/选择/手柄。"""
    from ai4e_viz.modules.visIO import read_asset, save_asset
    create(parity)
    parity.execute({'operation': 'display', 'id': 'slice', 'view': 0, 'helpers': {'plane_visible': False}})
    parity.execute({'operation': 'preview_update', 'kind': 'probe', 'input': 'base-s', 'parameters': {'position': [2, 2, 2]}})
    scene = parity.scene
    scope = {'scope_id': 'p:t', 'project_id': 'p', 'task_id': 't', 'root': str(tmp_path / 'visualizations'), 'writable': True}
    saved = save_asset(scope, scene.snapshot()['spec'], name='辅助开关')
    spec = read_asset(scope, saved['visualization_id'])['spec']
    assert spec['layers'][-1]['helpers']['plane_visible'] is False
    exported = Scene(scene.bindings, spec)
    try:
        assert not exported.plane_widget_actors and not getattr(exported, 'preview_actors', [])
        assert not getattr(exported, 'selection_actor', None)
    finally:
        exported.close()


def test_axes_follow_actual_main_camera(parity):
    """原方向轴相机跟随数值断言。"""
    scene = parity.scene; main = scene.renderers[0].GetActiveCamera()
    marker = next(renderer for renderer in scene.decorations if renderer.GetLayer() == 2 and renderer.GetActiveCamera() is not main)
    main.Azimuth(35); main.Elevation(20); main.Modified()
    axes = marker.GetActiveCamera(); position, focal = main.GetPosition(), main.GetFocalPoint()
    assert axes.GetPosition() == pytest.approx([position[i] - focal[i] for i in range(3)])
    assert axes.GetViewUp() == pytest.approx(main.GetViewUp())


def test_line_chart_constraint_and_legacy_fields_remain_readable(parity):
    """原图窗仅接受采样源；历史fields固定读取，新默认重应用采全部场。"""
    create(parity)
    parameters = {'point1': [0, 2, 2], 'point2': [4, 2, 2], 'resolution': 10, 'fields': ['point:temperature']}
    create(parity, 'line', 'plot_over_line', parameters)
    scene = parity.scene
    assert set(scene.datasets['line']._vis_line_rows[0]['values']) == {'temperature'} or set(scene.datasets['line']._vis_line_rows[0].get('fields', {})) == {'point:temperature'}
    chart = next(view for view in scene.spec['views'] if view.get('type') == 'line_chart')
    before = parity.state()
    with pytest.raises(ValueError, match='line_chart_only_plot_over_line'):
        parity.execute({'operation': 'display', 'id': 'slice', 'view': chart['id'], 'style': {'opacity': .5}})
    assert parity.state() == before
    defaults = parity.defaults('base-s', 'plot_over_line')['parameters']
    parity.execute({'operation': 'object_update', 'id': 'line', 'parameters': {**defaults, 'resolution': 10}})
    assert scene.spec['pipeline'][-1]['parameters']['fields'] == [] and scene.datasets['line']._vis_line_rows


def lic_display(session, identity='base-s', **changes):
    """既有display命令同时进入LIC，不另发view_update。"""
    return session.execute({'operation': 'display', 'id': identity, 'view': 0,
                            'field': {'name': 'velocity'}, 'style': {'mode': 'surface_lic',
                            'lic': {'vectors': {'name': 'velocity'}}}, **changes})


@pytest.mark.parametrize('before_mode', ['local', 'remote'])
def test_lic_display_is_one_atomic_mode_transition_and_restores_prior_mode(parity, before_mode):
    """原自动切remote准绳：一次显示提交一个修订，退出恢复进入前模式。"""
    velocity(parity.scene)
    parity.execute({'operation': 'view_update', 'view': 0, 'settings': {'renderer': before_mode}})
    before_revision = parity.scene_revision
    lic_display(parity)
    view = parity.scene.spec['views'][0]
    assert view['renderer'] == 'remote' and view['lic_restore_renderer'] == before_mode
    assert parity.scene_revision == before_revision + 1 and parity.scene.uses_surface_lic()
    assert 'LIC' in parity.scene.actors[layer(parity)['id']].GetMapper().GetClassName()
    parity.execute({'operation': 'display', 'id': 'base-s', 'view': 0, 'style': {'mode': 'surface'}})
    view = parity.scene.spec['views'][0]
    assert view['renderer'] == before_mode and 'lic_restore_renderer' not in view
    assert not parity.scene.uses_surface_lic()


def test_lic_candidate_first_frame_failure_preserves_full_scene_and_actor(parity, monkeypatch):
    """原still失败准绳：mapper已建但真实首帧失败也不得提交半套remote。"""
    from ai4e_viz.modules.visPhysField import rendering
    velocity(parity.scene)
    scene = parity.scene; actor = scene.actors[layer(parity)['id']]; mapper = actor.GetMapper()
    before = parity.state(); attempts = []

    def failed_frame(source, displays, shadows=False):
        assert any(item.get('style', {}).get('mode') == 'surface_lic' for mesh, item in displays)
        attempts.append(True)
        raise RuntimeError('still frame failed')

    monkeypatch.setattr(rendering, 'validate_remote_frame', failed_frame)
    with pytest.raises(RuntimeError, match='still frame failed'):
        lic_display(parity)
    assert attempts == [True] and parity.state() == before
    assert scene.actors[layer(parity)['id']] is actor and actor.GetMapper() is mapper
    assert not scene.uses_surface_lic() and 'lic_restore_renderer' not in scene.spec['views'][0]


def test_lic_object_update_display_first_frame_failure_is_atomic(parity, monkeypatch):
    """同一object_update.display候选管线/样式/renderer不能部分提交。"""
    from ai4e_viz.modules.visPhysField import rendering
    velocity(parity.scene); create(parity)
    scene = parity.scene; before = parity.state(); mesh = scene.datasets['slice']; cache = dict(scene.filter_cache)

    def failed_frame(*_, **__):
        raise RuntimeError('still frame failed')

    monkeypatch.setattr(rendering, 'validate_remote_frame', failed_frame)
    with pytest.raises(RuntimeError, match='still frame failed'):
        parity.execute({'operation': 'object_update', 'id': 'slice', 'view': 0,
                        'parameters': {'origin': [1, 2, 2], 'normal': [1, 0, 0]},
                        'display': {'field': {'name': 'velocity'}, 'style': {'mode': 'surface_lic'}}})
    assert parity.state() == before and scene.datasets['slice'] is mesh and scene.filter_cache == cache


def test_lic_multiple_layers_visibility_restore_and_reentry_failure(parity, monkeypatch):
    """仍有可见LIC不复位；最后层隐藏复位，重新显示失败原子保留隐藏。"""
    from ai4e_viz.modules.visPhysField import rendering
    velocity(parity.scene); create(parity)
    lic_display(parity); lic_display(parity, 'slice')
    parity.execute({'operation': 'display', 'id': 'base-s', 'view': 0, 'visible': False})
    assert parity.scene.spec['views'][0]['renderer'] == 'remote'
    assert parity.scene.spec['views'][0]['lic_restore_renderer'] == 'local'
    parity.execute({'operation': 'display', 'id': 'slice', 'view': 0, 'visible': False})
    view = parity.scene.spec['views'][0]
    assert view['renderer'] == 'local' and 'lic_restore_renderer' not in view
    before = parity.state()

    def failed_frame(*_, **__):
        raise RuntimeError('still frame failed')

    monkeypatch.setattr(rendering, 'validate_remote_frame', failed_frame)
    with pytest.raises(RuntimeError, match='still frame failed'):
        parity.execute({'operation': 'display', 'id': 'slice', 'view': 0, 'visible': True})
    assert parity.state() == before and not layer(parity, 'slice')['visible']


def test_lic_renderer_restore_survives_save_reopen_and_old_remote_is_conservative(parity, tmp_path):
    """元数据随配置保存；旧remote LIC无历史键时退出不猜成local。"""
    from ai4e_viz.modules.visIO import read_asset, save_asset
    from ai4e_viz.modules.visPhysField.contracts import SceneSpec
    scene = parity.scene; velocity(scene, persist=True); lic_display(parity)
    scope = {'scope_id': 'p:t', 'project_id': 'p', 'task_id': 't', 'root': str(tmp_path / 'visualizations'), 'writable': True}
    saved = save_asset(scope, scene.snapshot()['spec'], name='LIC模式')
    spec = read_asset(scope, saved['visualization_id'])['spec']
    assert spec['views'][0]['lic_restore_renderer'] == 'local'
    SceneSpec.model_validate(spec)
    for legacy in (False, True):
        fixed = deepcopy(spec)
        if legacy:
            fixed['views'][0].pop('lic_restore_renderer')
        restored = Scene(scene.bindings, fixed); session = WorkbenchSession(restored)
        try:
            session.execute({'operation': 'display', 'id': 'base-s', 'view': 0, 'style': {'mode': 'surface'}})
            assert restored.spec['views'][0]['renderer'] == ('remote' if legacy else 'local')
            assert 'lic_restore_renderer' not in restored.spec['views'][0]
        finally:
            restored.close()


def test_lic_rejects_explicit_local_even_with_other_view_settings(parity):
    """view_update不能夹带其他设置绕过仍可见LIC的remote约束。"""
    velocity(parity.scene); lic_display(parity); before = parity.state()
    for settings in ({'renderer': 'local'}, {'renderer': 'local', 'axes': False}):
        with pytest.raises(ValueError, match='view_requires_remote_renderer'):
            parity.execute({'operation': 'view_update', 'view': 0, 'settings': settings})
        assert parity.state() == before


def test_delete_last_lic_restores_mode_and_preserves_unrelated_layer(parity):
    """删除最后LIC层也回收自动接管，而非只处理样式退出。"""
    velocity(parity.scene); create(parity); lic_display(parity, 'slice')
    parent = deepcopy(layer(parity))
    parity.execute({'operation': 'object_delete', 'id': 'slice'})
    assert layer(parity) == parent
    assert parity.scene.spec['views'][0]['renderer'] == 'local'
    assert 'lic_restore_renderer' not in parity.scene.spec['views'][0]


def test_lic_restore_metadata_is_typed_and_normalized(parity):
    """保存/传输只允许两种实际渲染模式，不接受不明历史来源。"""
    from ai4e_viz.modules.visPhysField.contracts import SceneSpec
    spec = deepcopy(parity.scene.spec); spec['views'][0]['lic_restore_renderer'] = 'invalid'
    with pytest.raises(ValueError, match='lic_restore_renderer'):
        normalize_physical_spec(spec)
    with pytest.raises(ValueError):
        SceneSpec.model_validate(spec)


def test_lic_first_frame_vtk_error_event_is_failure(parity, monkeypatch):
    """实际VTK ErrorEvent不能被有RGB缓冲区的假成功掩盖。"""
    from ai4e_viz.modules.visPhysField import rendering
    window = vtk.vtkRenderWindow(); original = window.Render

    def render_with_error():
        original()
        window.InvokeEvent(vtk.vtkCommand.ErrorEvent, 'injected render failure')

    window.Render = render_with_error
    monkeypatch.setattr(rendering.vtk, 'vtkRenderWindow', lambda: window)
    with pytest.raises(RuntimeError, match='lic_first_frame_failed: injected render failure'):
        rendering.validate_remote_frame(parity.scene.renderers[0], [(parity.scene.datasets['base-s'], layer(parity))])


def test_lic_compensation_uses_exact_commit_revision_and_never_overwrites_later_change(parity):
    """浏览器失败可用原display补偿，但只能比较初次响应的精确场景修订。"""
    velocity(parity.scene)
    original = deepcopy(layer(parity))
    command = {'operation': 'display', 'id': 'base-s', 'view': 0, 'field': {'name': 'velocity'},
               'style': {'mode': 'surface_lic'}}
    response = parity.execute({'operation': 'session_command', 'request_id': 'lic-first',
                               'expected_scene_revision': 0, 'command': command})
    assert response['scene_revision'] == 1 and response['result']['spec']['views'][0]['renderer'] == 'remote'
    restore = {'operation': 'display', 'id': 'base-s', 'view': 0, 'field': original.get('field'),
               'color': original.get('color', {}), 'style': original.get('style', {}), 'helpers': original.get('helpers', {})}
    parity.execute({'operation': 'session_command', 'request_id': 'compensate',
                    'expected_scene_revision': response['scene_revision'], 'command': restore})
    assert parity.scene.spec['views'][0]['renderer'] == 'local' and not parity.scene.uses_surface_lic()
    second = parity.execute({'operation': 'session_command', 'request_id': 'lic-second',
                             'expected_scene_revision': 2, 'command': command})
    parity.execute({'operation': 'object_rename', 'id': 'base-s', 'name': '后续编辑'})
    before = parity.state()
    with pytest.raises(ValueError, match='scene_revision_conflict'):
        parity.execute({'operation': 'session_command', 'request_id': 'late-compensate',
                        'expected_scene_revision': second['scene_revision'], 'command': restore})
    assert parity.state() == before and parity.scene.uses_surface_lic()
    assert parity.scene.spec['pipeline'][0]['name'] == '后续编辑'


@pytest.mark.parametrize('operation,identity', [
    ('object_delete', 'line-a'), ('object_delete', 'base-s'), ('source_remove', 's'),
])
def test_deletion_clears_all_affected_chart_bindings_and_reopens_empty_windows(parity, tmp_path, operation, identity):
    """v7真实删除回归：不留悬空采样源，不关闭图窗或重排相机/布局。"""
    from ai4e_viz.modules.visIO import read_asset, save_asset
    from ai4e_viz.modules.visPhysField.contracts import SceneSpec
    parameters = {'point1': [0, 2, 2], 'point2': [4, 2, 2], 'resolution': 9, 'fields': []}
    create(parity, 'line-a', 'plot_over_line', parameters)
    create(parity, 'line-b', 'plot_over_line', parameters)
    a_chart = {'source': 'line-a', 'x_array': 'index', 'y_arrays': ['point:temperature']}
    b_chart = {'source': 'line-b', 'x_array': 'arc_length', 'y_arrays': ['Points_X']}
    parity.execute({'operation': 'view_update', 'view': 1, 'settings': {'chart': a_chart}})
    parity.execute({'operation': 'view_create', 'view': 0, 'view_type': 'line_chart', **a_chart})
    parity.execute({'operation': 'view_create', 'view': 0, 'view_type': 'line_chart', **b_chart})
    scene = parity.scene; before = scene.snapshot()['spec']; renderer = scene.renderers[0]
    camera = renderer.GetActiveCamera(); source_path = Path(scene.bindings[0]['path'])
    if identity == 'base-s':
        state = parity.state()
        with pytest.raises(ValueError, match='dependent_objects_require_confirmation'):
            parity.execute({'operation': operation, 'id': identity})
        assert parity.state() == state
    result = parity.execute({'operation': operation, 'id': identity, 'cascade': True})
    spec = result['spec']
    assert len(spec['views']) == 4 and spec['layout'] == before['layout']
    assert scene.renderers[0] is renderer and renderer.GetActiveCamera() is camera
    assert spec['views'][0] == before['views'][0]
    for old, current in zip(before['views'][1:], spec['views'][1:]):
        expected = deepcopy(old)
        if identity != 'line-a' or old['chart']['source'] == 'line-a':
            expected['chart']['source'] = ''
        assert current == expected
    if identity == 'line-a':
        assert parity.query({'operation': 'chart_data', 'id': 'line-b'})['body']
    assert source_path.is_file()
    SceneSpec.model_validate(spec)
    assert normalize_physical_spec(spec) == spec
    scope = {'scope_id': 'p:t', 'project_id': 'p', 'task_id': 't', 'root': str(tmp_path / 'visualizations'), 'writable': True}
    saved = save_asset(scope, spec, name='保留空图窗')
    stored = read_asset(scope, saved['visualization_id'])['spec']
    restored = Scene(scene.bindings, stored)
    try:
        assert restored.spec['views'] == spec['views'] and restored.spec['layout'] == spec['layout']
        assert all(not view.get('chart', {}).get('source') or any(
            node['id'] == view['chart']['source'] and node['type'] == 'plot_over_line'
            for node in restored.spec['pipeline']) for view in restored.spec['views'])
    finally:
        restored.close()


def test_default_legend_three_twenty_fives_reach_real_vtk(parity):
    """未声明样式时三个默认25作用到实际文字属性与色条像素厚度。"""
    parity.execute({'operation': 'display', 'id': 'base-s', 'view': 0, 'field': {'name': 'temperature'}})
    scene = parity.scene; current = layer(parity)
    legend = scene.actors[current['id']]._legend
    style = current.get('color', {}).get('legend_style', {})
    assert [style.get(key, 25) for key in ('title_font_size', 'label_font_size', 'thickness')] == [25, 25, 25]
    assert legend.GetTitleTextProperty().GetFontSize() == 25
    assert legend.GetLabelTextProperty().GetFontSize() == 25
    assert legend.GetWidth() * scene.renderers[0].GetSize()[0] * legend.GetBarRatio() == pytest.approx(25)


def test_saved_legend_label_eighteen_length_point_four_reopens(parity, tmp_path):
    """真实保存和重开保留原字号18、长度.4与背景的具体值。"""
    from ai4e_viz.modules.visIO import read_asset, save_asset
    parity.execute({'operation': 'display', 'id': 'base-s', 'view': 0,
                    'field': {'name': 'temperature'}, 'color': {'legend_style': {'label_font_size': 18, 'length': .4}}})
    parity.execute({'operation': 'view_update', 'view': 0, 'settings': {'background': [18/255, 52/255, 86/255]}})
    scene = parity.scene
    scope = {'scope_id': 'p:t', 'project_id': 'p', 'task_id': 't', 'root': str(tmp_path / 'visualizations'), 'writable': True}
    saved = save_asset(scope, scene.snapshot()['spec'], name='色标具体值')
    stored = read_asset(scope, saved['visualization_id'])['spec']
    restored = Scene(scene.bindings, stored)
    try:
        assert restored.spec['layers'] == scene.spec['layers']
        legend = restored.actors[stored['layers'][0]['id']]._legend
        assert stored['layers'][0]['color']['legend_style'] == {'label_font_size': 18, 'length': .4}
        assert legend.GetLabelTextProperty().GetFontSize() == 18
        assert legend.GetHeight() == pytest.approx(.4)
        assert restored.renderers[0].GetBackground() == scene.renderers[0].GetBackground()
    finally:
        restored.close()


def test_background_changes_after_deleting_last_object(parity):
    """最后科学对象删除后保留窗口、相机及背景，仍可继续修改背景。"""
    scene = parity.scene; renderer = scene.renderers[0]; camera = renderer.GetActiveCamera()
    parity.execute({'operation': 'view_update', 'view': 0, 'settings': {'background': [16/255, 32/255, 48/255]}})
    parity.execute({'operation': 'object_delete', 'id': 'base-s'})
    assert not scene.spec['pipeline'] and not scene.spec['layers'] and not scene.actors
    assert scene.renderers[0] is renderer and renderer.GetActiveCamera() is camera
    assert renderer.GetBackground() == pytest.approx([16/255, 32/255, 48/255])
    parity.execute({'operation': 'view_update', 'view': 0, 'settings': {'background': [1, 1, 1]}})
    assert renderer.GetBackground() == (1, 1, 1)
    assert scene.renderers[0] is renderer and renderer.GetActiveCamera() is camera


def test_applied_streamline_hides_actual_seeds_without_preview(parity):
    """候选预览清理后正式流线种子仍可独立隐藏，不能仅修改布尔声明。"""
    velocity(parity.scene)
    parameters = parity.defaults('base-s', 'streamline')['parameters']
    parity.execute({'operation': 'preview_update', 'kind': 'streamline', 'input': 'base-s', 'parameters': parameters})
    preview = list(parity.scene.preview_actors)
    assert preview
    parity.execute({'operation': 'preview_clear'})
    create(parity, 'flow', 'streamline', parameters)
    current = layer(parity, 'flow'); scene = parity.scene
    seeds = scene.seed_actors[current['id']]
    assert seeds and not scene.preview_actors
    assert all(not scene.annotation_pool[0].HasViewProp(actor) for actor in preview)
    parity.execute({'operation': 'display', 'id': 'flow', 'view': 0, 'helpers': {'seeds_visible': False}})
    assert layer(parity, 'flow')['helpers']['seeds_visible'] is False
    assert all(not actor.GetVisibility() for actor in scene.seed_actors[current['id']])
    assert not scene.preview_actors


def test_same_streamline_draft_sphere_to_plane_replaces_attachment(parity):
    """同一来源同一草稿连续换种子形状时撤旧附件，不创建过滤结果。"""
    scene = parity.scene; velocity(scene)
    parameters = parity.defaults('base-s', 'streamline')['parameters']
    before = deepcopy(scene.spec); cache = dict(scene.filter_cache)
    parity.execute({'operation': 'preview_update', 'kind': 'streamline', 'input': 'base-s',
                    'parameters': {**parameters, 'seed_type': 'sphere'}})
    sphere = scene.preview_actors[0]
    assert sphere.GetMapper().GetInput().GetNumberOfPolys() > 100
    parity.execute({'operation': 'preview_update', 'kind': 'streamline', 'input': 'base-s',
                    'parameters': {**parameters, 'seed_type': 'plane'}})
    assert scene.preview_actors[0].GetMapper().GetInput().GetNumberOfPolys() == 1
    assert not scene.annotation_pool[0].HasViewProp(sphere)
    assert scene.annotation_pool[0].HasViewProp(scene.preview_actors[0])
    assert not scene.plane_widget_actors
    assert scene.spec == before and scene.filter_cache == cache


@pytest.mark.parametrize('kind', ['plot_over_line', 'streamline'])
def test_line_and_seed_objects_reject_forged_plane_drag(parity, kind):
    """无切面手柄时拒绝伪造拖动，线段/种子参数及整个权威状态不变。"""
    velocity(parity.scene)
    parameters = parity.defaults('base-s', kind)['parameters']
    create(parity, 'target', kind, parameters)
    if kind == 'streamline':
        for seed in ('line', 'sphere', 'plane'):
            parity.execute({'operation': 'preview_update', 'kind': 'streamline', 'input': 'base-s',
                            'parameters': {**parameters, 'seed_type': seed}})
            assert not parity.scene.plane_widget_actors
    assert not parity.scene.plane_widget_actors
    before = parity.state(); preview = list(getattr(parity.scene, 'preview_actors', []))
    with pytest.raises(ValueError):
        parity.execute({'operation': 'plane_drag', 'input': 'base-s', 'view': 0,
                        'origin': [2, 2, 2], 'normal': [1, 0, 0], 'handle': 'axis_x',
                        'start': [[0, 0, 10], [0, 0, -10]], 'end': [[1, 0, 10], [1, 0, -10]]})
    assert parity.state() == before
    assert parity.scene.spec['pipeline'][-1]['parameters'] == parameters
    assert getattr(parity.scene, 'preview_actors', []) == preview and not parity.scene.plane_widget_actors


@pytest.mark.parametrize('replacement', ['streamline', 'probe', 'clear'])
def test_switching_preview_kind_retires_plane_identity_and_real_handles(parity, replacement):
    """种子/探针/清理切换撤掉旧六手柄，迟到拖动不能复活平面附件。"""
    scene = parity.scene; velocity(scene)
    parity.execute({'operation': 'preview_update', 'kind': 'slice', 'input': 'base-s',
                    'parameters': parity.defaults('base-s', 'slice')['parameters']})
    old = list(scene.plane_widget_actors)
    assert len([actor for actor in old if actor._plane_handle.startswith(('axis_', 'rotate_'))]) == 6
    if replacement == 'clear':
        parity.execute({'operation': 'preview_clear'})
        assert parity.preview_owner is None
    else:
        params = {'position': [2, 2, 2]} if replacement == 'probe' else parity.defaults('base-s', 'streamline')['parameters']
        parity.execute({'operation': 'preview_update', 'kind': replacement, 'input': 'base-s', 'parameters': params})
        assert parity.preview_owner == {'kind': replacement, 'input': 'base-s', 'view': 0}
    assert not scene.plane_widget_actors
    assert all(not renderer.HasViewProp(actor) for actor in old for renderer in scene.renderers + scene.decorations)
    before = parity.state()
    with pytest.raises(ValueError, match='plane_drag_requires_active_slice_or_clip_preview'):
        parity.execute({'operation': 'plane_drag', 'input': 'base-s', 'view': 0,
                        'origin': [2, 2, 2], 'normal': [1, 0, 0], 'handle': 'axis_x',
                        'start': [[0, 0, 10], [0, 0, -10]], 'end': [[1, 0, 10], [1, 0, -10]]})
    assert parity.state() == before and not scene.plane_widget_actors
    if replacement != 'clear':
        preview = list(scene.preview_actors)
        parity.execute({'operation': 'preview_update', 'kind': 'clip', 'input': 'base-s',
                        'parameters': parity.defaults('base-s', 'clip')['parameters']})
        assert not scene.preview_actors and scene.plane_widget_actors
        assert all(not renderer.HasViewProp(actor) for actor in preview for renderer in scene.decorations)
        assert parity.preview_owner == {'kind': 'clip', 'input': 'base-s', 'view': 0}


@pytest.mark.parametrize('change', [{'view': 1}, {'input': 'another-source'}, {'handle': 'plane'}])
def test_active_plane_rejects_wrong_view_input_or_non_handle_without_changes(parity, change):
    """活动平面也不授权别窗、别来源或辅助平面本体的伪造拖动。"""
    parity.execute({'operation': 'view_create', 'view': 0})
    parity.execute({'operation': 'preview_update', 'kind': 'slice', 'input': 'base-s', 'view': 0,
                    'parameters': parity.defaults('base-s', 'slice')['parameters']})
    before = parity.state(); actors = list(parity.scene.plane_widget_actors)
    command = {'operation': 'plane_drag', 'input': 'base-s', 'view': 0,
               'origin': [2, 2, 2], 'normal': [1, 0, 0], 'handle': 'axis_x',
               'start': [[0, 0, 10], [0, 0, -10]], 'end': [[1, 0, 10], [1, 0, -10]], **change}
    with pytest.raises(ValueError, match='plane_drag_requires_active_slice_or_clip_preview'):
        parity.execute(command)
    assert parity.state() == before and parity.scene.plane_widget_actors == actors


@pytest.mark.parametrize('association,component,expected', [
    ('point', 'magnitude', 7.5), ('point', 0, 4.), ('point', 1, 4.5),
    ('cell', 'magnitude', 7.5), ('cell', 0, 4.), ('cell', 1, 4.5),
])
def test_field_info_default_uses_selected_association_and_component(parity, association, component, expected):
    """同一字段的point/cell及向量分量从后端实际范围生成默认值。"""
    mesh = parity.scene.datasets['base-s']
    data = mesh.GetPointData() if association == 'point' else mesh.GetCellData()
    count = mesh.GetNumberOfPoints() if association == 'point' else mesh.GetNumberOfCells()
    vector = vtk.vtkDoubleArray(); vector.SetName('choice'); vector.SetNumberOfComponents(3)
    for index in range(count):
        vector.InsertNextTuple3(*( (3, 4, 0) if index % 2 == 0 else (5, 5, 5*2**.5) ))
    data.AddArray(vector)
    result = parity.query({'operation': 'field_info', 'input': 'base-s',
                           'field': {'name': 'choice', 'association': association, 'component': component}})
    assert result['default_value'] == pytest.approx(expected)
    assert result['range'] == pytest.approx([5, 10] if component == 'magnitude' else [3, 5] if component == 0 else [4, 5])
    assert result['fields'] and result['bounds'] == [0, 4, 0, 4, 0, 4]
    assert 'default_value' not in parity.query({'operation': 'field_info', 'input': 'base-s'})


@pytest.mark.parametrize('values,expected', [([7., 7.], 7.), ([1e100, 1.6e100], 1.3e100),
                                           ([float('nan'), float('nan')], None),
                                           ([float('inf'), float('inf')], None)])
def test_field_info_default_constant_large_and_invalid_ranges(parity, values, expected):
    """常量直接取值；大数量级仍有限；无效范围不猜默认值。"""
    mesh = parity.scene.datasets['base-s']
    scalar = vtk.vtkDoubleArray(); scalar.SetName('special')
    for index in range(mesh.GetNumberOfPoints()):
        scalar.InsertNextValue(values[index % len(values)])
    mesh.GetPointData().AddArray(scalar)
    before = deepcopy(parity.scene.spec)
    result = parity.query({'operation': 'field_info', 'input': 'base-s', 'field': {'name': 'special'}})
    if expected is None:
        assert result['default_value'] is None
    else:
        assert result['default_value'] == pytest.approx(expected)
    assert parity.scene.spec == before
