"""数据文件表格/文本预览：CSV、TXT、NPY、NPZ、PT 的分页、成员和越权约束。"""
import io
import pickle
import sys
import types
import zipfile
from collections import OrderedDict

import numpy as np
import pytest

from ai4e_viz.modules.dataAssets.dataPreview import preview_data_file
from ai4e_viz.modules.dataAssets.serverFiles import list_server_files, server_path, DATA_SUFFIXES


def _write_fake_pt(path, tensors):
    """不依赖 torch 生成与 torch.save 相同结构的 zip：data.pkl + data/<键>。"""
    torch = types.ModuleType('torch'); utils = types.ModuleType('torch._utils')
    class FloatStorage: pass
    FloatStorage.__module__ = 'torch'; FloatStorage.__qualname__ = 'FloatStorage'
    def _rebuild_tensor_v2(*args): pass
    _rebuild_tensor_v2.__module__ = 'torch._utils'; _rebuild_tensor_v2.__qualname__ = '_rebuild_tensor_v2'
    torch.FloatStorage = FloatStorage; utils._rebuild_tensor_v2 = _rebuild_tensor_v2; torch._utils = utils
    saved = {name: sys.modules.get(name) for name in ('torch', 'torch._utils')}
    sys.modules['torch'] = torch; sys.modules['torch._utils'] = utils
    storages = {}

    class Tensor:
        """序列化时化成 _rebuild_tensor_v2(storage, 0, shape, stride, False, {})。"""
        def __init__(self, key, array):
            self.key, self.array = key, array
        def __reduce__(self):
            stride = tuple(s // self.array.itemsize for s in self.array.strides)
            return (_rebuild_tensor_v2, (('storage', FloatStorage, self.key, 'cpu', self.array.size), 0, self.array.shape, stride, False, OrderedDict()))

    class Pickler(pickle.Pickler):
        def persistent_id(self, obj):
            return obj if isinstance(obj, tuple) and obj and obj[0] == 'storage' else None

    try:
        payload = OrderedDict()
        for index, (name, array) in enumerate(tensors.items()):
            array = np.ascontiguousarray(array, dtype='<f4'); storages[str(index)] = array.tobytes()
            payload[name] = Tensor(str(index), array)
        buffer = io.BytesIO(); Pickler(buffer, protocol=2).dump(payload)
    finally:
        for name, module in saved.items():
            if module is None: sys.modules.pop(name, None)
            else: sys.modules[name] = module
    with zipfile.ZipFile(path, 'w') as archive:
        archive.writestr('archive/data.pkl', buffer.getvalue())
        for key, raw in storages.items():
            archive.writestr(f'archive/data/{key}', raw)


def test_csv_header_paging_and_numbers(tmp_path):
    """CSV 首行是表头，数字列转数值，分页只返回所需行并给出总行数。"""
    path = tmp_path / 'probe.csv'
    path.write_text('time,x,p\n' + ''.join(f'{i*0.1:.1f},{i},{100+i}\n' for i in range(50)))
    page = preview_data_file(path, offset=10, limit=5)
    assert page['kind'] == 'table' and page['columns'] == ['time', 'x', 'p']
    assert page['total_rows'] == 50 and len(page['rows']) == 5
    assert page['rows'][0] == [1.0, 10.0, 110.0]
    assert page['text'].startswith('time,x,p')


def test_headerless_csv_counts_first_row(tmp_path):
    """无表头 CSV 的第一行算作第 0 行数据。"""
    path = tmp_path / 'raw.csv'; path.write_text('1,2\n3,4\n5,6\n')
    page = preview_data_file(path, offset=1, limit=1)
    assert page['columns'] == ['0', '1'] and page['total_rows'] == 3 and page['rows'] == [[3.0, 4.0]]


def test_txt_numeric_becomes_table_and_prose_stays_text(tmp_path):
    """规整数字列的 TXT 同时给表格；普通文本只给文本。"""
    numeric = tmp_path / 'loss.txt'; numeric.write_text('# step loss\nstep loss\n1 0.5\n2 0.25\n')
    page = preview_data_file(numeric)
    assert page['kind'] == 'table' and page['columns'] == ['step', 'loss'] and page['rows'] == [[1.0, 0.5], [2.0, 0.25]]
    prose = tmp_path / 'log.txt'; prose.write_text('训练开始\nepoch 1 done\n')
    page = preview_data_file(prose)
    assert page['kind'] == 'text' and '训练开始' in page['text'] and page['rows'] == []


def test_npy_and_npz_members_and_nd_flatten(tmp_path):
    """NPY 单数组；NPZ 列出成员并可切换；三维数组按首轴展开并说明。"""
    np.save(tmp_path / 'u.npy', np.arange(6, dtype=np.float32).reshape(3, 2))
    page = preview_data_file(tmp_path / 'u.npy')
    assert page['shape'] == [3, 2] and page['columns'] == ['0', '1'] and page['rows'][2] == [4.0, 5.0]
    np.savez(tmp_path / 'f.npz', a=np.arange(4), b=np.zeros((2, 3, 4)))
    page = preview_data_file(tmp_path / 'f.npz')
    assert [m['name'] for m in page['members']] == ['a', 'b'] and page['member'] == 'a' and page['rows'] == [[0], [1], [2], [3]]
    page = preview_data_file(tmp_path / 'f.npz', member='b')
    assert page['total_rows'] == 2 and len(page['columns']) == 12 and '拍平' in page['note']
    with pytest.raises(ValueError):
        preview_data_file(tmp_path / 'f.npz', member='missing')


def test_nan_stays_visible_text(tmp_path):
    """NaN/Inf 不伪装成数字，JSON 可表达。"""
    np.save(tmp_path / 'n.npy', np.array([1.0, np.nan, np.inf]))
    assert preview_data_file(tmp_path / 'n.npy')['rows'] == [[1.0], ['nan'], ['inf']]


def test_pt_without_torch_reads_tensor_dict(tmp_path):
    """没有 torch 也能读张量字典，形状与数值保持。"""
    path = tmp_path / 'weights.pt'
    _write_fake_pt(path, {'weight': np.arange(6).reshape(2, 3), 'bias': np.array([0.5, 1.5])})
    page = preview_data_file(path)
    assert [m['name'] for m in page['members']] == ['weight', 'bias']
    assert page['rows'] == [[0.0, 1.0, 2.0], [3.0, 4.0, 5.0]]
    assert preview_data_file(path, member='bias')['rows'] == [[0.5], [1.5]]


def test_pt_rejects_arbitrary_objects(tmp_path):
    """pickle 里出现白名单外的全局对象直接拒绝，不执行。"""
    path = tmp_path / 'evil.pt'
    with zipfile.ZipFile(path, 'w') as archive:
        archive.writestr('archive/data.pkl', pickle.dumps(OrderedDict(x=print)))
    with pytest.raises(Exception, match='unsupported_tensor_payload'):
        preview_data_file(path)


def test_listing_marks_data_files_and_preview_stays_in_root(tmp_path):
    """目录列表把数据文件标成 data；预览路径不能越出授权根，也不能打开网格之外的格式。"""
    (tmp_path / 'a.csv').write_text('x\n1\n'); (tmp_path / 'b.vtk').write_text(''); (tmp_path / 'c.exe').write_text('')
    context = {'file_roots': {'r': {'name': 'r', 'path': str(tmp_path.resolve())}}}
    items = {item['name']: item for item in list_server_files(context, 'r')['items']}
    assert items['a.csv']['kind'] == 'data' and 'kind' not in items['b.vtk'] and 'c.exe' not in items
    assert server_path(context, 'r', 'a.csv', suffixes=DATA_SUFFIXES)[1].name == 'a.csv'
    with pytest.raises(ValueError):
        server_path(context, 'r', 'a.csv')
    with pytest.raises(ValueError):
        server_path(context, 'r', '../x.csv', suffixes=DATA_SUFFIXES)
