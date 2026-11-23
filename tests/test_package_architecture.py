"""安装布局及关键依赖方向，避免目录迁移后恢复旧装配。"""

import ast
from pathlib import Path
import tomllib

ROOT = Path(__file__).resolve().parents[1]
PACKAGE = ROOT / "src/ai4e_viz"


def test_business_and_kernel_do_not_import_interface_or_service():
    """业务不反向导入界面/服务，纯内核不导入Trame/HTTP。"""
    for path in (PACKAGE / "modules").rglob("*.py"):
        tree = ast.parse(path.read_text())
        for node in ast.walk(tree):
            names = [node.module or ""] if isinstance(node, ast.ImportFrom) else [v.name for v in node.names] if isinstance(node, ast.Import) else []
            for name in names:
                assert not name.startswith(("ai4e_viz.trameUI", "ai4e_viz.service")), path
                if "visEngine" in path.parts:
                    assert not name.startswith(("trame", "fastapi", "sqlite3")), path


def test_standard_package_has_all_runtime_assets():
    """发行入口与资源属于一个标准包，无sys.path注入和旧构建hook。"""
    data = tomllib.loads((ROOT / "pyproject.toml").read_text())
    assert data["tool"]["hatch"]["build"]["targets"]["wheel"]["packages"] == ["src/ai4e_viz"]
    assert "sys.path" not in (PACKAGE / "cli.py").read_text()
    for relative in ["trameUI/layout.py", "trameUI/dialogs/__init__.py", "trameUI/client/index.html", "trameUI/client/workspace.js", "service/session_worker.py", "resources/examples/turbine_blade_mesh.vtu"]:
        assert (PACKAGE / relative).is_file(), relative
    assert not (PACKAGE / "modules/visPhysField/trameUI").exists()
    assert not list((ROOT / ".context").rglob("*"))
