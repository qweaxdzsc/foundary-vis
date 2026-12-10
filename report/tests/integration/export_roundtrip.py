"""真实导出运行验证：明确生成样例、真实快照/SQLite/Chromium和Office文件。"""
import argparse
import asyncio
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


class SampleProducer:
    """仅替换上游服务边界，所有内容标为生成样例，不能当真实科学结论。"""

    async def collect(self, actor, credentials, payload, checkpoint):
        """返回完整的曲线和表格，所有格式使用同一成功快照。"""
        if payload['kind'] == 'metric-curve':
            data = {'kind': 'metric-curve', 'series': [{'key': 'generated/train-loss', 'unit': '1', 'points': [{'step': index // 2, 'timestamp': 1700000000000 + index, 'value': 1 / (1 + index / 100)} for index in range(20001)]}]}
        else:
            data = {'kind': 'table', 'columns': ['生成样例编号', '数值', '单位'], 'rows': [[f'case-{index:03}', index / 10, 'm/s'] for index in range(27)]}
        return data, {'run_id': 'generated-export-sample', 'provider': 'explicit-test-producer', 'status': 'succeeded'}


async def scenario(web_root, output):
    """调用正式公开门面，生成五种文件并读回Office结构和ZIP原始数据。"""
    output.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='report-export-data-') as temporary:
        root = Path(temporary)
        settings = Settings(data_root=root, control_url='https://unused.invalid/api/v1', public_origin='https://unused.invalid', web_root=web_root)
        database, blobs = Database(root), BlobStore(root, settings.max_snapshot_bytes)
        reports = ReportService(database, settings.max_document_bytes)
        snapshots = SnapshotService(database, blobs, reports, SampleProducer())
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
            for format in ['html', 'pdf', 'zip', 'docx', 'pptx']:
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
            with zipfile.ZipFile(output / 'report.zip') as archive:
                names = [name for name in archive.namelist() if name.endswith('.csv')]
                assert len(names) == 1 and len(archive.read(names[0]).decode('utf-8-sig').splitlines()) == 20002
            from docx import Document as Word
            from pptx import Presentation
            word, slides = Word(output / 'report.docx'), Presentation(output / 'report.pptx')
            assert any(len(table.rows) == 28 for table in word.tables)
            assert sum(len(shape.table.rows) - 1 for slide in slides.slides for shape in slide.shapes if shape.has_table) == 27
            print(json.dumps({'output': str(output), 'exports': results, 'word_tables': len(word.tables), 'slides': len(slides.slides), 'raw_points': 20001}, ensure_ascii=False), flush=True)
        finally:
            await exports.close()
            await snapshots.close()


def main():
    """供独立Report镜像运行，不安装或修改共享VIS环境。"""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--web-root', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    asyncio.run(scenario(args.web_root, args.output))


if __name__ == '__main__':
    main()
