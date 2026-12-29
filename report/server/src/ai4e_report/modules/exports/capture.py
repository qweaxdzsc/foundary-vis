"""从真实离线阅读器取得科学图、Studio 参数行和运行事实，无网络或二次取数。"""
import asyncio
import base64
import io
import re

from PIL import Image

from ...infrastructure.errors import ReportError
from .content import Table, block_for, combine_missing, identities, ordered, plain
from .scene_media import scene_media
from .workflow import bind_parameters, capture_workflow


async def ready(page, package, markup):
    """核对所有快照、WebGL、Studio 回执及图片解码，防止捕获占位画面。"""
    await page.evaluate("window.__REPORT_EXPORT__ = true")
    await page.set_content(markup.decode(), wait_until='load')
    elements = ordered(package)
    expected = [e['id'] for e in elements if e.get('snapshots')]
    charts = [e['id'] for e in elements if e['type'] == 'echarts']
    scenes = [e['id'] for e in elements if e['type'] == 'scene3d' or any(
        package['snapshots'][sid]['data']['kind'] == 'scene3d' for sid in identities(e))]
    await page.wait_for_function("""ids => document.querySelector('.report-offline') &&
        ids.every(id => document.getElementById(id)?.querySelector('[data-snapshot-ready=true]'))""",
        arg=expected, timeout=60000)
    if charts:
        await page.wait_for_function('''ids => ids.every(id =>
          document.getElementById(id)?.querySelector('[data-chart-ready]'))''', arg=charts, timeout=30000)
        if await page.locator('[data-chart-ready=error]').count():
            raise ReportError('chart_invalid', '图表配置与快照不匹配，请先修正图表', 422)
    if scenes:
        await page.wait_for_function("""ids => ids.every(id =>
            document.getElementById(id)?.querySelector('.report-scene[data-scene-ready=true] canvas'))""",
            arg=scenes, timeout=60000)
    for frame in await page.locator('iframe').all():
        await frame.scroll_into_view_if_needed(timeout=60000)
        await page.wait_for_function("frame => frame.dataset.rendered === 'true'",
                                     arg=await frame.element_handle(), timeout=60000)
    await page.wait_for_function("""() => [...document.images].every(i => i.complete && i.naturalWidth > 0)
        && [...document.querySelectorAll('iframe')].every(f => f.dataset.rendered === 'true')
        && [...document.querySelectorAll('.report-scene')].every(s => s.dataset.sceneReady === 'true')""", timeout=60000)
    await page.add_style_tag(content="""
        .report-reader-element:has(.report-studio-view[data-workflow]){grid-column:1/span 12!important}
        .report-reader-element .report-studio-view[data-workflow]{height:1060px!important;flex:none}
        .report-source,.report-expand,.report-curve-screen,.legend2 button{display:none!important}
        .report-reader-element .report-curve-print{display:block!important;width:100%;height:auto}
        .report-reader-element .chart{height:auto;flex:none;overflow:visible}
        .report-reader-element .legend2{flex-wrap:wrap;height:auto;white-space:normal;overflow-wrap:anywhere}
        .report-reader-element .legend2 span{max-width:100%}
        .report-reader-element .report-element-content{overflow:visible}
        .report-reader-element:has(.chart){align-self:start;overflow:visible}
        .report-reader-element .report-scene-viewport{max-height:700px}
        .report-reader-element .report-scene-legend{overflow-wrap:anywhere}
    """)
    await page.evaluate('document.fonts.ready')


def _expand_parameters(block, document):
    """仅当分组、参数路径与省略前缀唯一匹配时补全值，不重算 Studio 的绑定或差异。"""
    if not block.table or block.table.header != ['节点', '参数', '值']:
        return
    groups = {}
    for node in document.get('nodes') or []:
        groups.setdefault(node.get('name'), []).append(node.get('parameters') or {})
    groups['全局值'] = [(document.get('authoring') or {}).get('globals') or {}]
    for row in block.table.rows:
        name, path, value = row
        if not value.endswith('…'):
            continue
        matches = set()
        for entry in groups.get(name, []):
            for part in path.split('.'):
                entry = entry.get(part) if isinstance(entry, dict) else None
            if entry is not None and plain(entry).startswith(value[:-1]):
                matches.add(plain(entry))
        if len(matches) == 1:
            row[2] = matches.pop()
        else:
            block.note = '含 Studio 缩略显示的参数，完整值请查阅 ZIP 中的工作流 JSON。'


