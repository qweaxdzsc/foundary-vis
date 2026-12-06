"""受控服务器目录与包内案例；只读引用原文件，不写入上传资产库。"""

import hashlib
import json
import os
from pathlib import Path
import re
from uuid import uuid4

from ai4e_viz.infrastructure.storage.atomic import contained
from .externalSources import fingerprint
from .dataPreview import DATA_SUFFIXES

MESH_SUFFIXES = {'.vtk', '.vtu', '.vtp', '.vti', '.vts', '.vtr', '.vtkhdf', '.vtkh5', '.vtm', '.pvd'}
EXAMPLE_DIR = Path(__file__).resolve().parents[2] / 'resources/examples'
EXAMPLES = {
    'blunt-fin-flow': ('三维翼片外流场（Blunt Fin）', EXAMPLE_DIR / 'blunt_fin_external_flow.vtk'),
    'turbine-blade': ('涡轮叶片', EXAMPLE_DIR / 'turbine_blade_mesh.vtu'),
}
# 小案例按大类组织在 cases/ 下，由 scripts/make-examples.py 生成清单；数据类案例经只读的内置根读取。
CASE_DIR = EXAMPLE_DIR / 'cases'
EXAMPLE_ROOT_ID = '_examples'   # 以下划线开头，部署配置的目录身份不可能与之重名
CATEGORIES = {'mesh': '三维网格', 'tensor': '张量', 'table': '二维表格', 'chart': '折线图', 'text': '文本'}


def _cases():
    """读取小案例清单；清单缺失时只有两个大网格案例。"""
    index = CASE_DIR / 'index.json'
    return json.loads(index.read_text(encoding='utf-8')) if index.exists() else []


CASES = {item['id']: item for item in _cases()}
PAGE_SIZE = 100


def normalize_file_roots(grants):
    """冻结可信配置的已有绝对目录，拒绝错误配置而不回落到全部目录。"""
    if not isinstance(grants, dict):
        raise ValueError('文件浏览根必须为目录授权对象')
    roots = {}
    for key, value in grants.items():
        if not isinstance(key, str) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_-]{0,63}', key):
            raise ValueError('目录身份只能包含字母、数字、下划线和连字符')
        if not isinstance(value, dict) or not isinstance(value.get('path'), str) or not isinstance(value.get('name'), str) or not value['name'].strip():
            raise ValueError('文件浏览根必须提供名称和绝对目录')
        path = Path(value['path'])
        if not path.is_absolute() or not path.is_dir():
            raise ValueError('文件浏览根必须是已有绝对目录')
        roots[key] = {'name': value['name'], 'path': str(path.resolve())}
    return roots


def default_file_roots():
    """环境变量提供默认范围；没有配置时列出进程可访问的文件系统根。"""
    configured = os.environ.get('AI4E_VIS_FILE_ROOT', '').strip()
    if configured:
        return normalize_file_roots({'default': {'name': configured, 'path': configured}})
    # 保留旧的多目录配置。显式空对象仍表示禁止浏览，空字符串等同未配置。
    multiple = os.environ.get('AI4E_VIS_FILE_ROOTS', '').strip()
    if multiple:
        values = json.loads(multiple)
        if not isinstance(values, dict):
            raise ValueError('AI4E_VIS_FILE_ROOTS 必须是名称到绝对目录的 JSON 对象')
        return normalize_file_roots({f'configured-{index}': {'name': name, 'path': path}
                                     for index, (name, path) in enumerate(values.items())})
    # Windows逐盘授权根，POSIX从/开始；容器和操作系统自身的读权限仍然有效。
    drives = os.listdrives() if hasattr(os, 'listdrives') else [Path('/').anchor]
    return normalize_file_roots({f'filesystem-{index}': {'name': '服务器文件系统 ' + path, 'path': path}
                                 for index, path in enumerate(drives)})


def file_roots(context):
    """只公开部署者提供的根名称和身份，不公开服务器绝对路径。"""
    return [{'text': value['name'], 'value': key} for key, value in context.get('file_roots', {}).items()]


