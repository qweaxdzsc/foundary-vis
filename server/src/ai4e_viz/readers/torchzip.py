"""不依赖 torch 读取 .pt/.pth 张量：只认张量重建和存储引用，拒绝其他任何对象。"""

import pickle
import zipfile
from collections import OrderedDict
from pathlib import Path

# 存储类型到 NumPy dtype 的对应；未列出的类型一律拒绝，不猜测字节含义。
_STORAGE_DTYPES = {
    'FloatStorage': '<f4', 'DoubleStorage': '<f8', 'HalfStorage': '<f2', 'BFloat16Storage': None,
    'LongStorage': '<i8', 'IntStorage': '<i4', 'ShortStorage': '<i2', 'CharStorage': 'i1',
    'ByteStorage': 'u1', 'BoolStorage': '?',
}


class _StorageType:
    """pickle 中的存储类占位，只记住类型名。"""

    def __init__(self, name):
        """记录存储类型名，用于决定 dtype。"""
        self.name = name


def _rebuild_tensor(storage, offset, size, stride, *_):
    """按存储、偏移、形状和步长切出数组视图，再复制成连续数组。"""
    import numpy as np

    if not size:
        return np.asarray(storage[offset]).copy()
    item = storage.itemsize
    return np.lib.stride_tricks.as_strided(storage[offset:], shape=tuple(size), strides=tuple(s * item for s in stride)).copy()


def _rebuild_parameter(data, *_):
    """nn.Parameter 只取其中的张量。"""
    return data


class _Unpickler(pickle.Unpickler):
    """白名单反序列化：只放行张量重建函数、存储类型和有序字典。"""

    def __init__(self, handle, archive, prefix):
        """保存归档句柄，持久化引用按需读取对应存储块。"""
        super().__init__(handle)
        self.archive, self.prefix, self.cache = archive, prefix, {}

    def find_class(self, module, name):
        """非白名单的全局对象直接拒绝，避免执行任意代码。"""
        if module == 'collections' and name == 'OrderedDict':
            return OrderedDict
        if module == 'torch._utils' and name == '_rebuild_tensor_v2':
            return _rebuild_tensor
        if module == 'torch._utils' and name == '_rebuild_parameter':
            return _rebuild_parameter
        if module == 'torch' and name in _STORAGE_DTYPES:
            return _StorageType(name)
        raise pickle.UnpicklingError(f'unsupported_tensor_payload: {module}.{name}')

    def persistent_load(self, pid):
        """('storage', 类型, 键, 设备, 元素数) 映射到归档里的 data/<键> 字节。"""
        import numpy as np

        _, kind, key, _location, _numel = pid
        dtype = _STORAGE_DTYPES.get(getattr(kind, 'name', ''))
        if dtype is None:
            raise pickle.UnpicklingError('unsupported_tensor_dtype')
        if key not in self.cache:
            self.cache[key] = np.frombuffer(self.archive.read(f'{self.prefix}data/{key}'), dtype=dtype)
        return self.cache[key]


def read_torch_zip(path: Path) -> dict:
    """读取新版 zip 格式的 .pt；只接受张量或张量字典，返回名称到 NumPy 数组。"""
    import numpy as np

    with zipfile.ZipFile(path) as archive:
        names = archive.namelist()
        pkl = next((n for n in names if n.endswith('data.pkl')), None)
        if pkl is None:
            raise ValueError('unsupported_tensor_payload')
        prefix = pkl[:-len('data.pkl')]
        with archive.open(pkl) as handle:
            value = _Unpickler(handle, archive, prefix).load()
    values = value if isinstance(value, dict) else {'array': value}
    if any(not isinstance(v, np.ndarray) for v in values.values()):
        raise ValueError('unsupported_tensor_payload')
    return {str(k): v for k, v in values.items()}
