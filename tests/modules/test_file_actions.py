"""用真实 Trame 状态及场景验证文件表单、失败保留和输出参数。"""

from copy import deepcopy
from types import SimpleNamespace

from ai4e_viz.trameUI.file_actions import FileActions
from .test_phys_display_updates import workspace


def test_configuration_edit_refreshes_scene_and_rejects_invalid_json(workspace):
    """非法输入保留原场景，合法配置提交后刷新视口与对象面板。"""
    ui, scene, calls = workspace
    actions = FileActions(ui)
    actions.open("configuration")
    before = deepcopy(scene.spec)
    ui.server.state.file_json = "{broken"
    actions.submit()
    assert scene.spec == before
    assert ui.server.state.file_dialog
    assert ui.server.state.file_error
    actions.open("configuration")
    actions.submit()
    assert not ui.server.state.file_dialog
    assert ui.server.state.error == ""
    assert calls == ["update"]


def test_late_result_cannot_close_or_replace_new_form(workspace):
    """旧列表结果不会关闭新表单，当前请求结果才能更新状态。"""
    ui, _, _ = workspace
    actions = FileActions(ui)
    sent = []
    actions.bridge = SimpleNamespace(call=lambda *args: sent.append(args))
    actions.open("import")
    old = actions.request_id
    actions.open("open")
    actions.receive({"request_id": old, "close": True, "file_items": [{"text": "旧"}]})
    assert ui.server.state.file_dialog
    assert ui.server.state.file_items == []
    actions.receive({"request_id": actions.request_id, "file_items": [{"text": "新"}]})
    assert ui.server.state.file_items == [{"text": "新"}]
    assert not ui.server.state.file_busy


def test_export_preserves_frame_selection_and_transparency(workspace):
    """反向与间隔作用于实际时间步，透明背景只作用于图片格式。"""
    ui, _, _ = workspace
    actions = FileActions(ui)
    sent = []
    actions.bridge = SimpleNamespace(call=lambda *args: sent.append(args))
    actions.open("animation")
    state = ui.server.state
    state.export_times = [0, 0.5, 1, 1.5]
    state.export_start, state.export_end, state.export_stride = 0, 3, 2
    state.export_reverse = True
    state.export_format = "png_sequence"
    state.export_transparent = True
    actions.submit()
    body = sent[-1][1]
    assert body["action"] == "export"
    assert body["payload"]["times"] == [1, 0]
    assert body["payload"]["transparent_background"] is True
    state.export_stride = 0
    actions.submit()
    assert "无效" in state.file_error


def test_server_explicit_selection_and_late_events(workspace):
    """成熟组件交接受控身份；旧响应和提交中的选择不能覆盖当前表单。"""
    ui, _, _ = workspace
    actions = FileActions(ui)
    sent = []
    actions.bridge = SimpleNamespace(call=lambda *args: sent.append(args))
    state = ui.server.state
    actions.open('upload')
    old = actions.request_id
    actions.open('server')
    actions.receive({'request_id': old, 'close': True})
    assert state.file_dialog and not state.file_busy
    actions.select_server({'root_id': 'jobs', 'path': '任务/结果.vtk'})
    state.file_block = '2'
    actions.submit()
    assert sent[-1][1]['action'] == 'open_server'
    assert sent[-1][1]['payload'] == {'root_id': 'jobs', 'path': '任务/结果.vtk', 'block': 2}
    actions.select_server({'root_id': 'other', 'path': 'late.vtk'})
    assert state.file_root == 'jobs' and state.file_selected == '任务/结果.vtk'
    actions.receive({'request_id': actions.request_id, 'error': '资源不存在'})
    assert state.file_dialog and state.file_error == '资源不存在'
    actions.select_server({})
    actions.submit()
    assert state.file_error == '请选择服务器文件'
    actions.open('example')
    actions.select_server({'root_id': 'late', 'path': 'late.vtk'})
    assert state.file_selected == ''
    assert sent[-1][1]['action'] == 'list_examples'
    state.file_selected = 'turbine-blade'
    actions.submit()
    assert sent[-1][1]['action'] == 'open_example'
    actions.open('upload')
    assert sent[-1][1]['action'] == 'list_sources'
