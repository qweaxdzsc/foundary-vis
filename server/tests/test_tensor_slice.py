"""张量切片：维度映射、降采样读数、缺测、小多图与授权根内的 HTTP 读取。"""
import numpy as np
import pytest
from fastapi.testclient import TestClient

from ai4e_viz.modules.dataAssets.tensorSlice import MAX_CELLS, MAX_FACETS, tensor_slice
from ai4e_viz.service.api import app
from ai4e_viz.service.runtime import Runtime


def _field():
    """形状 [时间 4, 通道 3, Y 6, X 5]，元素值编码自身下标，便于核对切片取对了位置。"""
    t, c, y, x = np.meshgrid(range(4), range(3), range(6), range(5), indexing='ij')
    return (t * 1000 + c * 100 + y * 10 + x).astype('float32')


def test_default_mapping_takes_last_two_dims_as_x_and_y():
    """默认最后一维作 X、倒数第二维作 Y，其余下标为 0，值按 [Y][X] 排列。"""
    result = tensor_slice({'u': _field()})
    assert (result['x'], result['y'], result['index']) == (3, 2, [0, 0, 0, 0])
    assert result['values'][2][4] == 24 and len(result['values']) == 6 and len(result['values'][0]) == 5
    assert result['slice_stats']['min'] == 0 and result['slice_stats']['max'] == 54
    assert result['global']['max'] == 3254 and result['global']['histogram']['counts']


def test_any_dims_can_be_mapped_and_others_fixed():
    """X/Y 可指定任意维（包括倒序），其余维取给定下标。"""
    result = tensor_slice({'u': _field()}, x=0, y=3, index=[0, 2, 5, 0])
    # 行 = X 维 d3 的下标，列 = 时间 d0 的下标；固定 c=2、y=5。
    assert result['values'][1][3] == 3 * 1000 + 2 * 100 + 5 * 10 + 1
    line = tensor_slice({'u': _field()}, x=1, y=-1, index=[2, 0, 4, 3])
    assert line['y'] is None and line['values'] == [[2043.0, 2143.0, 2243.0]]


def test_large_slice_is_strided_and_missing_values_become_null():
    """超过上限按整数步长取格，读数是原始元素；NaN/Inf 以 null 返回并计入缺测。"""
    array = np.arange(1200 * 3, dtype='float64').reshape(1200, 3)
    array[0, 0] = np.nan
    array[2, 1] = np.inf
    result = tensor_slice({'a': array}, x=0, y=1)
    step = result['stride'][0]
    assert step == 3 and len(result['values'][0]) <= MAX_CELLS
    assert result['values'][0][0] is None and result['values'][1][1] == array[3, 1]
    assert result['global']['missing'] == 2
    # 一维曲线上限更高：1200 点不降采样。
    line = tensor_slice({'a': array}, x=0, y=-1, index=[0, 1])
    assert line['stride'][0] == 1 and len(line['values'][0]) == 1200


def test_facets_share_the_other_indices_and_are_capped():
    """小多图沿指定维展开，各幅保留其他维下标；超过上限时等距抽取并包含首尾。"""
    result = tensor_slice({'u': _field()}, x=3, y=2, index=[0, 1, 0, 0], facet=0)
    assert [p['index'] for p in result['facets']] == [0, 1, 2, 3]
    assert result['facets'][2]['values'][0][0] == 2100
    many = tensor_slice({'m': np.zeros((40, 2, 2))}, x=2, y=1, facet=0)
    picks = [p['index'] for p in many['facets']]
    assert len(picks) == MAX_FACETS and picks[0] == 0 and picks[-1] == 39


@pytest.mark.parametrize('kwargs,message', [
    ({'x': 1, 'y': 1}, '维度映射无效'),
    ({'x': 3, 'y': 2, 'facet': 3}, '维度映射无效'),
    ({'x': 3, 'y': 2, 'index': [9, 0, 0, 0]}, '下标越界'),
    ({'member': 'missing'}, '数组成员不存在'),
])
def test_invalid_mapping_is_rejected(kwargs, message):
    """重复维、越界下标与不存在的成员明确报错。"""
    with pytest.raises(ValueError, match=message):
        tensor_slice({'u': _field()}, **kwargs)


def test_scalar_complex_and_non_numeric():
    """标量给一格；复数按模长并说明；非数值数组拒绝。"""
    assert tensor_slice({'s': np.array(3.5)})['values'] == [[3.5]]
    result = tensor_slice({'z': np.array([[3 + 4j, 0]])}, x=1, y=0)
    assert result['values'][0][0] == 5 and '模长' in result['note']
    with pytest.raises(ValueError, match='不是数值'):
        tensor_slice({'t': np.array([['a', 'b']])})


def test_http_tensor_reads_npz_member_inside_authorized_root(tmp_path):
    """HTTP 接口按根身份读取 NPZ 指定成员；根外路径与非数组后缀被拒绝。"""
    np.savez(tmp_path / 'fields.npz', u=_field(), p=np.ones((2, 2)))
    (tmp_path / 'notes.csv').write_text('a\n1\n')
    app.state.runtime = Runtime()
    context = app.state.runtime.register({'username': 'zhangsan', 'scope': {'scope_id': 'p:t', 'project_id': 'p', 'task_id': 't', 'root': str(tmp_path / 'vis'), 'writable': True},
                                          'sources': [], 'bindings': [], 'file_roots': {'jobs': {'name': '作业结果', 'path': str(tmp_path)}}})['context_id']
    with TestClient(app) as client:
        base = {'context_id': context, 'root_id': 'jobs'}
        ok = client.get('/api/server-files/tensor', params={**base, 'path': 'fields.npz', 'member': 'u', 'x': 2, 'y': 3, 'index': '3,1,0,0', 'facet': 0})
        assert ok.status_code == 200, ok.text
        body = ok.json()
        assert body['member'] == 'u' and {m['name'] for m in body['members']} == {'u', 'p'}
        assert body['values'][4][5] == 3000 + 100 + 50 + 4 and len(body['facets']) == 4
        for path in ('../fields.npz', 'notes.csv'):
            assert client.get('/api/server-files/tensor', params={**base, 'path': path}).status_code in (404, 422)