async def _studio(block, iframe, data, format):
    """从已回执的 Studio 表格读取所有行，不自行推算节点或作业间差异。"""
    await iframe.scroll_into_view_if_needed()
    frame = await (await iframe.element_handle()).content_frame()
    if frame is None:
        raise ReportError('export_render_failed', '工作流阅读器已离开页面', 422)
    await asyncio.wait_for(frame.evaluate("""async () => {
        await document.fonts.ready; await new Promise(done => requestAnimationFrame(() => requestAnimationFrame(done)))
    }"""), timeout=30)
    if block.kind in ('parameters', 'parameter-diff', 'metric-comparison'):
        matrix = await frame.evaluate("""() => {
            const table = document.querySelector('table.vc-matrix');
            if (!table?.tHead || !table.tBodies.length) return null;
            const cellText = cell => cell.innerText.replace(/\\s*\\n\\s*/g, ' · ').trim()
            let group = '';
            const rows = [];
            const head = [...table.tHead.rows[0].cells].map(cellText);
            for (const tr of table.tBodies[0].rows) {
                if (tr.classList.contains('vc-group-row')) {
                    group = cellText(tr.cells[0]); continue;
                }
                if (tr.cells.length !== head.length) return null;
                rows.push([group, ...[...tr.cells].map(cellText)]);
            }
            return {head, rows};
        }""")
        if matrix and matrix['rows']:
            head, rows = matrix['head'], matrix['rows']
            if block.kind == 'parameters' and len(head) == 2:
                head = ['参数', '值']
            if any(row[0] for row in rows):
                head = ['节点', *head]
            else:
                rows = [row[1:] for row in rows]
            block.table = Table(head, rows)
            return
    if block.kind == 'workflow-canvas':
        await capture_workflow(block, frame, data['compilation']['document'], format == 'pptx')
        return
    # 空对比场景以明确说明代替全白图片。
    has_content = await frame.evaluate("""() => Boolean(document.body.innerText.trim()
        || document.querySelector('canvas,svg,img'))""")
    if not has_content:
        block.kind, block.text = 'missing', 'Studio 未返回可展示的差异内容'
        return
    block.image = await iframe.screenshot(type='png')


async def _facts(block, target):
    """沿用前端核验后的值和警告，日期和时长不从标识二次推断。"""
    if block.kind == 'job-info':
        values = await target.evaluate("""e => [...e.querySelectorAll('.kpis > div')].map(
          row => [...row.children].map(cell => cell.textContent))""")
        if values:
            block.table = Table([v[0] for v in values], [[v[1] for v in values]])
    elif block.kind == 'steps':
        block.text, rows = await target.evaluate("""e => [
            [...e.querySelectorAll('.run-summary,.run-facts>.env-note,.run-facts>strong')].map(n=>n.innerText).join('\\n'),
            [...e.querySelectorAll('.steps > div')].map(row=>[...row.children].map(
               c=> c.tagName === 'I' ? c.title : c.textContent))]""")
        if rows:
            block.table = Table(['名称', '状态', '记录区间', '用时'], rows)
    elif block.kind == 'environment':
        rows, block.text = await target.evaluate("""e => [
            [...e.querySelectorAll('.env-row')].map(n=>[
                [n.closest('section')?.querySelector('strong')?.innerText,
                 n.closest('.env-attempt')?.querySelector('strong')?.innerText].filter(Boolean).join(' · '),
                ...[...n.children].map(c=>c.textContent)]),
            [...e.querySelectorAll('.env-view > strong,.env-note,.env-attempt > span')].map(n=>n.innerText).join('\\n')]""")
        if rows:
            block.table = Table(['来源', '配置', '值'], rows)
        elif block.text:
            block.kind = 'missing'


def _file(package, sid, name):
    """仅解码同一快照清单内的离线数据。"""
    return base64.b64decode(package['files'][sid + '/' + name].split(',', 1)[1], validate=True)


async def _curve(block, target):
    """受信任阅读器生成的纯 SVG 独立保留矢量，Office 另备含注释的高分辨率图。"""
    chart = target.locator('.chart')
    block.svg = await chart.evaluate("""node => {
        const svg = node.querySelector('.report-curve-print');
        return svg ? svg.outerHTML : '';
    }""")
    labels = await chart.locator('.legend2 span').all_text_contents()
    warnings = await chart.locator('.ant-alert').all_inner_texts()
    block.note = ' · '.join(warnings)
    block.details = '  /  '.join(labels)
    if not block.svg:
        block.kind, block.text = 'missing', block.note or '当前坐标范围内无可绘制的数据'
        block.note = ''
        return
    block.image = await chart.screenshot(type='png')


