"""默认全盘、环境默认范围和可信调用方覆盖的真实目录及HTTP回归。"""

import json
from pathlib import Path

from fastapi.testclient import TestClient
import pytest

from ai4e_viz.modules.dataAssets import default_file_roots, list_server_files, server_file_binding
from ai4e_viz.service.api import app
from ai4e_viz.service.runtime import Runtime


@pytest.fixture(autouse=True)
def isolated_file_environment(monkeypatch):
    """不让测试进程继承部署者的目录限制，也不修改真实环境文件。"""
    monkeypatch.delenv('AI4E_VIS_FILE_ROOT', raising=False)
    monkeypatch.delenv('AI4E_VIS_FILE_ROOTS', raising=False)


@pytest.mark.parametrize('empty', [None, '', '  '])
def test_unconfigured_context_can_read_two_unrelated_directories(tmp_path, monkeypatch, empty):
    """未给默认目录时不是测试夹具根；可跨两个目录且包含隐藏目录，不复制原文件。"""
    if empty is not None:
        monkeypatch.setenv('AI4E_VIS_FILE_ROOT', empty)
    left = tmp_path / '.hidden' / 'job'
    right = tmp_path / 'other'
    left.mkdir(parents=True)
    right.mkdir()
    for folder in (left, right):
        (folder / 'result.vtk').write_text('original mesh')
    runtime = Runtime()
    try:
        context = runtime.context(runtime.register({})['context_id'])
        key, root = next((key, root) for key, root in context['file_roots'].items()
                         if tmp_path.resolve().is_relative_to(Path(root['path'])))
        assert Path(root['path']) == Path(tmp_path.anchor).resolve()
        for folder in (left, right):
            relative = folder.resolve().relative_to(root['path']).as_posix()
            result = list_server_files(context, key, relative)
            assert result['items'] == [{'name': 'result.vtk', 'path': relative + '/result.vtk', 'directory': False}]
            binding = server_file_binding(context, key, relative + '/result.vtk')
            assert binding['bindings'][0]['path'] == str((folder / 'result.vtk').resolve())
            assert list(folder.iterdir()) == [folder / 'result.vtk']
        parent = left.parent.resolve().parent.relative_to(root['path']).as_posix()
        assert '.hidden' in [item['name'] for item in list_server_files(context, key, parent)['items']]
    finally:
        runtime.shutdown()


def test_environment_default_and_explicit_override_are_context_local(tmp_path, monkeypatch):
    """环境默认可被可信清单替代；既有context冻结，空清单明确禁止且不能回落。"""
    default = tmp_path / 'default'
    override = tmp_path / 'override'
    default.mkdir()
    override.mkdir()
    (default / 'default.vtk').touch()
    (override / 'override.vtk').touch()
    monkeypatch.setenv('AI4E_VIS_FILE_ROOT', str(default))
    runtime = Runtime()
    try:
        inherited = runtime.context(runtime.register({'username': 'alice'})['context_id'])
        assert [item['name'] for item in list_server_files(inherited)['items']] == ['default.vtk']
        grant = {'username': 'bob', 'file_roots': {'jobs': {'name': '新目录', 'path': str(override)}}}
        changed = runtime.context(runtime.register(grant)['context_id'])
        assert set(changed['file_roots']) == {'jobs'}
        assert [item['name'] for item in list_server_files(changed)['items']] == ['override.vtk']
        grant['file_roots']['jobs']['path'] = str(default)
        monkeypatch.setenv('AI4E_VIS_FILE_ROOT', str(override))
        assert changed['file_roots']['jobs']['path'] == str(override)
        assert [item['name'] for item in list_server_files(inherited)['items']] == ['default.vtk']
        assert list_server_files(runtime.context(runtime.register({'file_roots': {}})['context_id']))['roots'] == []
        for context, root in ((inherited, 'default'), (changed, 'jobs')):
            with pytest.raises(ValueError):
                list_server_files(context, root, '..')
            with pytest.raises(ValueError):
                server_file_binding(context, root, '../override/override.vtk')
    finally:
        runtime.shutdown()


