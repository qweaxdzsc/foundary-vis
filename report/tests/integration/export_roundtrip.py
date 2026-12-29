"""真实导出运行验证：明确生成样例、真实快照/SQLite/Chromium和Office文件。"""
import argparse
import asyncio
import csv
import hashlib
import io
import json
from pathlib import Path
import subprocess
import tempfile
import zipfile

from PIL import Image
from ai4e_report.adapters.control import Actor
from ai4e_report.contracts import Document, Element, Layout
from ai4e_report.infrastructure.blobs import BlobStore
from ai4e_report.infrastructure.config import Settings
from ai4e_report.infrastructure.persistence import Database
from ai4e_report.modules.exports import ExportService
from ai4e_report.modules.reports import ReportService
from ai4e_report.modules.snapshots import SnapshotService


def generated_workflow():
    """两个真实排版的合成卡片和一条边，初始坐标故意含有负值。"""
    nodes = []
    for i, label in enumerate(('样例数据准备', '样例模型训练')):
        nodes.append({'id': f'example{i}', 'kind': 'atom', 'name': label,
                      'catalog': {'id': 'Train.Example', 'family': 'Train', 'version': '1.0',
                                  'kind': 'atom', 'name': label, 'subclass': None, 'slots': [],
                                  'resource_kind': None, 'capabilities': [], 'inputs': {}, 'outputs': {},
                                  'parameters': [{'name': 'epochs', 'required': True, 'default': 1, 'value_schema': None}]},
                      'position': {'x': i*390-120, 'y': i*540-350},
                      'parameters': {'epochs': i+1}})
    edge = {'id': 'connect', 'kind': 'execution', 'source': 'example0', 'target': 'example1',
            'source_port': None, 'target_port': None, 'slot': None}
    return {'schema_version': 'foundry.workflow/v1', 'nodes': nodes, 'edges': [edge],
            'viewport': {'x': 0, 'y': 0, 'zoom': 1}}


