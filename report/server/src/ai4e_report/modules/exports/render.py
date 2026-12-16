"""使用同一离线阅读器生成PDF与Office图像，原生文字和表格保留可编辑性。"""
import asyncio
import base64
import io
import os

from ...infrastructure.errors import ReportError
from .office_layout import slide_area, text_pages, table_pages, wrapped_lines


def text_nodes(node):
    """只提取富文本声明的文字，不执行HTML和任意富文本属性。"""
    if not isinstance(node, dict):
        return ''
    text = node.get('text', '') if node.get('type') == 'text' else ''
    children = ''.join(text_nodes(child) for child in node.get('content', []) if isinstance(child, dict))
    return text + children + ('\n' if node.get('type') in {'paragraph', 'heading', 'listItem', 'blockquote', 'codeBlock'} else '')


def native_table(element, package):
    """可编辑数值表使用冻结数据，不从渲染后的字符串反推数字。"""
    identities = list(element.get('snapshots', {}).values())
    if len(identities) != 1:
        return None
    data = package['snapshots'][identities[0]]['data']
    if data.get('kind') == 'table':
        return data.get('columns', []), data.get('rows', [])
    if data.get('kind') == 'key-metrics':
        return ['指标', '数值', '单位', '来源步骤'], [[row.get('key'), row.get('value'), row.get('unit'), row.get('call_path')] for row in data.get('metrics', [])]
    return None


def native_text(element, package):
    """正文与声明原生文字导出的扩展保留可编辑内容，未知显示不推断为文字。"""
    return element['type'] in {'heading', 'text', 'cover', 'conclusion', 'page-break', 'toc'} or package.get('element_types', {}).get(element['type'], {}).get('exportKind') == 'text'


async def render(format, package, markup):
    """Chromium只打开本地冻结HTML，拦截所有网络请求。"""
    try:
        from playwright.async_api import async_playwright
    except ImportError as error:
        raise ReportError('export_renderer_missing', '当前实例未安装报告导出运行依赖', 503) from error
    async with async_playwright() as playwright:
        options = {'headless': True, 'args': ['--disable-dev-shm-usage']}
        if os.getenv('REPORT_CHROMIUM_EXECUTABLE'):
            options['executable_path'] = os.environ['REPORT_CHROMIUM_EXECUTABLE']
        try:
            browser = await playwright.chromium.launch(**options)
        except Exception as error:
            raise ReportError('chromium_unavailable', '报告导出Chromium不可用，请检查报告容器', 503) from error
        try:
            context = await browser.new_context(viewport={'width': 1200, 'height': 900}, offline=True)
            await context.route('**/*', lambda route: route.abort())
            page = await context.new_page()
            await page.set_content(markup.decode(), wait_until='load')
            # 快照已取回时 React 可能还在显示 Suspense 占位。逐个核对固定文档中的元素，
            # 避免文字或已挂载的其他场景提前满足总数，尤其不能对空场景列表判定成功。
            expected = [element['id'] for element in package['document']['elements'] if element.get('snapshots')]
            await page.wait_for_function("""ids => document.querySelector('.report-offline') &&
                ids.every(id => document.getElementById(id)?.querySelector('[data-snapshot-ready=true]'))""",
                arg=expected, timeout=60000)
            scenes = [element['id'] for element in package['document']['elements']
                      if element['type'] == 'scene3d' or any(package['snapshots'][sid]['data']['kind'] == 'scene3d'
                          for sid in element.get('snapshots', {}).values())]
            if scenes:
                await page.wait_for_function("""ids => ids.every(id =>
                    document.getElementById(id)?.querySelector('.report-scene[data-scene-ready=true] canvas'))""",
                    arg=scenes, timeout=60000)
            # Chromium会延迟屏幕外iframe的动画帧；逐个滚入视口，等待真实viewer回执后再打印。
            for frame in await page.locator('iframe').all():
                await frame.scroll_into_view_if_needed(timeout=60000)
                await page.wait_for_function("frame => frame.dataset.rendered === 'true'", arg=await frame.element_handle(), timeout=60000)
            await page.wait_for_function("() => [...document.images].every(image => image.complete && image.naturalWidth > 0) && [...document.querySelectorAll('iframe')].every(frame => frame.dataset.rendered === 'true') && [...document.querySelectorAll('.report-scene')].every(scene => scene.dataset.sceneReady === 'true')", timeout=60000)
            await page.evaluate('document.fonts.ready')
            # 打印媒体切换会重建WebGL画布；先从实际可见GPU输出固定图片，科学内容仍来自同一冻结场景。
            for scene in await page.locator('.report-scene').all():
                await scene.scroll_into_view_if_needed(timeout=60000)
                picture = await scene.locator('.report-scene-viewport').screenshot(type='png', timeout=60000)
                await scene.evaluate("(scene, url) => { const image = document.createElement('img'); image.className = 'report-scene-print-image'; image.src = url; scene.append(image) }", 'data:image/png;base64,' + base64.b64encode(picture).decode())
            await page.add_style_tag(content='.report-scene-print-image{display:none}@media print{.report-scene-viewport,.report-scene>.ant-space{display:none!important}.report-scene-print-image{display:block;width:100%;max-height:180mm;object-fit:contain}}')
            await page.wait_for_function("() => [...document.querySelectorAll('.report-scene-print-image')].every(image => image.complete && image.naturalWidth > 0)")
            await page.emulate_media(media='print')
            if format == 'pdf':
                return await page.pdf(format='A4', print_background=True, prefer_css_page_size=True)
            # Office原生保留标题与来源；图像只捕获同一reader的科学内容，避免重复标题。
            await page.add_style_tag(content='.report-source { display:none !important }')
            images = {}
            for element in ordered(package):
                if not native_text(element, package) and not native_table(element, package):
                    target = page.locator('[id="' + element['id'] + '"] .report-element-content')
                    await target.scroll_into_view_if_needed(timeout=60000)
                    # rendered只证明内容曾完成；滚动后的iframe合成层必须实际重绘，避免Office捕获白图。
                    for iframe in await target.locator('iframe').element_handles():
                        viewer = await iframe.content_frame()
                        if viewer is None:
                            raise ReportError('export_render_failed', '展示窗口已离开，未生成缺内容的文件', 422)
                        await asyncio.wait_for(viewer.evaluate('() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)))'), timeout=60)
                    images[element['id']] = await target.screenshot(type='png', timeout=60000)
            return await asyncio.to_thread(office, format, package, images)
        except ReportError:
            raise
        except Exception as error:
            raise ReportError('export_render_failed', '冻结报告未完成可见渲染，未生成缺内容的文件', 422) from error
        finally:
            await browser.close()