def server_path(context, root_id, relative='', *, directory=False, suffixes=MESH_SUFFIXES):
    """约束相对路径及符号链接，根目录只可用于列表而不可当作文件打开。"""
    if root_id == EXAMPLE_ROOT_ID:
        # 内置案例根随包只读，所有用户可用；只允许打开清单登记过的案例文件，不允许浏览目录。
        if directory or relative not in {item['path'] for item in CASES.values()}:
            raise ValueError('未知案例')
        root = {'path': str(CASE_DIR)}
    else:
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
    if not directory and (not path.is_file() or path.suffix.lower() not in suffixes):
        raise ValueError('请选择支持的 VTK 文件' if suffixes is MESH_SUFFIXES else '请选择支持的数据文件')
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
    # 返回用户沿面包屑选择的逻辑路径。/tmp等根内软链接解析后不能改写响应目录身份。
    logical = '' if directory in ('', '.') else Path(directory).as_posix()
    for entry in path.iterdir():
        # 允许浏览隐藏目录；过滤越界软链接，并跳过无法读取元数据的单个目录项。
        try:
            if not entry.resolve().is_relative_to(base):
                continue
            is_directory = entry.is_dir()
            suffix = entry.suffix.lower() if entry.is_file() else ''
        except (OSError, RuntimeError):
            continue
        # 网格文件进三维场景；数据文件（CSV/TXT/NPY/NPZ/PT）以表格、文本或折线视图打开。
        if is_directory or suffix in MESH_SUFFIXES or suffix in DATA_SUFFIXES:
            item = {'name': entry.name, 'path': (logical + '/' if logical else '') + entry.name, 'directory': is_directory}
            if suffix in DATA_SUFFIXES:
                item['kind'] = 'data'
            entries.append(item)
    entries.sort(key=lambda item: (not item['directory'], item['name'].casefold()))
    return {'username': context.get('username'), 'roots': roots, 'root_id': root_id, 'directory': logical,
            'items': entries[offset:offset + PAGE_SIZE], 'offset': offset, 'more': len(entries) > offset + PAGE_SIZE}


def locate_server_file(context, location):
    """将粘贴的服务器绝对路径转换为已有授权根内定位，不增加目录权限。"""
    # Finder 的“复制为路径”可能带成对引号；不展开变量、用户目录或执行URL。
    text = location.strip()
    if len(text) > 1 and text[0] == text[-1] and text[0] in ('"', "'"):
        text = text[1:-1]
    path = Path(text)
    if not path.is_absolute() or '..' in path.parts:
        raise ValueError('请输入服务器上的完整绝对路径')
    for root_id, root in sorted(context.get('file_roots', {}).items(), key=lambda item: len(item[1]['path']), reverse=True):
        base = Path(root['path'])
        # 同时验证逻辑路径与软链接实际落点，不能用定位接口绕过目录授权。
        if not path.is_relative_to(base):
            continue
        relative = path.relative_to(base).as_posix()
        _, resolved = server_path(context, root_id, relative, directory=path.is_dir())
        is_directory = resolved.is_dir()
        folder = path if is_directory else path.parent
        directory = '' if folder == base else folder.relative_to(base).as_posix()
        return {'root_id': root_id, 'directory': directory,
                'selection': None if is_directory else {'root_id': root_id, 'path': relative}}
    raise ValueError('路径不在本次授权目录范围内')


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


def _case_size(item):
    """案例主文件加附属文件（VTM 子块、PVD 时间步）的总字节数。"""
    files = [CASE_DIR / item['path']]
    for extra in item.get('extras', []):
        target = CASE_DIR / extra
        files += [p for p in target.rglob('*') if p.is_file()] if target.is_dir() else [target]
    return sum(f.stat().st_size for f in files)


def list_examples():
    """案例单独列出，绝不作为新工作区的默认来源。按大类返回：网格案例进三维视口，其余在数据视图打开。"""
    items = [{'id': key, 'name': name, 'category': 'mesh', 'category_label': CATEGORIES['mesh'], 'view': 'mesh',
              'format': path.suffix[1:], 'size': path.stat().st_size} for key, (name, path) in EXAMPLES.items()]
    for item in CASES.values():
        entry = {'id': item['id'], 'name': item['name'], 'category': item['category'], 'category_label': CATEGORIES[item['category']],
                 'view': item['view'], 'format': Path(item['path']).suffix[1:], 'size': _case_size(item)}
        if item['view'] != 'mesh':
            # 数据视图按「根身份 + 相对路径」读取，与服务器文件同一套接口。
            entry.update(root_id=EXAMPLE_ROOT_ID, path=item['path'])
        items.append(entry)
    order = list(CATEGORIES)
    return sorted(items, key=lambda value: order.index(value['category']))


def example_binding(identity):
    """只允许选择随包案例身份，不接收案例文件路径；只有网格案例能进三维场景。"""
    if identity in EXAMPLES:
        name, path = EXAMPLES[identity]
        return source_binding(path, name)
    item = CASES.get(identity)
    if item is None:
        raise ValueError('未知案例')
    if item['view'] != 'mesh':
        raise ValueError('该案例是数据文件，请在数据视图中打开')
    if not item.get('blocks'):
        return source_binding(CASE_DIR / item['path'], item['name'])
    # 多块案例：同一文件按清单逐块成为独立来源，共用一个文件绑定。
    parts = [source_binding(CASE_DIR / item['path'], f"{item['name']} · {block['name']}", block['block']) for block in item['blocks']]
    return {'sources': [part['sources'][0] for part in parts], 'bindings': parts[0]['bindings']}
