"""在 OOXML 图片上添加可缩放的 SVG 表示，普通 blip 仍指向完整 PNG。"""

_DRAW = '{http://schemas.openxmlformats.org/drawingml/2006/main}'
_REL = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'
_SVG = 'http://schemas.microsoft.com/office/drawing/2016/SVG/main'


def attach_svg(owner, picture, svg, *, word, vector=None, chart=False):
    """走所在文档或幻灯片的 OPC 关系，不把内部文件路径或脚本写入图片。"""
    if vector is None:
        package = owner.package
        name = 'chart' if chart else 'workflow'
        if word:
            from docx.opc.part import Part
            path = package.next_partname(f'/word/media/{name}%d.svg')
        else:
            from pptx.opc.package import Part
            path = package.next_partname(f'/ppt/media/{name}%d.svg')
        vector = Part(partname=path, content_type='image/svg+xml', blob=svg.encode(), package=package)
    rid = owner.relate_to(vector, _REL + '/image')
    blip = picture.find('.//' + _DRAW + 'blip')
    extensions = blip.find(_DRAW + 'extLst')
    if extensions is None:
        extensions = blip.makeelement(_DRAW + 'extLst')
        blip.append(extensions)
    ext = extensions.makeelement(_DRAW + 'ext', {'uri': '{96DAC541-7B7A-43D3-8B79-37D633B846F1}'})
    ext.append(ext.makeelement('{' + _SVG + '}svgBlip', {'{' + _REL + '}embed': rid}, nsmap={'asvg': _SVG}))
    extensions.append(ext)
    return vector
