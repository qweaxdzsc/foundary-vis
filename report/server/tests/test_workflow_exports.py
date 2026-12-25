"""工作流矢量导出的结构、定位和参数归属回归。"""
import copy
from types import SimpleNamespace

import pytest

from ai4e_report.infrastructure.errors import ReportError
from ai4e_report.modules.exports.content import Block, Table
from ai4e_report.modules.exports.workflow import bind_parameters, build_workflow
from ai4e_report.modules.exports.workflow_pdf import diagram, focus_links


def example():
    """名称含特殊字符，坐标含负数，实际显示顺序与节点定义顺序相反。"""
    graph = {'nodes': [{'id': 'a', 'kind': 'atom', 'name': 'A < B'},
                       {'id': 'b', 'kind': 'scientific', 'name': 'B'}], 'edges': [{'id': 'edge'}]}
    cards = [{'id': k, 'x': x, 'y': -10, 'width': 50, 'height': 70,
              'body': f'<g><text x="{x}">{k}</text></g>'} for k, x in [('b', 0), ('a', -90)]]
    data = {'width': 200, 'height': 100, 'left': -100, 'top': -20, 'lines': '<g/>', 'nodes': cards, 'count': 1}
    return graph, data


@pytest.mark.parametrize('error', ['empty', 'edges', 'identity', 'size', 'text', 'duplicate', 'bounds'])
def test_reject_incomplete_workflow(error):
    """连线缺失、重复节点、空白卡片或越界不能成为成功图片。"""
    graph, scene = example()
    card = scene['nodes'][0]
    if error == 'empty':
        scene = None
    elif error == 'edges':
        scene['count'] = 0
    elif error == 'identity':
        card['id'] = 'unknown'
    elif error == 'size':
        card['height'] = 0
    elif error == 'text':
        card['body'] = '<g/>'
    elif error == 'duplicate':
        scene['nodes'].append(card.copy())
    elif error == 'bounds':
        card['x'] = -1000
    with pytest.raises(ReportError) as exc:
        build_workflow(scene, graph, 'example')
    assert exc.value.code == 'workflow_render_incomplete'


@pytest.mark.parametrize('case', ['same', 'other_job', 'other_doc', 'duplicate_name', 'no_table'])
def test_bind_by_frozen_document(case):
    """只在完整上下文匹配时建立书签，避免同名节点串用参数。"""
    graph, scene = example()
    if case == 'duplicate_name':
        graph['nodes'][1]['name'] = 'A < B'
    flow = build_workflow(scene, graph, 'wf1234567890abcdef', details=True)
    assert len(flow.nodes) == 1 and flow.nodes[0].box == (.05, .1, .25, .7)
    assert 'translate(100 20)' in flow.view.svg and 'A &lt; B' in diagram(flow, '说明', False)
    assert '>a</text>' in flow.nodes[0].view.svg and '>b</text>' not in flow.nodes[0].view.svg
    other = copy.deepcopy(graph)
    if case == 'other_doc':
        other['nodes'][0]['parameters'] = {'epochs': 99}
    block = Block('wf', 'workflow-canvas', '工作流', workflow=flow)
    params = Block('t', 'parameters', '参数', table=Table(['节点', '参数', '值'], [['A < B', 'epochs', '8']]))
    package = {'document': {'elements': [{'id': 'wf', 'snapshots': {'job': 'a'}},
                                         {'id': 't', 'snapshots': {'other' if case=='other_job' else 'job': 'b'}}]},
               'snapshots': {k: {'data': {'compilation': {'document': g}}} for k, g in [('a', graph), ('b', other)]}}
    bind_parameters([block] if case == 'no_table' else [block, params], package)
    if case == 'same':
        assert flow.nodes[0].params == [['epochs', '8']]
        assert flow.nodes[0].bookmark == params.table.bookmarks[0]
    else:
        assert not flow.nodes[0].params and not params.table.bookmarks


def test_pdf_destinations_preserve_byte_offsets():
    """固定输入的定位使用打印后图框，普通附录链接和所有对象偏移不变。"""
    graph, scene = example()
    flow = build_workflow(scene, graph, 'wf1234567890abcdef')
    blocks = [SimpleNamespace(workflow=flow)]

    def annotation(number, target):
        """模拟 Chromium 的内部链接字典。"""
        return (f'{number} 0 obj\n<</Type /Annot\n/Subtype /Link\n/Rect [10 10 210 110]\n'
                f'/Dest /{target}\n/StructParent 1>>\nendobj\n')

    name = flow.key + '_focus_000_' + '0'*56
    link = name.replace('_000_', '_001_')
    other = annotation(7, 'appendix_1')
    raw = (annotation(5, name)+annotation(6, link)+other+f'<< /{name} [3 0 R /XYZ 10 110 0] >>').encode()
    result = focus_links(raw, blocks)
    assert len(result) == len(raw) and result.index(other.encode()) == raw.index(other.encode())
    assert b'/Dest [3 0 R /Fit]' in result and b'/FitR 17.000 27.000 73.000 103.000' in result
    assert focus_links(b'%PDF-unknown', blocks) == b'%PDF-unknown'
