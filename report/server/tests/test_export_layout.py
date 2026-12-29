"""报告导出回归。生成合成数据，只在内存中核对格式语义与可见内容。"""
import csv
from dataclasses import replace
import hashlib
import io
import json
from itertools import combinations
import zipfile

import pytest

from ai4e_report.infrastructure.errors import ReportError
from ai4e_report.modules.exports.archive import zip_package
from ai4e_report.modules.exports.capture import _expand_parameters
from ai4e_report.modules.exports.content import Block, Table, block_for, combine_missing, identities, ordered, yaml_text
from ai4e_report.modules.exports.document_layout import document_rows
from ai4e_report.modules.exports.office_layout import BODY_W, BODY_H, split_block, table_pages
from ai4e_report.modules.exports.print_pdf import markup
from ai4e_report.modules.exports.slide_plan import LEFT, TOP, plan


def test_order_and_visibility():
    """多作业以 jobs 声明顺序展开，标题隐藏、空值和正文换行不丢失。"""
    e = {'id': 'e', 'type': 'text', 'layout': {'y': 6, 'w': 12},
         'settings': {'title': '隐藏', 'showTitle': False, 'content': {'type': 'doc', 'content': [
             {'type': 'text', 'text': '前'}, {'type': 'hardBreak'}, {'type': 'text', 'text': '后'}]}}}
    earlier = {'id': 'h', 'type': 'heading', 'layout': {'y': 3}, 'settings': {'title': '章节'}}
    assert ordered({'document': {'elements': [e, earlier]}}) == [earlier, e]
    assert identities({'jobs': ['b', 'a'], 'snapshots': {'a': '2', 'b': '1', 'c': '2'}}) == ['1', '2', '2']
    block = block_for(e, {})
    assert block.text == '前\n后' and not block.title


def test_unavailable_and_verified_yaml():
    """未核验、错误和旧空值状态不作为独立 YAML 输出。"""
    raw = {'compilation': {'awf_yaml': 'name: sample\n', 'yaml_state': 'verified'}}
    assert yaml_text(raw) == 'name: sample\n'
    for state in ('invalid', 'unverified', 'mismatch', 'missing', None):
        assert not yaml_text({'compilation': {'awf_yaml': 'raw', 'yaml_state': state}})
    assert not yaml_text({'compilation': {'awf_yaml': 'null\n...', 'yaml_state': 'verified'}})
    rows = list(combine_missing([Block(str(i), 'missing', f'模块{i}', text='未记录') for i in range(3)]))
    assert len(rows) == 1 and all(f'模块{i}' in rows[0].text for i in range(3))


def test_parameter_display_abbreviation_never_guesses():
    """仅在冻结值与 Studio 前缀唯一一致时才补全。"""
    long_value = ['a' * 50, 'b']
    b = Block('a', 'parameters', '参数表', table=Table(['节点', '参数', '值'], [
        ['全局值', 'package', '["aaa…'], ['节点A', 'key', 'abc…'], ['节点A', 'cpu', 'global.cpus']]))
    _expand_parameters(b, {'authoring': {'globals': {'package': long_value}}, 'nodes': [
        {'name': '节点A', 'parameters': {'key': 'abc1'}}, {'name': '节点A', 'parameters': {'key': 'abc2'}}]})
    assert json.loads(b.table.rows[0][2]) == long_value
    assert b.table.rows[1][-1] == 'abc…' and b.note
    assert b.table.rows[2][-1] == 'global.cpus'


