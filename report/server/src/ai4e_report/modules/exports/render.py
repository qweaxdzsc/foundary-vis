"""使用同一离线阅读器生成PDF与Office图像，原生文字和表格保留可编辑性。"""
import asyncio
import base64
import io
import os

from ...infrastructure.errors import ReportError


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
            expected = sum(bool(element.get('snapshots')) for element in package['document'].get('elements', []))
            await page.wait_for_function("count => document.querySelector('.report-offline') && document.querySelectorAll('[data-snapshot-ready=true]').length >= count", arg=expected, timeout=60000)
            await page.wait_for_function("() => [...document.images].every(image => image.complete && image.naturalWidth > 0) && [...document.querySelectorAll('iframe')].every(frame => frame.dataset.rendered === 'true') && [...document.querySelectorAll('.report-scene')].every(scene => scene.dataset.sceneReady === 'true')", timeout=60000)
            await page.evaluate('document.fonts.ready')
            await page.emulate_media(media='print')
            if format == 'pdf':
                return await page.pdf(format='A4', print_background=True, prefer_css_page_size=True)
            images = {}
            for element in package['document'].get('elements', []):
                if element['type'] not in {'heading', 'text', 'cover', 'conclusion', 'page-break', 'toc'} and not native_table(element, package):
                    images[element['id']] = await page.locator('[id="' + element['id'] + '"]').screenshot(type='png', timeout=60000)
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
            if content:
                document.add_paragraph(content)
            table_data = native_table(element, package)
            if table_data:
                columns, rows = table_data
                table = document.add_table(rows=1, cols=max(1, len(columns)))
                table.style = 'Light Shading Accent 1'
                for index, name in enumerate(columns):
                    table.rows[0].cells[index].text = str(name)
                repeat = OxmlElement('w:tblHeader')
                table.rows[0]._tr.get_or_add_trPr().append(repeat)
                for values in rows:
                    cells = table.add_row().cells
                    for index in range(len(columns)):
                        cells[index].text = str(values[index] if index < len(values) and values[index] is not None else '—')
            if element['id'] in images:
                document.add_picture(io.BytesIO(images[element['id']]), width=Inches(6.2))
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
            chunks = [None] if not table_data else [table_data[1][offset:offset + 12] for offset in range(0, max(1, len(table_data[1])), 12)]
            for page_index, rows in enumerate(chunks):
                slide = slides.slides.add_slide(slides.slide_layouts[6])
                title = slide.shapes.add_textbox(Inches(.5), Inches(.3), Inches(12.3), Inches(.7)).text_frame
                title.text = str(element.get('settings', {}).get('title') or package['name']) + (f' ({page_index + 1}/{len(chunks)})' if len(chunks) > 1 else '')
                title.paragraphs[0].font.size = Pt(24)
                if table_data:
                    columns = table_data[0]
                    table = slide.shapes.add_table(len(rows) + 1, max(1, len(columns)), Inches(.5), Inches(1.2), Inches(12.3), Inches(5.5)).table
                    for row_index, values in enumerate([columns, *rows]):
                        for column_index, value in enumerate(values):
                            cell = table.cell(row_index, column_index)
                            cell.text = str(value if value is not None else '—')
                            for paragraph in cell.text_frame.paragraphs:
                                paragraph.font.size = Pt(11)
                elif element['id'] in images:
                    from PIL import Image
                    content = images[element['id']]
                    with Image.open(io.BytesIO(content)) as image:
                        width, height = image.size
                    scale = min(12.3 / width, 5.4 / height)
                    slide.shapes.add_picture(io.BytesIO(content), Inches(.5 + (12.3 - width * scale) / 2), Inches(1.2), width=Inches(width * scale), height=Inches(height * scale))
                else:
                    content = text_nodes(element.get('settings', {}).get('content'))
                    frame = slide.shapes.add_textbox(Inches(.6), Inches(1.3), Inches(12), Inches(5.4)).text_frame
                    frame.word_wrap = True
                    frame.text = content
                    for paragraph in frame.paragraphs:
                        paragraph.font.size = Pt(18)
                footer = slide.shapes.add_textbox(Inches(.5), Inches(7), Inches(12.3), Inches(.3)).text_frame
                footer.text = ' · '.join(str(package['snapshots'][identity]['provenance'].get('run_id') or identity) for identity in element.get('snapshots', {}).values())
                footer.paragraphs[0].font.size = Pt(9)
        if not slides.slides:
            slide = slides.slides.add_slide(slides.slide_layouts[0])
            slide.shapes.title.text = package['name']
        slides.save(output)
    else:
        raise ReportError('export_format_unsupported', '未实现此导出格式')
    return output.getvalue()
