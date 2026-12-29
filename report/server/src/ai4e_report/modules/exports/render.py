"""使用隔离的离线浏览器生成 PDF 与 Office。格式写出器只接收冻结内容。"""
import asyncio
import os

from ...infrastructure.errors import ReportError
from .capture import capture


async def render(format, package, markup, inspection=None):
    """浏览器仅在当前请求存活。关闭后再执行 Office 的 CPU 密集写出。"""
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
            context = await browser.new_context(viewport={'width': (inspection or {}).get('width', 1200), 'height': 900},
                                                offline=True, device_scale_factor=2)
            await context.route('**/*', lambda route: route.abort())
            page = await context.new_page()
            if format == 'inspect' and inspection:
                from .inspection import inspect_page
                return await inspect_page(page, package, markup, inspection)
            if format == 'inspect':
                from .capture import ready
                import base64
                await ready(page, package, markup)
                boxes = await page.locator('.report-reader-element').evaluate_all("""els => els.map(el => {
                    const r=el.getBoundingClientRect()
                    return {id:el.id, width:Math.round(r.width), height:Math.round(r.height),
                      overflow:el.scrollWidth>el.clientWidth+2 || el.scrollHeight>el.clientHeight+2,
                      chart:el.querySelector('[data-chart-ready]')?.dataset.chartReady}
                })""")
                await page.evaluate("window.scrollTo(0,0)")
                image = await page.screenshot(type='jpeg', quality=72, scale='css')
                return {'boxes': boxes, 'preview': base64.b64encode(image).decode()}
            blocks = await capture(page, package, markup, format)
            if format == 'pdf':
                from .print_pdf import print_pdf
                await page.close()
                return await print_pdf(await context.new_page(), package, blocks)
        except ReportError:
            raise
        except Exception as error:
            raise ReportError('export_render_failed', '冻结报告未完成可见渲染，未生成缺内容的文件', 422) from error
        finally:
            await browser.close()
    return await asyncio.to_thread(office, format, package, blocks)


def office(format, package, blocks):
    """延迟加载 Office 依赖，不影响独立的 VIS 环境。"""
    try:
        if format == 'docx':
            from .word import word
            return word(package, blocks)
        if format == 'pptx':
            from .slides import slides
            return slides(package, blocks)
    except ImportError as error:
        raise ReportError('office_renderer_missing', '当前实例尚未安装Office导出依赖', 503) from error
    raise ReportError('export_format_unsupported', '未实现此导出格式')
