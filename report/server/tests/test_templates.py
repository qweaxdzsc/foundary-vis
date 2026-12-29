"""结构模板不能把其他任务的快照、作业身份和科学正文带入目标任务。"""
from dataclasses import replace
import json
import pytest
from ai4e_report.adapters.control import Actor
from ai4e_report.contracts import Document, Element, Job, SourceRef
from ai4e_report.infrastructure.errors import ReportError
from ai4e_report.infrastructure.persistence import Database
from ai4e_report.modules.reports import ReportService
from ai4e_report.modules.templates import TemplateService
from ai4e_report.modules.templates.application import blueprint


def test_template_strips_evidence_and_rebinds_new_task(settings):
    """A任务模板在B任务应用只保留布局和逻辑条件，任何旧ID都消失。"""
    database = Database(settings.data_root)
    reports = ReportService(database, settings.max_document_bytes)
    templates = TemplateService(database, reports)
    actor = Actor('creator', 'project-a', 'task-a', True, False, 'workspace')
    original = Document(jobs=[Job(key='job-private-a', version_id='version-private-a', run_id='run-private-a', revision=1)], elements=[Element(id='e', type='metric-curve', jobs=['job-private-a'], sources=[SourceRef(kind='metric', call_path='Train', key='loss')], settings={'title': '损失曲线', 'operation_id': 'secret-operation', 'content': {'type': 'text', 'text': '私有科学结论'}})])
    report = reports.create(actor, 'A报告', original, 'a')
    template = templates.save(actor, '训练模板', report['id'], 1)
    assert 'private-a' not in json.dumps(template['blueprint'])
    assert 'secret-operation' not in json.dumps(template['blueprint'])
    assert '私有科学结论' not in json.dumps(template['blueprint'], ensure_ascii=False)
    target = replace(actor, project_id='project-b', task_id='task-b', user_id='member')
    applied = templates.apply(target, template['id'], [Job(key='new-job-b', version_id='version-b', run_id='run-b', revision=2)])
    assert applied.elements[0].jobs == ['new-job-b']
    assert applied.elements[0].snapshots == {}
    assert applied.elements[0].sources[0].key == 'loss'
    with pytest.raises(ReportError, match='template_edit_denied'):
        templates.delete(target, template['id'], 1)
    with pytest.raises(ReportError, match='template_not_found'):
        templates.read(replace(target, workspace_id='other-team'), template['id'])
    assert templates.delete(replace(target, platform_admin=True), template['id'], 1)['deleted']


def test_blueprint_never_copies_snapshot_or_fixed_visualization_id():
    """固定可视化不能作为跨任务的逻辑选择器复用。"""
    value = blueprint(Document(elements=[Element(id='old', type='visualization', sources=[SourceRef(kind='visualization', visualization_id='private-vis', revision=3)], snapshots={'old': 'private-snapshot'})]))
    assert 'private' not in json.dumps(value)


def test_chart_template_rebinds_without_old_snapshot_or_viewport():
    """图表模板保留表现和数据映射，清除原任务的快照和框选范围。"""
    style = {'binding': 'table', 'preset': 'area', 'columnX': 0, 'columnsY': [1, 2],
             'option': {'series': [{'lineStyle': {'type': 'dashed'}}]}}
    chart = Element(id='c', type='echarts', snapshots={'old': 'snapshot-a'},
                    settings={**style, 'extent': [33, 78], 'operation_ids': {'old': 'op-a'}})
    saved = blueprint(Document(elements=[chart]))['elements'][0]
    assert saved['settings'] == style
    assert 'snapshots' not in saved