def test_archive_index_preserves_raw_values_and_manifest():
    """原始数据保留潜在公式字面量，表格软件不能把它当活动公式，目录不执行标题。"""
    package = {'name': '<script>fail()</script>', 'revision': 11, 'studioPage': 'only-in-html',
               'document': {'elements': [
                   {'id': 'a', 'type': 'table', 'snapshots': {'run': 's'}, 'settings': {'title': '<img src=x>'}},
                   {'id': 'b', 'type': 'scene3d', 'snapshots': {'run': 't'}, 'settings': {'field': 'points:p'}}]},
               'snapshots': {'s': {'data': {'kind': 'table', 'columns': ['id', 'n'], 'rows': [
                   ['=1+1', -2.5], ['   +cmd', 0], ['@text', None], [' normal', 1.2e-19]]}},
                   't': {'data': {'kind': 'scene3d', 'scene': {'schema': 1}}}}}
    body = zip_package(package, b'fixed', {'t/a.vtp': b'geometry'})
    with zipfile.ZipFile(io.BytesIO(body)) as archive:
        manifest = json.loads(archive.read('manifest.json'))
        assert len(manifest)+1 == len(archive.namelist())
        for path, item in manifest.items():
            content = archive.read(path)
            assert item == {'size': len(content), 'sha256': hashlib.sha256(content).hexdigest()}
        assert archive.read('report.html') == b'fixed'
        assert b'<img src=x>' not in archive.read('index.html') and b'<script>' not in archive.read('index.html')
        assert json.loads(archive.read('report.json'))['snapshots'] == package['snapshots']
        assert json.loads(archive.read('views/b.json'))['settings']['field'] == 'points:p'
        assert json.loads(archive.read('report.json'))['media_paths']['t/a.vtp'] == 'media/t/a.vtp'
        rows = list(csv.reader(io.StringIO(archive.read('data/s.csv').decode('utf-8-sig'))))
        assert rows[1] == ["'=1+1", '-2.5'] and rows[2] == ["'   +cmd", '0']
        assert rows[3] == ["'@text", ''] and rows[4][0] == ' normal'


@pytest.mark.parametrize('path', ['s/../../private', 's/..\\file', '/tmp', 's/C:bad', 's/\x00bad'])
def test_archive_rejects_dangerous_paths(path):
    """不能将本地路径、控制字符或穿越路径带入解压目录。"""
    with pytest.raises(ReportError):
        zip_package({'snapshots': {}}, b'fixed', {path: b''})


def test_layout_preserves_order_and_keeps_side_by_side():
    """对照图、结论、截断页与新章节都遵守边界。"""
    def picture(key, x, y):
        """虚拟图仅测试布局，像素由端到端脚本验证。"""
        return Block(key, 'scene3d', key, x, y, 6, image=b'photo', ratio=1.5)

    blocks = [Block('h', 'heading', '实验'), picture('a', 0, 1), picture('b', 6, 1),
              Block('p', 'page-break', ''), picture('c', 0, 2),
              Block('d', 'conclusion', '结论', y=3, text='这是一段简短的说明。')]
    pages = plan(blocks)
    assert len(pages) == 2 and all(page.chapter == '实验' for page in pages)
    assert [[s.part.block.id for s in p.slots] for p in pages] == [['a', 'b'], ['c', 'd']]
    assert pages[0].slots[0].y == pages[0].slots[1].y
    for page in pages:
        for a, b in combinations(page.slots, 2):
            assert a.x+a.w <= b.x or a.y+a.h <= b.y or b.y+b.h <= a.y or b.x+b.w <= a.x


def test_planner_balances_table_and_never_drops_integer_steps():
    """普通长表在幻灯片上全量可见，末页与前一页均衡分担。"""
    table = Table(['编号', '数值'], [[f'row-{r}', r/10] for r in range(27)])
    pages = plan([Block('a', 'table', '数据', table=table)])
    assert len(pages)==2
    grids = [p.slots[0].part.grid for p in pages]
    assert abs(len(grids[0].rows)-len(grids[1].rows)) <= 1
    assert [row[0] for g in grids for row in g.rows[1:]] == [f'row-{r}' for r in range(27)]
    wide = Table([f'第{j}列' for j in range(10)], [[f'行{r}列{c}'+('测'*40) for c in range(10)] for r in range(6)])
    groups = list(table_pages(wide, 340))
    text = ''.join(v.replace('\n', '') for g in groups for row in g.rows for v in row)
    assert all(g.height <= 340 and g.rows[0][0] == '第0列' for g in groups)
    assert all(f'行{i}列{j}' in text for i in range(6) for j in range(10))


def test_paper_references_and_long_notes_are_lossless():
    """附录可定位，超长代码在演讲者备注中可按顺序拼回。"""
    chart = Block('figure', 'image', '图片', image=b'image')
    code = Block('yaml', 'yaml', '配置', y=6, text='key: 系列\n'*7500)
    rows = list(document_rows([chart, code]))
    assert rows[1][0].kind == 'reference' and rows[-1][0].id == rows[1][0].details
    assert rows[-1][0].text == code.text
    pieces = list(split_block(code))
    assert len(pieces)>1 and ''.join(p.notes for p in pieces)==code.text
    assert all(len(p.notes)<=23000 for p in pieces)
    html = markup({'name': '示例 <script>'}, [chart, replace(code, text=code.text+'<script>x</script>')])
    assert 'href="#appendix_1"' in html and 'id="appendix_1"' in html and '<script>' not in html


