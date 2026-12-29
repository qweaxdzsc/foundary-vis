"""外部来源是只读绑定，实际位置只存在运行上下文，不进入保存配置。"""
from pathlib import Path
import hashlib
import json
from urllib.parse import unquote
import xml.etree.ElementTree as ET
from ai4e_viz.infrastructure.storage.atomic import contained

COMPOSITE_SUFFIXES = ('.pvd', '.vtm', '.pvtu', '.pvti', '.pvtp', '.pvtr', '.pvts', '.gltf')
# PVD 超过该依赖数时采用轻量 stat 指纹（大小与修改时间）并按当前帧按需核验，避免百帧 OSS 全量哈希卡顿。
LIGHTWEIGHT_PVD_DEPENDENCY_THRESHOLD = 8


def fingerprint(path: Path) -> str:
    """流式计算文件或目录成员身份，不复制原数据。"""
    digest = hashlib.sha256()
    paths = sorted(p for p in path.rglob('*') if p.is_file()) if path.is_dir() else [path]
    for entry in paths:
        if path.is_dir():
            if not entry.resolve().is_relative_to(path.resolve()):
                raise ValueError('source_member_outside_root')
            digest.update(str(entry.relative_to(path)).encode())
            digest.update(fingerprint(entry).encode())
            continue
        with entry.open('rb') as stream:
            for block in iter(lambda: stream.read(1024 * 1024), b''):
                digest.update(block)
    return digest.hexdigest()


def _verify_entry(base: Path, dependency: dict) -> None:
    """校验单条外部依赖成员存在且未越界、未篡改。"""
    child = contained(base, dependency['member'])
    if not child.is_file():
        raise ValueError('source_revision_mismatch')
    if dependency.get('mode') == 'stat':
        try:
            st = child.stat()
        except OSError as exc:
            raise ValueError('source_revision_mismatch') from exc
        if st.st_size != dependency.get('size') or st.st_mtime_ns != dependency.get('mtime_ns'):
            raise ValueError('source_revision_mismatch')
        return
    if fingerprint(child) != dependency.get('revision'):
        raise ValueError('source_revision_mismatch')


def verify_dependency_member(binding: dict, base_dir: Path, target: Path) -> None:
    """按需校验当前选中的 PVD 帧文件（及其嵌套复合子块），避免每次切帧全量扫描全部时间步。"""
    dependencies = binding.get('dependencies') or []
    if not dependencies:
        if not Path(target).is_file():
            raise ValueError('source_revision_mismatch')
        return
    base = Path(base_dir).resolve()
    resolved = Path(target).resolve()
    if not resolved.is_relative_to(base) or not resolved.is_file():
        raise ValueError('source_revision_mismatch')
    by_member = {item['member']: item for item in dependencies if isinstance(item, dict) and item.get('member')}
    rel = resolved.relative_to(base).as_posix()
    entry = by_member.get(rel)
    if entry is not None:
        _verify_entry(base, entry)
    if resolved.suffix.lower() in COMPOSITE_SUFFIXES:
        present, missing = inspect_composite_references(resolved)
        if missing:
            raise ValueError('source_revision_mismatch')
        for member_path in present:
            if not member_path.is_relative_to(base):
                raise ValueError('source_revision_mismatch')
            sub_rel = member_path.relative_to(base).as_posix()
            sub_entry = by_member.get(sub_rel)
            if sub_entry is not None:
                _verify_entry(base, sub_entry)


def resolve_external(source: dict, bindings: list[dict], *, verify_all_dependencies: bool = True) -> dict:
    """按固定引用解析宿主授权绑定，缺失和内容变化分别报错；时序按帧读取可只核验当前帧。"""
    ref = source['ref']
    binding = next((b for b in bindings if all(b['ref'].get(k) == ref.get(k) for k in ('project_id', 'asset_id', 'revision', 'member'))), None)
    if binding is None:
        raise ValueError('source_binding_missing: ' + ref['asset_id'])
    path = Path(binding['path']).resolve()
    if not path.exists():
        raise FileNotFoundError('source_missing: ' + ref['asset_id'])
    if fingerprint(path) != binding.get('fingerprint', ref['revision']):
        raise ValueError('source_revision_mismatch: ' + ref['asset_id'])
    if source.get('data_revision') and source['data_revision'] != binding.get('data_revision'):
        raise ValueError('source_revision_mismatch')
    dependencies = binding.get('dependencies', [])
    if verify_all_dependencies:
        for dependency in dependencies:
            _verify_entry(path.parent, dependency)
    else:
        # 按帧读取模式下跳过轻量 PVD 帧全量遍历（由当前帧按需核验），但仍校验非轻量依赖。
        for dependency in dependencies:
            if dependency.get('mode') != 'stat':
                _verify_entry(path.parent, dependency)
    return {**binding, 'path': path}