class SampleProducer:
    """仅替换上游服务边界，所有内容标为生成样例，不能当真实科学结论。"""

    def __init__(self, blobs):
        """生成几何也使用正式不可变存储门面，测试不提供生产上游接口。"""
        self.blobs = blobs

    async def collect(self, actor, credentials, payload, checkpoint):
        """返回完整的曲线和表格，所有格式使用同一成功快照。"""
        if payload['kind'] == 'metric-curve':
            data = {'kind': 'metric-curve', 'series': [{'key': 'generated/train-loss', 'unit': '1', 'points': [{'step': index // 2, 'timestamp': 1700000000000 + index, 'value': 1 / (1 + index / 100)} for index in range(20001)]}]}
        elif payload['kind'] in {'workflow-canvas', 'parameters', 'yaml'}:
            data = {'kind': payload['kind'], 'compilation': {'document': generated_workflow(), 'awf_yaml': 'name: explicit-generated-workflow\n'}}
        elif payload['kind'] == 'key-metrics':
            data = {'kind': 'key-metrics', 'metrics': [{'source': 'monitoring', 'call_path': 'generated/Train', 'key': 'loss', 'value': .25, 'unit': '1'}]}
        elif payload['kind'] == 'scene3d':
            content = b'<VTKFile type="PolyData" version="0.1" byte_order="LittleEndian"><PolyData><Piece NumberOfPoints="4" NumberOfPolys="4"><PointData Scalars="temperature"><DataArray type="Float32" Name="temperature" format="ascii">0 1 2 3</DataArray></PointData><Points><DataArray type="Float32" NumberOfComponents="3" format="ascii">0 0 0 2 0 0 0 1 0 0 0 3</DataArray></Points><Polys><DataArray type="Int32" Name="connectivity" format="ascii">0 2 1 0 1 3 0 3 2 1 2 3</DataArray><DataArray type="Int32" Name="offsets" format="ascii">3 6 9 12</DataArray></Polys></Piece></PolyData></VTKFile>'
            data = {'kind': 'scene3d', 'scene': {'schema': 1, 'objects': [{'id': 'generated-tetra', 'name': '生成四面体', 'file': 'tetra.vtp', 'array': 'temperature', 'range': [0, 3]}]}, 'files': [{'name': 'tetra.vtp', 'media_type': 'application/vnd.vtk.vtp', **self.blobs.put(content)}]}
        elif payload['kind'] == 'stress-table':
            data = {'kind': 'table', 'columns': ['样例编号', *['宽表列' + str(i) for i in range(1, 10)]], 'rows': [[f'case-{r:03}', *[f'行{r}列{c}：' + '中文科学结果' * 5 for c in range(1, 10)]] for r in range(8)]}
        else:
            data = {'kind': 'table', 'columns': ['生成样例编号', '数值', '单位'], 'rows': [[f'case-{index:03}', index / 10, 'm/s'] for index in range(27)]}
        return data, {'run_id': 'generated-export-sample', 'provider': 'explicit-test-producer', 'status': 'succeeded'}


def office_pictures(word, slides, identity):
    """按真实元素身份读回正文与同排图片，演示媒体使用可独立显示的海报。"""
    references = [node.xpath('.//a:blip/@r:embed')[0] for node in word._element.xpath('.//w:drawing')
                  if node.xpath('.//wp:docPr/@name') == ['report:' + identity]]
    assert len(references) == 1, f'Word 图片不唯一 {identity}'
    matched = [shape for slide in slides.slides for shape in slide.shapes if shape.name == 'report:' + identity]
    assert len(matched) == 1, f'PPT 图片不唯一 {identity}'
    picture = matched[0]
    if picture.shape_type == 13:
        content = picture.image.blob
    else:
        content = picture.poster_frame.blob
        assert any(shape.name == 'poster:' + identity and shape.image.blob == content
                   for slide in slides.slides for shape in slide.shapes)
    return word.part.related_parts[references[0]].blob, content


def assert_compound_slides(slides, path, with_viewer):
    """验证双栏媒体组合、真实内嵌短片、原生图表的全部采样和投影画幅。"""
    groups = [{s.name for s in slide.shapes} for slide in slides.slides]
    assert any({'report:sample-image', 'report:sample-video'} <= names for names in groups)
    for slide in slides.slides:
        for shape in slide.shapes:
            assert min(shape.left, shape.top) >= -1
            assert shape.left+shape.width <= slides.slide_width+4
            assert shape.top+shape.height <= slides.slide_height+4
    objects = [s for slide in slides.slides for s in slide.shapes if s.has_chart and s.name == 'report:sample-metric-curve']
    assert len(objects) == 1
    chart = objects[0].chart
    assert chart.value_axis._element.xpath('c:scaling/c:logBase/@val') == ['10']
    ys = chart.series[0]._element.xpath('c:yVal/c:numRef/c:numCache/c:pt/c:v/text()')
    assert len(ys) == 20001
    xs = chart.series[0]._element.xpath('c:xVal/c:numRef/c:numCache/c:pt/c:v/text()')
    assert [float(v) for v in xs] == [i//2 for i in range(20001)]
    assert all(abs(float(v) - 1/(1+i/100)) < 1e-13 for i, v in enumerate(ys))
    with zipfile.ZipFile(path) as archive:
        movies = [key for key in archive.namelist() if key.endswith('.mp4')]
        assert len(movies) == (2 if with_viewer else 1)
        assert len([key for key in archive.namelist() if key.endswith('.xlsx')]) == 1
        for key in movies:
            with tempfile.TemporaryDirectory(prefix='report-video-readback-') as root:
                movie = Path(root) / 'video.mp4'
                movie.write_bytes(archive.read(key))
                output = subprocess.run(['ffmpeg', '-v', 'error', '-i', str(movie), '-f', 'framemd5', '-'],
                                        capture_output=True, check=True, timeout=30).stdout.decode()
                assert len({row.split(',')[-1].strip() for row in output.splitlines() if not row.startswith('#')}) > 8


def assert_workflow(output, word, slides):
    """真实输出须同时保留文字、连线、兼容位图、节点目标和返回关系。"""
    for content in office_pictures(word, slides, 'viewer-workflow-canvas'):
        with Image.open(io.BytesIO(content)) as im:
            pixels = im.convert('L')
            assert sum(pixels.histogram()[:140]) > 500
    for ext in ('docx', 'pptx'):
        with zipfile.ZipFile(output / ('report.' + ext)) as files:
            svg = next(files.read(n) for n in files.namelist() if n.endswith('/workflow1.svg'))
            assert b'<path ' in svg and all(name.encode() in svg for name in ('样例数据准备', '样例模型训练'))
    links = word._element.xpath('.//w:hyperlink/@w:anchor')
    marks = word._element.xpath('.//w:bookmarkStart/@w:name')
    assert len([k for k in links if k.startswith('param_')]) == 2 and set(links) <= set(marks)
    hidden = [s for s in slides.slides if s._element.get('show') == '0']
    home = next(s for s in slides.slides if any(x.name == 'report:viewer-workflow-canvas' for x in s.shapes))
    buttons = [s for s in home.shapes if s.name.startswith('!!wf')]
    assert len(hidden) == len(buttons) == 2
    for button, detail in zip(buttons, hidden):
        assert button.click_action.target_slide == detail
        assert next(s for s in detail.shapes if s.name == 'return').click_action.target_slide == home
        assert any(s.name == button.name for s in detail.shapes)
        assert 'epochs' in detail.notes_slide.notes_text_frame.text
    pdf = (output / 'report.pdf').read_bytes()
    assert pdf.count(b'/FitR ') == 2 and pdf.count(b'/Dest /param_') == 2


def assert_scene_pixels(word, slides):
    """识别样例四面体的彩色表面，空白、加载图标或单独的色条都不能通过。"""
    for content in office_pictures(word, slides, 'viewer-scene3d'):
        with Image.open(io.BytesIO(content)) as image:
            center = image.convert('RGB').crop((image.width // 4, 0, image.width * 3 // 4, image.height))
            assert sum(max(rgb) - min(rgb) > 40 for rgb in center.getdata()) > 500, '三维场景未实际绘制'


def assert_yaml_pixels(word, slides):
    """检测差异表正文而非仅检查图片文件存在。"""
    for content in office_pictures(word, slides, 'viewer-yaml-diff'):
        with Image.open(io.BytesIO(content)) as image:
            # 生成样例第一行正文位于左上；浅灰背景不算文字，旧的纯白图在这里失败。
            text = image.convert('RGB').crop((100, 0, min(600, image.width), min(60, image.height)))
            assert sum(max(pixel) < 160 for pixel in text.getdata()) > 100, 'YAML差异正文未实际绘制'


async def scenario(web_root, output, stress=False, with_viewer=False):
    """调用正式公开门面，生成五种文件并读回Office结构和ZIP原始数据。"""
    output.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='report-export-data-') as temporary:
        root = Path(temporary)
        settings = Settings(studio_viewer_origin=None, data_root=root, control_url='https://unused.invalid/api/v1', public_origin='https://unused.invalid', web_root=web_root)
        database, blobs = Database(root), BlobStore(root, settings.max_snapshot_bytes)
        reports = ReportService(database, settings.max_document_bytes)
        snapshots = SnapshotService(database, blobs, reports, SampleProducer(blobs))
        reports.snapshots = snapshots
        exports = ExportService(database, blobs, reports, snapshots, settings)
        actor = Actor('generated-user', 'generated-project', 'generated-task', True, False)
        report = reports.create(actor, '生成样例：全量科学报告导出验证', Document(), 'sample-create')
        elements = [Element(id='heading', type='heading', layout=Layout(w=12, h=3), settings={'title': '隔离验证', 'content': {'type': 'doc', 'content': [{'type': 'heading', 'attrs': {'level': 2}, 'content': [{'type': 'text', 'text': '生成样例，不代表真实科学结果'}]}]}})]
        for index, kind in enumerate(['metric-curve', 'table']):
            operation = await snapshots.create(actor, None, report['id'], 'sample-' + kind, {'kind': kind})
            await snapshots.tasks[operation['id']]
            result = snapshots.operation(actor, report['id'], operation['id'])
            assert result['status'] == 'succeeded', result
            elements.append(Element(id='sample-' + kind, type=kind, jobs=['generated-job'], layout=Layout(x=0, y=3 + index * 14, w=12, h=14), snapshots={'generated-job': result['snapshot_id']}, settings={'title': '完整20,001点曲线' if kind == 'metric-curve' else '可编辑的27行数值表'}))
        if with_viewer:
            # 实际Studio展示代码与vtk.js进入同一HTML/PDF/Office冻结链；固定输入明确生成。
            kinds = {'workflow-canvas': 'workflow-canvas', 'parameters': 'parameters', 'parameter-diff': 'parameters', 'workflow-diff': 'workflow-canvas', 'change-list': 'workflow-canvas', 'yaml-diff': 'yaml', 'metric-comparison': 'key-metrics', 'scene3d': 'scene3d'}
            curve = next(element for element in elements if element.type == 'metric-curve')
            elements.append(Element(id='viewer-curve-overlay', type='curve-overlay', jobs=['generated-A', 'generated-B'], snapshots={key: next(iter(curve.snapshots.values())) for key in ['generated-A', 'generated-B']}, layout=Layout(y=160, w=12, h=14), settings={'title': '生成样例：曲线叠加'}))
            for index, (type, kind) in enumerate(kinds.items()):
                operation = await snapshots.create(actor, None, report['id'], 'viewer-' + type, {'kind': kind})
                await snapshots.tasks[operation['id']]
                result = snapshots.operation(actor, report['id'], operation['id'])
                assert result['status'] == 'succeeded', result
                keys = ['generated-A', 'generated-B', 'generated-C'] if type == 'metric-comparison' else ['generated-A', 'generated-B'] if 'diff' in type or type == 'change-list' else ['generated-A']
                elements.append(Element(id='viewer-' + type, type=type, jobs=keys, layout=Layout(y=40 + index * 16, w=12, h=15), snapshots={key: result['snapshot_id'] for key in keys}, settings={'title': '生成样例：' + type, 'job_labels': {key: key for key in keys}}))
        if stress:
            text = '\n'.join(f'第{index}段：' + '这是用于验证中文长正文分页与内容完整性的生成样例。' * 6 for index in range(25))
            elements.append(Element(id='long-text', type='text', layout=Layout(y=40, w=12, h=10), settings={'title': '中文长标题与正文分页验证：' + '所有内容必须完整保留。' * 5, 'content': {'type': 'doc', 'content': [{'type': 'paragraph', 'content': [{'type': 'text', 'text': text}]}]}}))
            operation = await snapshots.create(actor, None, report['id'], 'sample-stress-table', {'kind': 'stress-table'})
            await snapshots.tasks[operation['id']]
            result = snapshots.operation(actor, report['id'], operation['id'])
            assert result['status'] == 'succeeded', result
            elements.append(Element(id='stress-table', type='table', snapshots={'generated-job': result['snapshot_id']}, layout=Layout(y=50, w=12, h=15), settings={'title': '完整10列长单元格表，重复首列分组'}))
        image = io.BytesIO()
        Image.new('RGB', (480, 240), '#128173').save(image, format='PNG')
        uploaded = snapshots.upload(actor, report['id'], image.getvalue(), 'image')
        elements.append(Element(id='sample-image', type='upload-image', snapshots={'upload': uploaded['snapshot_id']}, layout=Layout(y=31, w=6, h=8), settings={'title': '生成纯色图片'}))
        video = root / 'generated.mp4'
        subprocess.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i', 'testsrc2=size=320x180:rate=15', '-t', '1.2', '-c:v', 'libx264', '-pix_fmt', 'yuv420p', str(video)], check=True, timeout=30)
        uploaded = snapshots.upload(actor, report['id'], video.read_bytes(), 'video')
        video_snapshot = snapshots.read(actor, report['id'], uploaded['snapshot_id'])
        assert video_snapshot['data']['metadata']['codec'] == 'h264'
        elements.append(Element(id='sample-video', type='upload-video', snapshots={'upload': uploaded['snapshot_id']}, layout=Layout(x=6, y=31, w=6, h=8), settings={'title': '生成视频与真实提取封面'}))
        report = reports.save(actor, report['id'], 1, Document(elements=elements), 'sample-save')
        results = {}
        try:
            for format in (['docx', 'pptx'] if stress else ['html', 'pdf', 'zip', 'docx', 'pptx']):
                operation = await exports.create(actor, report['id'], report['revision'], format, 'sample-export-' + format)
                await asyncio.gather(*list(exports.tasks.values()))
                result = exports.read(actor, report['id'], operation['id'])
                results[format] = result
                if result['status'] != 'succeeded':
                    continue
                _, content = exports.download(actor, report['id'], operation['id'])
                (output / ('report.' + format)).write_bytes(content)
                results[format] = {'status': 'succeeded', 'bytes': len(content), 'sha256': hashlib.sha256(content).hexdigest()}
            (output / 'results.json').write_text(json.dumps({'boundary': 'generated samples; actual installed Report services/Chromium/ffmpeg; no real Control/VIS/193 acceptance', 'exports': results}, ensure_ascii=False, indent=2))
            assert all(result['status'] == 'succeeded' for result in results.values()), results
            if not stress:
                with zipfile.ZipFile(output / 'report.zip') as archive:
                    names = [name for name in archive.namelist() if name.endswith('.csv')]
                    tables = [list(csv.reader(io.StringIO(archive.read(key).decode('utf-8-sig')))) for key in names]
                    curves = [table for table in tables if table[0] == ['key', 'step', 'timestamp', 'value']]
                    assert len(curves) == 1 and len(curves[0]) == 20002
                    assert [int(row[1]) for row in curves[0][1:]] == [i // 2 for i in range(20001)]
                    assert any(len(t) == 28 and t[-1][0] == 'case-026' for t in tables)
                    assert 'index.html' in archive.namelist() and archive.read('report.html') == (output / 'report.html').read_bytes()
                    manifest = json.loads(archive.read('manifest.json'))
                    assert set(archive.namelist()) == set(manifest) | {'manifest.json'}
                    assert all(hashlib.sha256(archive.read(k)).hexdigest() == v['sha256'] for k, v in manifest.items())
            from docx import Document as Word
            from pptx import Presentation
            word, slides = Word(output / 'report.docx'), Presentation(output / 'report.pptx')
            assert any(len(table.rows) == 28 for table in word.tables)
            if with_viewer:
                assert_yaml_pixels(word, slides)
                assert_scene_pixels(word, slides)
                assert_workflow(output, word, slides)
            if not stress:
                assert_compound_slides(slides, output / 'report.pptx', with_viewer)
                tables = [shape.table for slide in slides.slides for shape in slide.shapes if shape.has_table and shape.name=='report:sample-table']
                assert len(tables) >= 2 and all(t.cell(0, 0).text == '生成样例编号' for t in tables)
                assert [row.cells[0].text for t in tables for row in list(t.rows)[1:]] == [f'case-{i:03}' for i in range(27)]
            else:
                assert all(f'第{index}段' in '\n'.join(p.text for p in word.paragraphs) for index in range(25))
                text = '\n'.join(shape.text if shape.has_text_frame else '\n'.join(cell.text for row in shape.table.rows for cell in row.cells) if shape.has_table else '' for slide in slides.slides for shape in slide.shapes)
                assert all(f'第{index}段' in text for index in range(25))
                assert all(f'行{r}列{c}：' in text for r in range(8) for c in range(1, 10))
            print(json.dumps({'output': str(output), 'exports': results, 'word_tables': len(word.tables), 'slides': len(slides.slides), 'raw_points': 20001}, ensure_ascii=False), flush=True)
        finally:
            await exports.close()
            await snapshots.close()


def main():
    """供独立Report镜像运行，不安装或修改共享VIS环境。"""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--web-root', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--stress', action='store_true')
    parser.add_argument('--with-viewer', action='store_true')
    args = parser.parse_args()
    asyncio.run(scenario(args.web_root, args.output, args.stress, args.with_viewer))


if __name__ == '__main__':
    main()
