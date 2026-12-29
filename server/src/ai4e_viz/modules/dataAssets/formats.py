"""可视化支持格式：唯一来源是 resources/formats.json，并补充通用几何与并行 VTK 网格读取后缀。"""

import json
import os
from copy import deepcopy
from pathlib import Path

FORMATS_FILE = Path(__file__).resolve().parents[2] / 'resources/formats.json'
VIEWS = ('mesh', 'tensor', 'table', 'chart', 'text', 'image', 'video')
# 单个可视化会话资产与自动开窗上限；可通过环境变量覆盖，作为前后端统一配置的唯一来源。
DEFAULT_MAX_SESSION_ASSETS = 20
DEFAULT_AUTO_OPEN_WINDOWS = 4
# 并行分片 VTK 网格格式（与 VTK 读取器对齐，允许上传、服务器浏览与作业导入）。
EXTRA_MESH_SUFFIXES = frozenset({'.pvtu', '.pvtp', '.pvti', '.pvtr', '.pvts'})
COMPOSITE_INDEX_SUFFIXES = frozenset({'.pvd', '.vtm', '.pvtu', '.pvtp', '.pvti', '.pvtr', '.pvts', '.gltf'})


def _positive_env(name, default):
    raw = os.getenv(name)
    if raw is not None and raw.strip().isdigit() and int(raw.strip()) > 0:
        return int(raw.strip())
    return default


def session_limits():
    """单会话可视化资产上限与批量导入默认自动开窗数。"""
    return {
        'max_session_assets': _positive_env('AI4E_VIZ_MAX_SESSION_ASSETS', DEFAULT_MAX_SESSION_ASSETS),
        'auto_open_windows': _positive_env('AI4E_VIZ_AUTO_OPEN_WINDOWS', DEFAULT_AUTO_OPEN_WINDOWS),
    }


def load_formats(path=FORMATS_FILE):
    """读取并校验配置；配置错误直接报错，不悄悄退回默认格式。"""
    data = json.loads(Path(path).read_text(encoding='utf-8'))
    categories = data.get('categories')
    if not isinstance(categories, list) or not categories:
        raise ValueError('formats.json 缺少 categories')
    seen = set()
    for item in categories:
        for key in ('id', 'label', 'icon', 'view', 'opens'):
            if not isinstance(item.get(key), str) or not item[key].strip():
                raise ValueError(f'formats.json 大类缺少 {key}')
        if item['id'] in seen:
            raise ValueError(f"formats.json 大类重复：{item['id']}")
        seen.add(item['id'])
        if item['view'] not in VIEWS:
            raise ValueError(f"formats.json 大类 {item['id']} 的 view 只能是 {'/'.join(VIEWS)}")
        suffixes = item.get('suffixes')
        if not isinstance(suffixes, list) or not suffixes or len(set(suffixes)) != len(suffixes):
            raise ValueError(f"formats.json 大类 {item['id']} 的 suffixes 为空或重复")
        for suffix in suffixes:
            if not isinstance(suffix, str) or not suffix.startswith('.') or suffix != suffix.lower() or len(suffix) < 2:
                raise ValueError(f"formats.json 后缀须为小写且以点开头：{suffix}")
    return {'categories': [{key: deepcopy(item[key]) for key in ('id', 'label', 'icon', 'view', 'opens', 'suffixes')}
                           for item in categories]}


FORMATS = load_formats()
CATEGORIES = {item['id']: item['label'] for item in FORMATS['categories']}


def _suffixes(views):
    return frozenset(s for item in FORMATS['categories'] if item['view'] in views for s in item['suffixes'])


MESH_SUFFIXES = _suffixes({'mesh'})
ALL_MESH_SUFFIXES = MESH_SUFFIXES | EXTRA_MESH_SUFFIXES
TENSOR_SUFFIXES = _suffixes({'tensor'})
IMAGE_SUFFIXES = _suffixes({'image'})
VIDEO_SUFFIXES = _suffixes({'video'})
MEDIA_SUFFIXES = IMAGE_SUFFIXES | VIDEO_SUFFIXES
PREVIEW_DATA_SUFFIXES = _suffixes({'tensor', 'table', 'chart', 'text'})
DATA_SUFFIXES = _suffixes(set(VIEWS) - {'mesh'})
ALL_SUFFIXES = MESH_SUFFIXES | DATA_SUFFIXES
UPLOAD_ALL_SUFFIXES = ALL_MESH_SUFFIXES | DATA_SUFFIXES


def categories_of(suffix):
    """后缀所属的大类，按配置顺序；第一个就是默认打开方式。"""
    suffix = suffix.lower()
    found = [item for item in FORMATS['categories'] if suffix in item['suffixes']]
    if not found and suffix in EXTRA_MESH_SUFFIXES:
        return [item for item in FORMATS['categories'] if item['view'] == 'mesh']
    return found


def format_fields(name):
    """作业产物等文件的格式说明：后缀、所属大类、默认打开视图；不支持时返回空。"""
    suffix = Path(name).suffix.lower()
    found = categories_of(suffix)
    if not found:
        return {}
    return {'suffix': suffix, 'categories': [item['id'] for item in found], 'view': found[0]['view']}


def public_formats():
    """给前端与 Studio 的配置副本（含会话资产上限与自动开窗配置）。"""
    return {**deepcopy(FORMATS), 'limits': session_limits()}