def _gltf_external_uris(path: Path) -> list[str]:
    """提取 glTF JSON 中引用的本地外部 buffer 与纹理 URI（忽略 data: 与网络地址）。"""
    try:
        doc = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return []
    if not isinstance(doc, dict):
        return []
    refs: list[str] = []
    for section in ('buffers', 'images'):
        items = doc.get(section)
        if not isinstance(items, list):
            continue
        for item in items:
            if not isinstance(item, dict):
                continue
            uri = item.get('uri')
            if not isinstance(uri, str):
                continue
            cleaned = uri.strip()
            if not cleaned or cleaned.startswith(('data:', 'http://', 'https://')):
                continue
            refs.append(unquote(cleaned))
    return refs


def _composite_members(current: Path) -> list[str]:
    """提取复合 VTK XML 或 glTF JSON 声明的外部相对路径列表。"""
    suffix = current.suffix.lower()
    if suffix == '.gltf':
        return _gltf_external_uris(current)
    try:
        tree = ET.parse(current)
    except (ET.ParseError, OSError):
        return []
    return [m for node in tree.iter() if (m := (node.attrib.get('file') or node.attrib.get('Source')))]


def inspect_composite_references(path: Path) -> tuple[list[Path], list[str]]:
    """轻量递归解析复合 VTK XML 或 glTF 的引用路径，不计算文件内容哈希，分别返回存在成员与缺失成员。"""
    root = path.resolve()
    base = root.parent
    present: list[Path] = []
    missing: list[str] = []
    visited = {root}

    def collect(current: Path):
        if current.suffix.lower() not in COMPOSITE_SUFFIXES:
            return
        for member in _composite_members(current):
            candidate = (current.parent / member).resolve()
            if not candidate.is_relative_to(base):
                missing.append(member)
                continue
            if not candidate.is_file():
                rel = (current.parent / member).as_posix()
                try:
                    rel = (current.parent / member).relative_to(base).as_posix()
                except ValueError:
                    rel = member
                if rel not in missing:
                    missing.append(rel)
                continue
            if candidate in visited:
                continue
            visited.add(candidate)
            present.append(candidate)
            collect(candidate)

    collect(root)
    return present, missing


def dependency_snapshot(path: Path) -> list[dict]:
    """固定复合 VTK / glTF 的递归成员；阻止越界、循环与遗漏深层数据修订，大帧数 PVD 自动采用轻量 stat 快照。"""
    path = path.resolve()
    children: list[Path] = []
    visited = {path}

    def collect(current: Path):
        """递归收集去重后的授权成员，先验证全部路径合法存在。"""
        if current.suffix.lower() not in COMPOSITE_SUFFIXES:
            return
        for member in _composite_members(current):
            child = (current.parent / member).resolve()
            if not child.is_relative_to(path.parent) or not child.is_file():
                raise ValueError('source_member_outside_root_or_missing')
            if child in visited:
                continue
            visited.add(child)
            children.append(child)
            collect(child)

    collect(path)
    use_stat = path.suffix.lower() == '.pvd' and len(children) > LIGHTWEIGHT_PVD_DEPENDENCY_THRESHOLD
    entries: list[dict] = []
    for child in children:
        rel = child.relative_to(path.parent).as_posix()
        if use_stat:
            st = child.stat()
            entries.append({'member': rel, 'size': st.st_size, 'mtime_ns': st.st_mtime_ns, 'mode': 'stat'})
        else:
            entries.append({'member': rel, 'revision': fingerprint(child)})
    return entries
