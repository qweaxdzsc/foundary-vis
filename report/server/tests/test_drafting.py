"""科学建议中的每个数字和单位都必须逐值对应用户选择的固定证据。"""
from dataclasses import replace
import pytest
from ai4e_report.adapters.control import Actor
from ai4e_report.infrastructure.errors import ReportError
from ai4e_report.modules.drafting import DraftingService


class Reports:
    """只模拟已鉴权文档读取，证据算法不依赖SQL。"""
    def read(self, actor, identity):
        """固定修订用于校验建议是否过期。"""
        return {'revision': 3}


class Snapshots:
    """科学数值样例显式固定，不用模型返回值充当证据。"""
    def read(self, actor, report, identity):
        """只提供一项用户选择的实际可见证据。"""
        if identity != 's1':
            raise ReportError('snapshot_not_found', '没有此证据', 404)
        return {'id': 's1', 'kind': 'key-metrics', 'provenance': {'run_id': 'run1'}, 'data': {'metrics': [{'key': 'error', 'value': .125, 'unit': 'm'}]}}


def test_exact_claim_and_unit_are_checked():
    """合法值保留来源；编造数字、错误单位、HTML和无引用数字全部拒绝。"""
    service = DraftingService(Reports(), Snapshots())
    actor = Actor('u', 'p', 't', True, False)
    evidence = service.evidence(actor, 'r', ['s1'])
    reference = evidence['entries'][0]['id']
    valid = [{'type': 'conclusion', 'parts': [{'text': '误差为'}, {'value': .125, 'unit': 'm', 'evidence_id': reference}]}]
    assert service.validate(actor, 'r', ['s1'], evidence['digest'], valid)['blocks'][0]['parts'][1]['snapshot_id'] == 's1'
    for parts in [[{'text': '误差为0.125'}], [{'text': '<img src=x onerror=alert(1)>'}], [{'value': .126, 'unit': 'm', 'evidence_id': reference}], [{'value': .125, 'unit': 's', 'evidence_id': reference}], [{'value': .125, 'unit': 'm', 'evidence_id': 'foreign'}]]:
        with pytest.raises(ReportError, match='unverified_claim'):
            service.validate(actor, 'r', ['s1'], evidence['digest'], [{'type': 'text', 'parts': parts}])
    with pytest.raises(ReportError, match='evidence_changed'):
        service.validate(actor, 'r', ['s1'], '0' * 64, valid)
    with pytest.raises(ReportError, match='report_read_only'):
        service.validate(replace(actor, can_edit=False), 'r', ['s1'], evidence['digest'], valid)