def test_http_omission_inherits_and_override_requires_control_token(tmp_path, monkeypatch):
    """HTTP保留字段是否传入的区别；普通浏览器不能通过请求参数解除目录限制。"""
    allowed = tmp_path / 'allowed'
    other = tmp_path / 'other'
    allowed.mkdir()
    other.mkdir()
    (allowed / 'a.vtk').touch()
    (other / 'b.vtk').touch()
    monkeypatch.setenv('AI4E_VIS_FILE_ROOT', str(allowed))
    runtime = Runtime()
    monkeypatch.setattr(app.state, 'runtime', runtime)
    with TestClient(app) as client:
        headers = {'Authorization': 'Bearer ' + runtime.control_token}
        grant = {'username': 'alice'}
        assert client.post('/api/contexts', json=grant).status_code == 403
        registered = client.post('/api/contexts', headers=headers, json=grant)
        assert registered.status_code == 201
        identity = registered.json()['context_id']
        result = client.get('/api/server-files', params={'context_id': identity, 'path': str(other), 'username': 'bob'})
        assert [item['name'] for item in result.json()['items']] == ['a.vtk']
        assert client.get('/api/server-files', params={'context_id': identity, 'directory': '../other'}).status_code == 422
        assert client.get('/api/server-files', params={'context_id': identity, 'directory': str(other)}).status_code == 422
        grant['file_roots'] = {'other': {'name': 'Other', 'path': str(other)}}
        replaced = client.post('/api/contexts', headers=headers, json=grant).json()['context_id']
        assert [item['name'] for item in client.get('/api/server-files', params={'context_id': replaced}).json()['items']] == ['b.vtk']
        grant['file_roots'] = {}
        denied = client.post('/api/contexts', headers=headers, json=grant).json()['context_id']
        assert client.get('/api/server-files', params={'context_id': denied}).json()['roots'] == []
        grant['file_roots'] = None
        assert client.post('/api/contexts', headers=headers, json=grant).status_code == 422


@pytest.mark.parametrize('configured', ['relative', '/nonexistent-vis-default-root', '["/tmp"]', '{broken'])
def test_invalid_environment_never_falls_back_to_unrestricted(configured, monkeypatch):
    """拼错目录或JSON时明确失败，不能意外解除全部限制。"""
    key = 'AI4E_VIS_FILE_ROOTS' if configured.startswith(('[', '{')) else 'AI4E_VIS_FILE_ROOT'
    monkeypatch.setenv(key, configured)
    with pytest.raises(ValueError):
        Runtime()


def test_legacy_multiple_roots_and_single_root_priority(tmp_path, monkeypatch):
    """旧多目录仍可用；单目录变量优先，显式旧空清单继续表示无权限。"""
    monkeypatch.setenv('AI4E_VIS_FILE_ROOTS', json.dumps({'多目录': str(tmp_path)}))
    assert default_file_roots() == {'configured-0': {'name': '多目录', 'path': str(tmp_path)}}
    monkeypatch.setenv('AI4E_VIS_FILE_ROOT', str(tmp_path))
    assert set(default_file_roots()) == {'default'}
    monkeypatch.delenv('AI4E_VIS_FILE_ROOT')
    monkeypatch.setenv('AI4E_VIS_FILE_ROOTS', '{}')
    assert default_file_roots() == {}


def test_root_internal_symlink_keeps_browser_directory_identity(tmp_path):
    """/tmp等合法根内软链接不造成浏览器分页目录身份冲突；越根仍拒绝。"""
    real = tmp_path / 'real'
    real.mkdir()
    (real / 'result.vtk').touch()
    alias = tmp_path / 'alias'
    alias.symlink_to(real, target_is_directory=True)
    context = {'file_roots': {'root': {'name': 'Root', 'path': str(tmp_path)}}}
    result = list_server_files(context, 'root', 'alias')
    assert result['directory'] == 'alias'
    assert result['items'] == [{'name': 'result.vtk', 'path': 'alias/result.vtk', 'directory': False}]
    assert server_file_binding(context, 'root', 'alias/result.vtk')['bindings'][0]['path'] == str(real / 'result.vtk')


def test_cli_without_roots_inherits_environment_and_explicit_roots_replace_context(tmp_path, monkeypatch):
    """CLI不再把省略的清单填为空对象，显式参数则完整覆盖context目录。"""
    import sys
    import uvicorn
    from ai4e_viz import cli

    monkeypatch.setenv('AI4E_VIS_FILE_ROOT', str(tmp_path))
    runtime = Runtime()
    monkeypatch.setattr(app.state, 'runtime', runtime)
    monkeypatch.setattr(uvicorn, 'run', lambda *args, **kwargs: None)
    context_path = tmp_path / 'context.json'
    context_path.write_text(json.dumps({'username': 'alice'}))
    try:
        monkeypatch.setattr(sys, 'argv', ['ai4e-vis', '--context', str(context_path)])
        cli.main()
        assert runtime.context(app.state.default_context_id)['file_roots']['default']['path'] == str(tmp_path)
        context_path.write_text(json.dumps({'username': 'alice', 'file_roots': {'old': {'name': '旧', 'path': str(tmp_path)}}}))
        monkeypatch.setattr(sys, 'argv', ['ai4e-vis', '--context', str(context_path), '--file-root', '新=' + str(tmp_path)])
        cli.main()
        assert runtime.context(app.state.default_context_id)['file_roots'] == {'cli-0': {'name': '新', 'path': str(tmp_path)}}
    finally:
        runtime.shutdown()
