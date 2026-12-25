"""演示模式下从总览定位节点，隐藏详情页不占用顺序播放的正文页。"""
import io

from pptx.oxml.xmlchemy import OxmlElement
from pptx.util import Pt

from .office_layout import length, short
from .office_svg import attach_svg
from .slide_shapes import INK, SOFT, TEAL, text


def _hotspot(slide, picture, node, target, name):
    """同一张节点矢量图精确叠在原卡片上，供放映点击及 Morph 对象匹配。"""
    x, y, w, h = node.box
    region = slide.shapes.add_picture(io.BytesIO(node.view.png), int(picture.left+x*picture.width),
                                      int(picture.top+y*picture.height), max(1, int(w*picture.width)),
                                      max(1, int(h*picture.height)))
    region.name = name
    vector = attach_svg(slide.part, region._element, node.view.svg, word=False)
    region.click_action.target_slide = target
    return vector


def _transition(slide):
    """支持 p159 的 PowerPoint 按同名对象平滑放大，其他阅读器使用标准缩放或直接跳转。"""
    mc = 'http://schemas.openxmlformats.org/markup-compatibility/2006'
    morph = 'http://schemas.microsoft.com/office/powerpoint/2015/09/main'
    root = slide._element
    choices = root.makeelement('{'+mc+'}AlternateContent', nsmap={'mc': mc, 'p159': morph})
    for mode in ('Choice', 'Fallback'):
        item = choices.makeelement('{'+mc+'}'+mode)
        transition = OxmlElement('p:transition')
        transition.set('advClick', '0')
        if mode == 'Choice':
            item.set('Requires', 'p159')
            effect = transition.makeelement('{'+morph+'}morph', {'option': 'byObject'})
        else:
            effect = OxmlElement('p:zoom')
            effect.set('dir', 'in')
        transition.append(effect)
        item.append(transition)
        choices.append(item)
    root.insert_element_before(choices, 'p:timing', 'p:extLst')


def _parameters(slide, rows):
    """预览已导入的参数，长值与剩余行保留在本页备注中。"""
    text(slide, 'parameter-heading', f'节点参数　{len(rows)} 项', 354, 89, 554, 26, 16, TEAL, True)
    keys = min(346, max(192, max(length(str(k)) for k, _ in rows[:12])*13+12))
    values = 552-keys
    for i, (key, value) in enumerate(rows[:12]):
        y = 125 + 28*i
        text(slide, 'parameter-name', short(str(key), keys-2, 13), 354, y, keys, 23, 13, SOFT)
        text(slide, 'parameter-value', short(str(value), values-4, 13), 374+keys, y, values, 23, 13, INK, True)
    text(slide, 'parameter-note', '完整参数见本页备注', 354, 468, 554, 18, 11, SOFT)


def add_details(deck, overview, block, labels):
    """按实际图片矩形定位；标题、缩放图和返回按钮都指向本报告内的页面。"""
    picture = next(s for s in overview.shapes if s.name == 'report:' + block.id)
    for index, node in enumerate(block.workflow.nodes[:10]):
        view = node.view
        if not view:
            continue
        detail = deck.slides.add_slide(deck.slide_layouts[6])
        detail._element.set('show', '0')
        _transition(detail)
        name = f'!!{block.workflow.key}_{index}'
        vector = _hotspot(overview, picture, node, detail, name)
        for label in labels.get(index, []):
            label.click_action.target_slide = detail
        text(detail, 'header', 'FOUNDRY     /     ' + short(block.title or '工作流画布', 630, 11),
             34, 18, 732, 20, 11, TEAL, True)
        back = text(detail, 'return', '返回工作流总览', 762, 15, 164, 27, 14, TEAL, True, right=True)
        back.click_action.target_slide = overview
        text(detail, 'title', short(node.name, 890, 24), 34, 42, 892, 37, 24, INK, True)
        area = 294 if node.params else 892
        scale = min(area/view.width, 398/view.height)
        w, h = view.width*scale, view.height*scale
        image = detail.shapes.add_picture(io.BytesIO(view.png), Pt(34+(area-w)/2), Pt(89+(398-h)/2),
                                          Pt(w), Pt(h))
        image.name = name
        attach_svg(detail.part, image._element, view.svg, word=False, vector=vector)
        image.click_action.target_slide = overview
        if node.params:
            _parameters(detail, node.params)
        text(detail, 'sources', short(block.source, 878, 10), 34, 505, 892, 20, 10, SOFT)
        detail.notes_slide.notes_text_frame.text = '\n'.join(
            [node.name, block.source, *(f'{key}    {value}' for key, value in node.params)])
