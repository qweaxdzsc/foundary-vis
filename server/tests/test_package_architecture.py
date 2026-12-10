"""安装布局及关键依赖方向，避免目录迁移后恢复旧装配。"""

import ast
from pathlib import Path
import tomllib

ROOT = Path(__file__).resolve().parents[1]
PACKAGE = ROOT / "src/ai4e_viz"


def test_business_and_kernel_do_not_import_interface_or_service():
    """业务不反向导入界面/服务，纯内核不导入Trame/HTTP，且七模块保持单向依赖边界。"""
    for path in (PACKAGE / "modules").rglob("*.py"):
        tree = ast.parse(path.read_text())
        for node in ast.walk(tree):
            names = [node.module or ""] if isinstance(node, ast.ImportFrom) else [v.name for v in node.names] if isinstance(node, ast.Import) else []
            for name in names:
                assert not name.startswith(("ai4e_viz.trameUI", "ai4e_viz.service")), path
                if "visEngine" in path.parts:
                    assert not name.startswith(("trame", "fastapi", "sqlite3")), path
                if "visTaskManage" in path.parts:
                    assert not name.startswith(("ai4e_viz.modules.visSession", "ai4e_viz.modules.visPhysField")), path
                if "visSession" in path.parts:
                    assert not name.startswith(("ai4e_viz.modules.visPhysField", "ai4e_viz.modules.visIO")), path
    oss_path = PACKAGE / "infrastructure/storage/oss.py"
    assert oss_path.is_file()
    tree = ast.parse(oss_path.read_text())
    for node in ast.walk(tree):
        names = [node.module or ""] if isinstance(node, ast.ImportFrom) else [v.name for v in node.names] if isinstance(node, ast.Import) else []
        for name in names:
            assert not name.startswith(("ai4e_viz.modules", "ai4e_viz.service")), (oss_path, name)


def test_standard_package_has_all_runtime_assets():
    """发行入口与资源属于一个标准包，无sys.path注入和旧构建hook。"""
    data = tomllib.loads((ROOT / "pyproject.toml").read_text())
    assert data["tool"]["hatch"]["build"]["targets"]["wheel"]["packages"] == ["src/ai4e_viz"]
    assert "sys.path" not in (PACKAGE / "cli.py").read_text()
    for relative in ["service/api.py", "service/session_worker.py", "service/rendering/runtime.py", "resources/examples/turbine_blade_mesh.vtu"]:
        assert (PACKAGE / relative).is_file(), relative
    assert not (PACKAGE / 'trameUI').exists()
    assert not any('trame-vuetify' in value for value in data['project']['dependencies'])
    api = (PACKAGE / 'service/api.py').read_text()
    assert 'StaticFiles' not in api and 'REPOSITORY_ROOT' not in api
    assert not (PACKAGE / "modules/visPhysField/trameUI").exists()
    assert not list((ROOT.parent / ".context").rglob("*"))


def test_cli_https_configuration_uses_existing_uvicorn(monkeypatch, tmp_path):
    """证书对经SSL加载后交给现有Uvicorn，HTTPS不另建服务或引入依赖。"""
    import ssl
    import sys
    from unittest.mock import Mock

    import uvicorn

    from ai4e_viz import cli

    checked = Mock()
    monkeypatch.setattr(ssl.SSLContext, 'load_cert_chain', checked)
    run = Mock()
    monkeypatch.setattr(uvicorn, 'run', run)
    monkeypatch.setattr(cli, 'check_workbench_dependencies', lambda: None)
    cert, key = tmp_path / 'fullchain.pem', tmp_path / 'privkey.pem'
    monkeypatch.setattr(sys, 'argv', ['ai4e-vis', '--ssl-certfile', str(cert), '--ssl-keyfile', str(key)])
    cli.main()
    checked.assert_called_once_with(cert, key)
    assert run.call_args.kwargs == {'host': '127.0.0.1', 'port': 8091,
                                   'ssl_certfile': str(cert), 'ssl_keyfile': str(key)}


def test_cli_https_rejects_partial_or_invalid_certificates(monkeypatch, tmp_path):
    """缺一项、证书缺失或证书无效均在创建运行时之前失败，不降级HTTP。"""
    import sys
    from unittest.mock import Mock

    import pytest
    import uvicorn

    from ai4e_viz import cli

    run = Mock()
    monkeypatch.setattr(uvicorn, 'run', run)
    cert, key = tmp_path / 'fullchain.pem', tmp_path / 'privkey.pem'
    monkeypatch.delenv('AI4E_VIS_SSL_CERTFILE', raising=False)
    monkeypatch.delenv('AI4E_VIS_SSL_KEYFILE', raising=False)
    for flags in (['--ssl-certfile', str(cert)], ['--ssl-keyfile', str(key)],
                  ['--ssl-certfile', str(cert), '--ssl-keyfile', str(key)]):
        monkeypatch.setattr(sys, 'argv', ['ai4e-vis', *flags])
        with pytest.raises(SystemExit) as error:
            cli.main()
        assert error.value.code == 2
    cert.write_text('invalid certificate')
    key.write_text('invalid private key')
    with pytest.raises(SystemExit) as error:
        cli.main()
    assert error.value.code == 2
    run.assert_not_called()
