"""用户选择证据后由宿主Agent起草；每个数字必须精确对应冻结证据。"""
import hashlib
import json
import math
import re

from ...infrastructure.errors import ReportError


class DraftingService:
    """报告只提供证据与验证，模型及费用行为仍由Studio既有Agent负责。"""

    def __init__(self, reports, snapshots):
        """不访问模型端点、私有快照表或外部文件系统。"""
        self.reports, self.snapshots = reports, snapshots

    def evidence(self, actor, report_id, identities):
        """只包含用户主动选择且当前报告引用的证据，不自动发送全部任务内容。"""
        report = self.reports.read(actor, report_id)
        if len(identities) > 50:
            raise ReportError('evidence_limit', '一次起草最多选择50份证据')
        entries, sources = [], []
        def entry(snapshot, pointer, label, value, unit=None):
            """引用身份与不可变快照、字段路径绑定，禁止模型指定任意URL。"""
            if isinstance(value, float) and not math.isfinite(value):
                return
            identity = 'ev_' + hashlib.sha256((snapshot['id'] + '\0' + pointer).encode()).hexdigest()[:24]
            entries.append({'id': identity, 'snapshot_id': snapshot['id'], 'pointer': pointer, 'label': label, 'value': value, 'unit': unit, 'provenance': snapshot['provenance']})
        for identity in sorted(set(identities)):
            snapshot = self.snapshots.read(actor, report_id, identity)
            data = snapshot['data']
            sources.append({'snapshot_id': identity, 'kind': snapshot['kind'], 'provenance': snapshot['provenance']})
            for index, metric in enumerate(data.get('metrics', [])):
                if metric.get('value') is not None:
                    entry(snapshot, f'/data/metrics/{index}/value', metric.get('key', ''), metric['value'], metric.get('unit'))
            for index, series in enumerate(data.get('series', [])):
                points = [(offset, point) for offset, point in enumerate(series.get('points', [])) if isinstance(point.get('value'), (int, float)) and math.isfinite(point['value'])]
                if points:
                    selected = {points[0][0], points[-1][0], min(points, key=lambda item: item[1]['value'])[0], max(points, key=lambda item: item[1]['value'])[0]}
                    for offset in sorted(selected):
                        point = series['points'][offset]
                        entry(snapshot, f'/data/series/{index}/points/{offset}/value', f"{series['key']} · step={point['step']}", point['value'], series.get('unit'))
            for key, value in data.get('run', {}).items():
                if key in {'id', 'status', 'submitted_at', 'duration_seconds'} and isinstance(value, (str, int, float)):
                    entry(snapshot, '/data/run/' + key, key, value)
            for file in data.get('files', []):
                if file.get('media_type', '').startswith('image/'):
                    entry(snapshot, '/data/files/' + str(data['files'].index(file)), '图像证据', file['name'])
        if len(entries) > 2000:
            raise ReportError('evidence_limit', '所选证据字段过多，请减少选择')
        payload = {'protocol': 1, 'report_id': report_id, 'revision': report['revision'], 'sources': sources, 'entries': entries}
        payload['digest'] = hashlib.sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
        return payload

    def validate(self, actor, report_id, identities, digest, blocks):
        """不接受模型自报的引用值；每次重建证据并逐段核对数字与单位。"""
        actor.require_edit()
        evidence = self.evidence(actor, report_id, identities)
        if evidence['digest'] != digest:
            raise ReportError('evidence_changed', '报告或证据选择已改变，请重新起草', 409)
        index = {entry['id']: entry for entry in evidence['entries']}
        if not blocks or len(blocks) > 100:
            raise ReportError('invalid_suggestion', '起草建议需要1–100段内容')
        accepted = []
        for block in blocks:
            if set(block) - {'type', 'parts'} or block.get('type') not in {'heading', 'text', 'conclusion'} or not isinstance(block.get('parts'), list):
                raise ReportError('invalid_suggestion', '建议含不允许的元素或字段')
            parts = []
            for part in block['parts']:
                if not isinstance(part, dict) or set(part) - {'text', 'value', 'unit', 'evidence_id'}:
                    raise ReportError('invalid_suggestion', '建议片段字段无效')
                if 'value' in part:
                    reference = index.get(part.get('evidence_id'))
                    value = part['value']
                    # bool不是科学数值，浮点值只接受精确输入，不作自动近似匹配。
                    if not reference or isinstance(value, bool) or value != reference['value'] or part.get('unit') != reference.get('unit'):
                        raise ReportError('unverified_claim', '建议中的数值、单位或来源与证据不一致', 422)
                    if 'text' in part:
                        raise ReportError('invalid_suggestion', '有证据的数值片段不能附加未验证正文')
                    parts.append({'value': value, 'unit': reference.get('unit'), 'evidence_id': reference['id'], 'snapshot_id': reference['snapshot_id'], 'pointer': reference['pointer']})
                else:
                    text = part.get('text')
                    if not isinstance(text, str) or len(text) > 10000 or re.search(r'[0-9]|<[^>]+>|https?://|data:', text, re.I) or any(ord(char) < 32 and char not in '\n\t' for char in text):
                        raise ReportError('unverified_claim', '正文中的数字必须使用带来源的数值片段，不能包含HTML或外部链接', 422)
                    if 'evidence_id' in part or 'unit' in part:
                        raise ReportError('invalid_suggestion', '引用必须附在明确的证据值上')
                    parts.append({'text': text})
            accepted.append({'type': block['type'], 'parts': parts})
        return {'protocol': 1, 'digest': digest, 'blocks': accepted, 'evidence': evidence}