def test_long_paragraph_keeps_characters_inside_canvas():
    """中英混排、手工换行和超长正文不超出任一幻灯片。"""
    text = '\n'.join(('段落 ' + str(i) + ' ' + '数据 Test / 0123456789 ' * 20) for i in range(42))
    pages = plan([Block('text', 'text', '说明', text=text)])
    result = ''.join(slot.part.block.text for p in pages for slot in p.slots)
    assert result.replace('\n', '') == text.replace('\n', '')
    for page in pages:
        for slot in page.slots:
            assert LEFT <= slot.x and slot.x+slot.w <= LEFT+BODY_W+.1
            assert TOP <= slot.y and slot.y+slot.h <= TOP+BODY_H+.1


def test_native_chart_rejects_changed_semantics():
    """区间、平滑、非法对数点、非数和活动工作簿内容一律不做有损转换。"""
    pytest.importorskip('pptx')
    from ai4e_report.modules.exports.slide_chart import editable

    def sample(value=1, label='loss'):
        """构建含重复步号的曲线，保留所有采样。"""
        return Block('plot', 'metric-curve', '图', series=[{'key': label, 'points': [
            {'step': 1, 'value': 2}, {'step': 1, 'value': value}]}])

    assert editable(sample()) and editable(replace(sample(0), settings={'y': 'linear'}))
    for b in [sample(None), sample(0), sample(-1), sample(float('inf')), sample(label='=1+1'),
              replace(sample(), settings={'smooth': .4}), replace(sample(), settings={'range': {'x': [2, 3]}})]:
        assert not editable(b)


def test_three_panel_comparison_and_text_remain_together():
    """同排三幅场景与一行短评使用一个比较页，不能拆成两张演示。"""
    panels = [Block(str(i), 'scene3d', '视角', x=i*4, w=4, image=b'image', ratio=1.03) for i in range(3)]
    pages = plan([*panels, Block('s', 'conclusion', '', y=12, text='比较时请核对色标范围。')])
    assert len(pages)==1 and pages[0].template == '3+1'
    assert len({s.y for s in pages[0].slots[:3]}) == 1


def test_presentation_intro_and_table_reserve_identical_title_space():
    """图文规划器和表格分页器共用标题高度，长说明不会挤掉最后一行。"""
    table = Table(['名称', '状态', '区间', '用时'], [[str(i), '成功', 'T' * 32, '1 秒'] for i in range(38)])
    block = Block('timing', 'steps', '运行记录', text='开始时间\n结束时间\n监控区间\n来源', table=table, note='含并行记录')
    pages = plan([block])
    assert sum(len(s.part.grid.rows)-1 for p in pages for s in p.slots) == 38
    assert all(s.h <= BODY_H for p in pages for s in p.slots)


def test_code_column_selection_is_content_dependent():
    """短行代码使用双栏，过长行保留通栏，避免科学表达式被切碎。"""
    from ai4e_report.modules.exports.document_layout import two_column_code
    config = Block('yaml', 'yaml', '编译配置', text='field: pressure\n'*150)
    assert two_column_code(config)
    assert not two_column_code(replace(config, text=('variable: '+ '长名称'*12 + '\n')*150))
    assert not two_column_code(replace(config, text='field: pressure\n'*5))


def test_chart_from_table_is_exported_as_graphic():
    """同一份表格快照在原表和派生图表中保留各自的展示形式。"""
    package = {'snapshots': {'s': {'data': {'kind': 'table', 'columns': ['case', 'loss'],
                                               'rows': [['A', 0.1], ['B', 0.2]]}}}}
    element = {'id': 'e', 'type': 'table', 'snapshots': {'job': 's'}}
    assert block_for(element, package).table.rows == [['A', 0.1], ['B', 0.2]]
    chart = block_for({**element, 'type': 'echarts', 'settings': {'preset': 'bar'}}, package)
    assert chart.kind == 'echarts' and chart.table is None
    assert chart.settings['preset'] == 'bar'