async def capture(page, package, markup, format):
    """把画布元素映射成同一批图文块，再分送各格式。不改变发布包和存储。"""
    await ready(page, package, markup)
    result = []
    animation_budget = 4 if format == 'pptx' else 0
    for element in ordered(package):
        b = block_for(element, package)
        result.append(b)
        ids = identities(element)
        if not ids or b.heading or b.kind in ('conclusion', 'text', 'page-break', 'toc'):
            continue
        data = package['snapshots'][ids[0]]['data']
        article = page.locator('[id="' + b.id + '"]')
        target = article.locator('.report-element-content')
        if not b.title and b.settings.get('showTitle') is not False and await article.locator('h4').count():
            b.title = await article.locator('h4').first.text_content()
        if b.settings.get('showSource') is not False:
            source = await target.locator('.report-source').all_text_contents()
            b.source = ' · '.join(re.sub(r'^来源[：:]\s*', '', v) for v in source)
        if b.table or b.text:
            continue
        await target.scroll_into_view_if_needed()
        if await target.locator('.missing-fact').count() or b.kind == 'yaml':
            missing = await target.locator('.missing-fact strong').all_text_contents()
            b.kind, b.text = 'missing', ' '.join(missing) or '未核验 YAML 原文'
        elif b.kind in ('job-info', 'steps', 'environment'):
            await _facts(b, target)
        elif await target.locator('iframe').count():
            await _studio(b, target.locator('iframe').first, data, format)
            if b.kind == 'parameters':
                _expand_parameters(b, data['compilation']['document'])
        elif await target.locator('.report-scene').count():
            await scene_media(b, target.locator('.report-scene').first, animation_budget > 0)
            animation_budget -= 1
        elif b.kind == 'echarts':
            # 只读受信任渲染器生成的 SVG，清除交互样式，拒绝外链及脚本。
            chart = target.locator('.ec-plot')
            b.svg = await chart.evaluate('''el => {
                const svg = el.querySelector('svg')?.cloneNode(true)
                if (!svg || !svg.querySelector('path, polygon, circle') || svg.querySelector('image, script, foreignObject, a')) return ''
                svg.querySelectorAll('style').forEach(node => node.remove())
                // 图表容器中的绝对定位样式不能进入纸面文档，否则会压住页眉。
                svg.removeAttribute('style')
                svg.setAttribute('xmlns', 'http://www.w3.org/2000/svg')
                if (!svg.hasAttribute('viewBox')) svg.setAttribute('viewBox','0 0 '+svg.getAttribute('width')+' '+svg.getAttribute('height'))
                return new XMLSerializer().serializeToString(svg)
            }''')
            if not b.svg:
                raise ReportError('chart_invalid', '图表未产生可导出的矢量图形', 422)
            b.image = await chart.screenshot(type='png')
        elif await target.locator('.chart').count():
            await _curve(b, target)
        elif data.get('files') and data.get('kind') == 'video':
            if data.get('poster'):
                b.image = _file(package, ids[0], data['poster'])
            if format == 'pptx' and data['files'][0].get('media_type') == 'video/mp4' and (data.get('metadata') or {}).get('codec') == 'h264':
                b.movie = _file(package, ids[0], data['files'][0]['name'])
            b.note = '视频封面' if not b.movie else '视频 · 点击播放'
        elif data.get('files') and await target.locator('img.report-image').count():
            file = data['files'][0]
            if file.get('media_type') in ('image/png', 'image/jpeg'):
                b.image = _file(package, ids[0], file['name'])
            if data.get('sequence'):
                b.note = f"序列首帧 · 共 {len(data['files'])} 帧"
        if not (b.table or b.text or b.image):
            b.image = await target.screenshot(type='png')
        if b.image and not b.workflow:
            with Image.open(io.BytesIO(b.image)) as image:
                b.ratio = image.width / image.height
        b.text, b.note, b.source = plain(b.text), plain(b.note), plain(b.source)
    bind_parameters(result, package)
    return list(combine_missing(result))
