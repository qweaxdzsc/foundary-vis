"""可視化资产索引的任务目录存储；不使用全局资产数据库。"""

from pathlib import Path

from ai4e_viz.infrastructure.storage.atomic import contained, identity, read_json, write_json


def _checked_root(raw: str | Path) -> Path:
    """校验目录位于源码与仓库之外，拒绝把运行数据落进代码树。"""
    root = Path(raw).expanduser().resolve()
    package_root = Path(__file__).resolve().parents[2]
    if root == package_root or root.is_relative_to(package_root):
        raise ValueError("storage_inside_package")
    for ancestor in package_root.parents:
        if (ancestor / ".git").exists() and root.is_relative_to(ancestor):
            raise ValueError("storage_inside_repository")
    return root


def scope_root(scope: dict, *, write: bool = False) -> Path:
    """只接受服务注入的明确作用域；写入核对只读状态。"""
    if not all(scope.get(key) for key in ("root", "project_id", "task_id", "scope_id")):
        raise ValueError("storage_scope_required")
    if write and not scope.get("writable", False):
        raise ValueError("storage_scope_read_only")
    return _checked_root(scope["root"])


def readable_roots(scope: dict) -> list[Path]:
    """返回主写入目录及历史个人目录只读回落清单；主目录始终排第一。"""
    primary = scope_root(scope)
    roots = [primary]
    for raw in scope.get("legacy_roots") or ():
        try:
            cand = _checked_root(raw)
        except ValueError:
            continue
        if cand not in roots:
            roots.append(cand)
    return roots


def asset_root(scope: dict, asset_id: str) -> Path:
    """取得主作用域内指定资产目录（写入始终落任务共享根）。"""
    return contained(scope_root(scope), identity(asset_id))


def asset_root_for_read(scope: dict, asset_id: str) -> Path:
    """按任务共享根优先、旧个人目录只读回落定位资产目录。"""
    ident = identity(asset_id)
    for root in readable_roots(scope):
        folder = contained(root, ident)
        if (folder / "asset.json").is_file():
            return folder
    return contained(scope_root(scope), ident)


def _read_asset_from_folder(scope: dict, folder: Path) -> dict:
    """从指定目录读取资产索引并严格核验所属项目与任务。"""
    value = read_json(contained(folder, "asset.json"))
    if any(value[key] != scope[key] for key in ("project_id", "task_id")):
        raise ValueError("asset_scope_mismatch")
    return value


def get_asset(scope: dict, asset_id: str) -> dict:
    """读取资产索引并核验所属项目与任务，兼容历史个人目录只读回落。"""
    return _read_asset_from_folder(scope, asset_root_for_read(scope, asset_id))


def list_assets(scope: dict) -> list[dict]:
    """扫描任务共享目录并只读合并历史个人目录；同 ID 以任务共享目录优先。"""
    merged: dict[str, dict] = {}
    for root in readable_roots(scope):
        if not root.exists():
            continue
        for folder in sorted(root.iterdir()):
            if folder.name.startswith(".") or not folder.is_dir() or not (folder / "asset.json").is_file():
                continue
            try:
                value = _read_asset_from_folder(scope, folder)
            except (ValueError, KeyError, OSError):
                continue
            vid = str(value.get("visualization_id") or folder.name)
            if vid not in merged:
                merged[vid] = value
    return list(merged.values())


def commit_index(scope: dict, value: dict) -> None:
    """最后提交资产索引，配置修订可先写入但未提交前不可见。"""
    scope_root(scope, write=True)
    write_json(contained(asset_root(scope, value["visualization_id"]), "asset.json"), value)
