"""把无损可表达的监控曲线写成 Office 原生 XY 图，其他情况沿用冻结阅读器的图形。"""
import math
import re

from pptx.chart.data import XyChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import XL_CHART_TYPE, XL_LEGEND_POSITION, XL_TICK_LABEL_POSITION, XL_TICK_MARK
from pptx.oxml.xmlchemy import OxmlElement
from pptx.util import Pt


def editable(b):
    """不能用分类轴、线性轴或自动平滑代替科学含义，保留非正对数点的原始显示说明。"""
    if b.kind != 'metric-curve' or not b.series or len(b.series) > 6 or b.note:
        return False
    if b.settings.get('range') or b.settings.get('smooth'):
        return False
    log = b.settings.get('y') != 'linear'
    count = 0
    for line in b.series:
        key = str(line.get('key') or '')
        # XlsxWriter 默认把公式或 URL 写成活动内容，此类图例仅做静态保真。
        if not key or len(key) > 96 or re.match(r'(?i)^\s*(?:[=+@-]|\{=|[a-z]+:)', key):
            return False
        points = line.get('points') or []
        count += len(points)
        if len(points) < 2 or count > 32000:
            return False
        for point in points:
            x, y = point.get('step'), point.get('value')
            if not all(isinstance(v, (float, int)) and math.isfinite(v) and abs(v)<1e300 for v in (x, y)):
                return False
            if (log and y<=0) or abs(x)>2**53 or (y and abs(y)<1e-290):
                return False
    return True


def _axes(chart, x, y, log):
    """显式设置真正的对数刻度与横坐标域，不改写工作簿中的实测值。"""
    horizontal, vertical = chart.category_axis, chart.value_axis
    for axis in (horizontal, vertical):
        axis.tick_labels.font.size = Pt(10)
        axis.tick_labels.font.name = 'Arial'
        axis.tick_labels.font.color.rgb = RGBColor.from_string('455F72')
        axis.tick_label_position = XL_TICK_LABEL_POSITION.LOW
        axis.major_tick_mark = XL_TICK_MARK.NONE
        axis.minor_tick_mark = XL_TICK_MARK.NONE
        axis.format.line.color.rgb = RGBColor.from_string('BBCBD4')
        axis.format.line.width = Pt(.65)
        for crossing in axis._element.xpath('c:crosses'):
            crossing.set('val', 'min')
    if max(x)>min(x):
        horizontal.minimum_scale = min(x)
        horizontal.maximum_scale = max(x)
    horizontal.has_major_gridlines = False
    vertical.has_major_gridlines = True
    vertical.major_gridlines.format.line.color.rgb = RGBColor.from_string('DBE5EB')
    vertical.major_gridlines.format.line.width = Pt(.65)
    if log:
        scaling = vertical._element.xpath('c:scaling')[0]
        base = OxmlElement('c:logBase')
        base.set('val', '10')
        scaling.insert(0, base)
        low, high = math.floor(math.log10(min(y))), math.ceil(math.log10(max(y)))
        vertical.minimum_scale = 10.**low
        vertical.maximum_scale = 10.**max(low+1, high)
        vertical.tick_labels.number_format = '0.0E+00' if low < -4 or high > 5 else 'General'
    elif max(y) != min(y):
        pad = (max(y)-min(y))*.05
        vertical.minimum_scale, vertical.maximum_scale = min(y)-pad, max(y)+pad


def draw_chart(slide, block, x, y, w, h):
    """图内数据为每条曲线自己的 (step, value)，不等步长和重复步可在 Excel 中逐对编辑。"""
    data, xs, ys = XyChartData(), [], []
    for series in block.series:
        current = data.add_series(str(series['key']))
        for point in series['points']:
            current.add_data_point(point['step'], point['value'])
            xs.append(point['step'])
            ys.append(point['value'])
    obj = slide.shapes.add_chart(XL_CHART_TYPE.XY_SCATTER_LINES_NO_MARKERS, Pt(x), Pt(y), Pt(w), Pt(h), data)
    obj.name = 'report:' + block.id
    chart = obj.chart
    chart.has_title = False
    chart.has_legend = len(block.series)>1
    if chart.has_legend:
        chart.legend.position = XL_LEGEND_POSITION.BOTTOM
        chart.legend.include_in_layout = False
        chart.legend.font.size = Pt(10)
    palette = ['2A78D6', 'EB6834', '1BAF7A', '8A5CD6', 'C2850C', 'C9478F']
    for idx, series in enumerate(chart.series):
        code = str(block.series[idx].get('color') or '').lstrip('#')
        series.format.line.color.rgb = RGBColor.from_string(code if re.fullmatch('[0-9A-Fa-f]{6}', code) else palette[idx])
        series.format.line.width = Pt(1.8)
        for smoothing in series._element.xpath('c:smooth'):
            smoothing.set('val', '0')
    _axes(chart, xs, ys, block.settings.get('y') != 'linear')
