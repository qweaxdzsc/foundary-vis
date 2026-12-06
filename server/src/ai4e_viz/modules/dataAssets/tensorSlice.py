"""多维张量切片：按「维度映射」取二维/一维切片、小多图与统计，供张量视图使用。

设计参照 H5Web 的维度映射与 napari 的维度滑块：任意维数组由调用方指定哪一维作横轴 X、
哪一维作纵轴 Y，其余维各固定一个下标；可再指定一维展开成小多图（共享色标）。
只把当前切片按步长降采样后传给浏览器，悬停读数取降采样后格点对应的原始元素，不插值。
"""

import math

MAX_CELLS = 512          # 单个切片每边最多传多少格
MAX_LINE = 8192          # 一维曲线最多传多少点
MAX_FACETS = 16          # 小多图最多几幅
FACET_CELLS = 128        # 小多图每幅每边最多几格
HIST_BINS = 48
STAT_SAMPLE = 2_000_000  # 全局统计超过此元素数时等距抽样


def _numeric(array):
    """复数取模、布尔转 0/1，其余转 float64；返回 (数组, 说明)。"""
    import numpy as np

    array = np.asarray(array)
    if np.iscomplexobj(array):
        return np.abs(array).astype('float64'), '复数按模长显示'
    if array.dtype == bool:
        return array.astype('float64'), ''
    if not np.issubdtype(array.dtype, np.number):
        raise ValueError('该数组不是数值类型，无法按张量显示')
    return array.astype('float64', copy=False), ''


def _cells(values):
    """二维 float 数组转 JSON：NaN/Inf 变 null，由前端显示为缺测。"""
    import numpy as np

    out = np.where(np.isfinite(values), values, np.nan).tolist()
    return [[None if (v != v) else v for v in row] for row in out]


def _stride(length, limit):
    """每边超过上限时按整数步长等距取格，返回步长。"""
    return max(1, math.ceil(length / limit))


def _stats(values):
    """有限值的最小、最大、均值、标准差与缺测数；全为缺测时数值为 None。"""
    import numpy as np

    finite = values[np.isfinite(values)]
    missing = int(values.size - finite.size)
    if not finite.size:
        return {'min': None, 'max': None, 'mean': None, 'std': None, 'missing': missing, 'count': 0}
    return {'min': float(finite.min()), 'max': float(finite.max()), 'mean': float(finite.mean()),
            'std': float(finite.std()), 'missing': missing, 'count': int(finite.size)}


def _histogram(values):
    """有限值直方图，边界与计数一起返回。"""
    import numpy as np

    finite = values[np.isfinite(values)]
    if not finite.size:
        return {'edges': [], 'counts': []}
    low, high = float(finite.min()), float(finite.max())
    if low == high:
        low, high = low - 0.5, high + 0.5
    counts, edges = np.histogram(finite, bins=HIST_BINS, range=(low, high))
    return {'edges': edges.tolist(), 'counts': counts.tolist()}


def _global(array):
    """整个数组的统计与直方图；超大数组等距抽样并注明。"""
    import numpy as np

    flat = np.asarray(array).reshape(-1)
    sampled = flat.size > STAT_SAMPLE
    if sampled:
        flat = flat[::math.ceil(flat.size / STAT_SAMPLE)]
    values, _ = _numeric(flat)
    return {**_stats(values), 'histogram': _histogram(values), 'sampled': bool(sampled)}


def _plane(array, x, y, index, limit):
    """按维度映射取出切片：返回 (二维值[行=Y, 列=X], X 步长, Y 步长)；无 Y 时为一行。"""
    import numpy as np

    ndim = array.ndim
    slicer = []
    for dim in range(ndim):
        if dim == x:
            slicer.append(slice(None, None, _stride(array.shape[dim], limit)))
        elif dim == y:
            slicer.append(slice(None, None, _stride(array.shape[dim], limit)))
        else:
            slicer.append(index[dim])
    part = np.asarray(array[tuple(slicer)])
    # 保留下来的轴按原维度顺序排列；需要时转成 [Y, X]。
    kept = [d for d in range(ndim) if d in (x, y)]
    if y is None:
        part = part.reshape(1, -1)
    elif kept != [y, x]:
        part = part.T
    sx = _stride(array.shape[x], limit)
    sy = _stride(array.shape[y], limit) if y is not None else 1
    return part, sx, sy


def tensor_slice(arrays, member='', x=None, y=None, index=None, facet=None):
    """按维度映射切片一个数组成员。

    arrays: 成员名到数组的映射；x/y: 横纵轴维度（y 为 None 表示一维曲线）；
    index: 每一维的固定下标（X/Y/小多图维忽略）；facet: 展开成小多图的维度。
    """
    import numpy as np

    if not arrays:
        raise ValueError('文件里没有数组')
    key = member or next(iter(arrays))
    if key not in arrays:
        raise ValueError('数组成员不存在')
    array = arrays[key]
    shape = [int(n) for n in array.shape]
    ndim = len(shape)
    members = [{'name': k, 'shape': list(v.shape), 'dtype': str(v.dtype)} for k, v in arrays.items()]
    base = {'member': key, 'members': members, 'shape': shape, 'dtype': str(array.dtype)}
    if ndim == 0:
        values, note = _numeric(np.asarray(array).reshape(1, 1))
        return {**base, 'x': None, 'y': None, 'facet': None, 'index': [], 'values': _cells(values),
                'stride': [1, 1], 'slice_stats': _stats(values), 'global': _global(array), 'facets': [], 'note': note}

    # 默认映射：最后一维作 X，倒数第二维作 Y；一维数组只有 X。
    if x is None:
        x = ndim - 1
    if y is None and ndim >= 2 and y != -1:
        y = ndim - 2 if x != ndim - 2 else ndim - 1
    if y == -1:
        y = None
    dims = [d for d in (x, y, facet) if d is not None]
    if any(not 0 <= d < ndim for d in dims) or len(set(dims)) != len(dims):
        raise ValueError('维度映射无效：X、Y、小多图必须是不同的维度')
    index = list(index or [])
    index = [int(index[d]) if d < len(index) else 0 for d in range(ndim)]
    for d in range(ndim):
        if d in (x, y):
            index[d] = 0
        elif not 0 <= index[d] < shape[d]:
            raise ValueError(f'第 {d} 维下标越界：{index[d]} 不在 0–{shape[d] - 1}')

    raw, sx, sy = _plane(array, x, y, index, MAX_CELLS if y is not None else MAX_LINE)
    values, note = _numeric(raw)
    result = {**base, 'x': x, 'y': y, 'facet': facet, 'index': index, 'values': _cells(values),
              'stride': [sx, sy], 'slice_stats': _stats(values), 'global': _global(array), 'note': note, 'facets': []}

    # 小多图：沿 facet 维等距取至多 16 个下标，每幅单独降采样，色标由前端按所有幅共享。
    if facet is not None:
        count = shape[facet]
        picks = sorted({round(i * (count - 1) / (MAX_FACETS - 1)) for i in range(MAX_FACETS)}) if count > MAX_FACETS else list(range(count))
        panels = []
        for pick in picks:
            sub = list(index)
            sub[facet] = pick
            part, fx, fy = _plane(array, x, y, sub, FACET_CELLS)
            part, _ = _numeric(part)
            panels.append({'index': pick, 'values': _cells(part), 'stride': [fx, fy], 'stats': _stats(part)})
        result['facets'] = panels
    return result
