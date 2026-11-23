"""受控服务器目录与包内案例；只读引用原文件，不写入上传资产库。"""

import hashlib
from pathlib import Path
from uuid import uuid4

from ai4e_viz.infrastructure.storage.atomic import contained
from .externalSources import fingerprint

MESH_SUFFIXES = {'.vtk', '.vtu', '.vtp', '.vti', '.vts', '.vtr', '.vtkhdf', '.vtkh5', '.vtm', '.pvd'}
EXAMPLES = {'turbine-blade': ('涡轮叶片', Path(__file__).resolve().parents[2] / 'resources/examples/turbine_blade_mesh.vtu')}
PAGE_SIZE = 100


def file_roots(context):
    """只公开部署者提供的根名称和身份，不公开服务器绝对路径。"""
    return [{'text': value['name'], 'value': key} for key, value in context.get('file_roots', {}).items()]


def server_path(context, root_id, relative='', *, directory=False):
    """约束相对路径及符号链接，根目录只可用于列表而不可当作文件打开。"""
    root = context.get('file_roots', {}).get(root_id)
    if root is None:
        raise ValueError('未授权的文件目录')
    base = Path(root['path'])
    if base.resolve() != base:
        raise ValueError('授权目录已变更，请重新登记')
    path = base if directory and relative in ('', '.') else contained(base, relative)
    if not path.exists():
        raise FileNotFoundError('所选文件或目录不存在')
    if directory and not path.is_dir():
        raise ValueError('请选择目录')
    if not directory and (not path.is_file() or path.suffix.lower() not in MESH_SUFFIXES):
        raise ValueError('请选择支持的 VTK 文件')
    return base, path


def list_server_files(context, root_id='', directory='', offset=0):
    """分页浏览可读目录，仅检查元数据，不扫描文件内容或计算摘要。"""
    roots = file_roots(context)
    if not roots:
        return {'username': context.get('username'), 'roots': [], 'root_id': '', 'directory': '', 'items': [], 'offset': 0, 'more': False}
    root_id = root_id or roots[0]['value']
    base, path = server_path(context, root_id, directory, directory=True)
    if offset < 0:
        raise ValueError('无效的目录分页')
    entries = []
    for entry in path.iterdir():
        # 不展示隐藏文件或可跳出授权目录的软链接；打开时仍须重新校验。
        if entry.name.startswith('.') or not entry.resolve().is_relative_to(base):
            continue
        if entry.is_dir() or entry.is_file() and entry.suffix.lower() in MESH_SUFFIXES:
            entries.append({'name': entry.name, 'path': entry.relative_to(base).as_posix(), 'directory': entry.is_dir()})
    entries.sort(key=lambda item: (not item['directory'], item['name'].casefold()))
    return {'username': context.get('username'), 'roots': roots, 'root_id': root_id, 'directory': '' if path == base else path.relative_to(base).as_posix(),
            'items': entries[offset:offset + PAGE_SIZE], 'offset': offset, 'more': len(entries) > offset + PAGE_SIZE}


def source_binding(path, name, block=None):
    """为原位置创建固定来源身份；实际网格验证由场景的原子加载完成。"""
    ref = {'asset_id': 'file-' + hashlib.sha256(str(path).encode()).hexdigest()[:24], 'revision': fingerprint(path)}
    source = {'id': uuid4().hex, 'name': name, 'ref': ref}
    if block is not None:
        if isinstance(block, bool) or not isinstance(block, int) or block < 0:
            raise ValueError('网格块编号必须为非负整数')
        source['block'] = block
    return {'sources': [source], 'bindings': [{'ref': ref, 'path': str(path)}]}


def server_file_binding(context, root_id, relative, block=None):
    """将授权根内单个文件作为只读来源；不复制、不移动、不登记上传记录。"""
    _, path = server_path(context, root_id, relative)
    return source_binding(path, path.name, block)


def list_examples():
    """案例单独列出，绝不作为新工作区的默认来源。"""
    return [{'id': key, 'name': value[0]} for key, value in EXAMPLES.items()]


def example_binding(identity):
    """只允许选择随包案例身份，不接收案例文件路径。"""
    if identity not in EXAMPLES:
        raise ValueError('未知案例')
    name, path = EXAMPLES[identity]
    return source_binding(path, name)