def ordered(package):
    """线性Office输出遵循画布的行、列顺序。"""
    return sorted(package['document'].get('elements', []), key=lambda element: (element.get('layout', {}).get('y', 0), element.get('layout', {}).get('x', 0)))


def office(format, package, images):
    """延迟加载Office依赖，VIS进程不需要这些包。"""
    output = io.BytesIO()
    if format == 'docx':
        try:
            from docx import Document
            from docx.shared import Inches, Pt
            from docx.oxml import OxmlElement
            from docx.oxml.ns import qn
        except ImportError as error:
            raise ReportError('office_renderer_missing', '当前实例尚未安装Office导出依赖', 503) from error
        document = Document()
        section = document.sections[0]
        section.left_margin = section.right_margin = Inches(.8)
        available_width = section.page_width - section.left_margin - section.right_margin
        style = document.styles['Normal']
        style.font.name, style.font.size = 'Noto Sans CJK SC', Pt(10)
        style.element.get_or_add_rPr().rFonts.set(qn('w:eastAsia'), 'Noto Sans CJK SC')
        document.add_heading(package['name'], 0)
        for element in ordered(package):
            title = str(element.get('settings', {}).get('title', ''))
            if element['type'] == 'page-break':
                document.add_page_break()
                continue
            if title:
                document.add_heading(title, 1 if element['type'] == 'heading' else 2)
            content = text_nodes(element.get('settings', {}).get('content'))
            if element['type'] == 'toc':
                content = '\n'.join(str(item.get('settings', {}).get('title', '')) for item in ordered(package) if item['type'] == 'heading')
            if content:
                document.add_paragraph(content)
            table_data = native_table(element, package)
            if table_data:
                columns, rows = table_data
                groups = [list(range(len(columns)))] if len(columns) <= 6 else [[0, *range(offset, min(len(columns), offset + 5))] for offset in range(1, len(columns), 5)]
                for group_index, indices in enumerate(groups):
                    if len(groups) > 1:
                        document.add_paragraph(f'列分组 {group_index + 1}/{len(groups)}（首列重复用于定位）')
                    table = document.add_table(rows=1, cols=max(1, len(indices)))
                    table.style = 'Light Shading Accent 1'
                    for index, column in enumerate(indices):
                        table.rows[0].cells[index].text = str(columns[column])
                    repeat = OxmlElement('w:tblHeader')
                    table.rows[0]._tr.get_or_add_trPr().append(repeat)
                    for values in rows:
                        cells = table.add_row().cells
                        for index, column in enumerate(indices):
                            cells[index].text = str(values[column] if column < len(values) and values[column] is not None else '—')
            if element['id'] in images:
                document.add_picture(io.BytesIO(images[element['id']]), width=available_width)
            for snapshot_id in element.get('snapshots', {}).values():
                provenance = package['snapshots'][snapshot_id]['provenance']
                document.add_paragraph(f"来源：{provenance.get('run_id') or provenance.get('version_id') or snapshot_id} · 数据截至 {provenance.get('captured_at', '')}", style='Caption')
        document.save(output)
    elif format == 'pptx':
        try:
            from pptx import Presentation
            from pptx.util import Inches, Pt
        except ImportError as error:
            raise ReportError('office_renderer_missing', '当前实例尚未安装Office导出依赖', 503) from error
        slides = Presentation()
        slides.slide_width, slides.slide_height = Inches(13.333), Inches(7.5)
        for element in ordered(package):
            if element['type'] == 'page-break':
                continue
            table_data = native_table(element, package)
            title_text = str(element.get('settings', {}).get('title') or package['name'])
            title_text, title_height, body_top, body_height = slide_area(title_text)
            provenance_text = ' · '.join(str(package['snapshots'][identity]['provenance'].get('run_id') or identity) + ' · 数据截至 ' + str(package['snapshots'][identity]['provenance'].get('captured_at', '')) for identity in element.get('snapshots', {}).values())
            # 多作业来源可能超过一行；提前为完整页脚留空间，不裁掉最后一份来源或覆盖科学图。
            footer_height = max(.3, len(wrapped_lines(provenance_text + ' · 999/999', 160)) * 12 / 72 + .1)
            footer_top = 7.35 - footer_height
            body_height = min(body_height, footer_top - .2 - body_top)
            if body_height < .5:
                raise ReportError('office_source_too_long', '来源信息过长，无法在幻灯片保留完整正文，请使用Word或数据包', 422)
            content = text_nodes(element.get('settings', {}).get('content'))
            if element['type'] == 'toc':
                content = '\n'.join(str(item.get('settings', {}).get('title', '')) for item in ordered(package) if item['type'] == 'heading')
            chunks = table_pages(*table_data, body_height) if table_data else [None] if element['id'] in images else text_pages(content, body_height)
            for page_index, chunk in enumerate(chunks):
                slide = slides.slides.add_slide(slides.slide_layouts[6])
                title = slide.shapes.add_textbox(Inches(.5), Inches(.3), Inches(12.3), Inches(title_height)).text_frame
                title.word_wrap = True
                title.text = title_text
                title.paragraphs[0].font.size = Pt(24)
                if table_data:
                    columns, rows, header_lines = chunk
                    line_counts = [header_lines, *[lines for _, lines in rows]]
                    table_height = min(body_height, sum((lines * 18 + 10) / 72 for lines in line_counts))
                    table = slide.shapes.add_table(len(rows) + 1, max(1, len(columns)), Inches(.5), Inches(body_top), Inches(12.3), Inches(table_height)).table
                    for row_index, values in enumerate([columns, *[row for row, _ in rows]]):
                        table.rows[row_index].height = Inches((line_counts[row_index] * 18 + 10) / 72)
                        for column_index, value in enumerate(values):
                            cell = table.cell(row_index, column_index)
                            cell.margin_top = cell.margin_bottom = Inches(.04)
                            cell.margin_left = cell.margin_right = Inches(.08)
                            cell.text_frame.word_wrap = True
                            cell.text = str(value if value is not None else '—')
                            for paragraph in cell.text_frame.paragraphs:
                                paragraph.font.size = Pt(11)
                                paragraph.font.name = 'Noto Sans CJK SC'
                                paragraph.line_spacing = Pt(16)
                                paragraph.space_before = paragraph.space_after = Pt(0)
                                for run in paragraph.runs:
                                    run.font.size = Pt(11)
                                    run.font.name = 'Noto Sans CJK SC'
                elif element['id'] in images:
                    from PIL import Image
                    content = images[element['id']]
                    with Image.open(io.BytesIO(content)) as image:
                        width, height = image.size
                    scale = min(12.3 / width, body_height / height)
                    slide.shapes.add_picture(io.BytesIO(content), Inches(.5 + (12.3 - width * scale) / 2), Inches(body_top), width=Inches(width * scale), height=Inches(height * scale))
                else:
                    frame = slide.shapes.add_textbox(Inches(.6), Inches(body_top), Inches(12), Inches(body_height)).text_frame
                    frame.word_wrap = True
                    frame.text = chunk
                    for paragraph in frame.paragraphs:
                        paragraph.font.size = Pt(18)
                footer = slide.shapes.add_textbox(Inches(.5), Inches(footer_top), Inches(12.3), Inches(footer_height)).text_frame
                footer.margin_top = footer.margin_bottom = 0
                footer.word_wrap = True
                footer.text = '\n'.join(wrapped_lines(provenance_text + (f' · {page_index + 1}/{len(chunks)}' if len(chunks) > 1 else ''), 160))
                for paragraph in footer.paragraphs:
                    paragraph.font.size = Pt(9)
                    paragraph.line_spacing = Pt(12)
                    paragraph.space_before = paragraph.space_after = Pt(0)
                # 默认主题字体在不同Office系统可能不同，明确中文和西文字体。
                for shape in slide.shapes:
                    if shape.has_text_frame:
                        for paragraph in shape.text_frame.paragraphs:
                            paragraph.font.name = 'Noto Sans CJK SC'
                            for run in paragraph.runs:
                                run.font.name = 'Noto Sans CJK SC'
        if not slides.slides:
            slide = slides.slides.add_slide(slides.slide_layouts[0])
            slide.shapes.title.text = package['name']
        slides.save(output)
    else:
        raise ReportError('export_format_unsupported', '未实现此导出格式')
    return output.getvalue()
