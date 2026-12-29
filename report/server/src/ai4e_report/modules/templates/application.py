"""团队模板保存结构和逻辑选择器，应用时由目标任务重新取得数据。"""
from __future__ import annotations
from datetime import datetime, timezone
import json
from uuid import uuid4

from ...contracts import Document, Job
from ...infrastructure.errors import ReportError

SETTINGS = {'title', 'smooth', 'y', 'zoom', 'loop', 'muted', 'only_different', 'only_diff', 'reference', 'directions'}


def blueprint(document: Document):
    """采用允许字段构造模板，剥离快照、操作、作业身份及自由正文中的旧证据。"""
    slots = {job.key: index for index, job in enumerate(document.jobs[:5])}
    elements = []
    for element in document.elements:
        settings = {key: value for key, value in element.settings.items() if key in SETTINGS}
        if element.type == 'echarts':
            # 不保存快照、作业名称或旧报告的观察范围。
            settings.update({k: v for k, v in element.settings.items() if k in {
                'preset', 'binding', 'legend', 'grid', 'colors', 'weight', 'option', 'linkZoom', 'columnX', 'columnsY'}})
        if element.type == 'heading':
            settings['content'] = element.settings.get('content')
        sources = [source.model_dump(exclude_none=True) for source in element.sources if source.kind not in {'upload', 'visualization', 'geometry'}]
        for source in sources:
            source.pop('revision', None)
            source['attempt'] = 'latest'
        elements.append({'type': element.type, 'version': element.version, 'layout': element.layout.model_dump(), 'settings': settings, 'slots': [slots[key] for key in element.jobs if key in slots], 'sources': sources})
    return {'schema': 1, 'slots': min(5, len(document.jobs)), 'elements': elements}


class TemplateService:
    """拥有模板表，团队范围取自已核验项目，不相信浏览器团队ID。"""

    def __init__(self, database, reports):
        """模板使用单独修订，已有报告不因模板修改改变。"""
        self.database, self.reports = database, reports
        database.migrate('templates', 1, ['CREATE TABLE report_templates (id TEXT PRIMARY KEY, workspace_id TEXT NOT NULL, name TEXT NOT NULL, blueprint TEXT NOT NULL, revision INTEGER NOT NULL, created_by TEXT NOT NULL, updated_at TEXT NOT NULL, deleted_at TEXT)'])

    def scope(self, actor):
        """没有团队身份时拒绝猜测共享范围。"""
        if not actor.workspace_id:
            raise ReportError('workspace_identity_missing', '控制服务尚未返回可验证的团队身份', 409)
        return actor.workspace_id

    def list(self, actor):
        """任务可见成员可以读取所属团队的结构模板。"""
        workspace = self.scope(actor)
        with self.database.connect() as connection:
            rows = connection.execute('SELECT id,name,revision,created_by,updated_at FROM report_templates WHERE workspace_id=? AND deleted_at IS NULL ORDER BY updated_at DESC', (workspace,)).fetchall()
        return [{**dict(row), 'can_edit': actor.can_edit and not actor.archived and (row['created_by'] == actor.user_id or actor.platform_admin)} for row in rows]

    def read(self, actor, identity):
        """模板身份始终连同团队范围查询，跨团队不可读取。"""
        with self.database.connect() as connection:
            row = connection.execute('SELECT * FROM report_templates WHERE id=? AND workspace_id=? AND deleted_at IS NULL', (identity, self.scope(actor))).fetchone()
        if not row:
            raise ReportError('template_not_found', '模板不存在', 404)
        return {**dict(row), 'blueprint': json.loads(row['blueprint'])}

    def save(self, actor, name, report_id, revision, *, identity=None, expected=None):
        """创建者或平台管理员可以更新，任务编辑权限不能修改别人的模板。"""
        actor.require_edit()
        workspace = self.scope(actor)
        name = name.strip()
        if not name or len(name) > 200:
            raise ReportError('invalid_template_name', '模板名称需为1–200个字符')
        report = self.reports.read(actor, report_id)
        if report['revision'] != revision:
            raise ReportError('revision_conflict', '报告已变化，请保存后重新创建模板', 409)
        content = blueprint(Document.model_validate(report['document']))
        current = self.read(actor, identity) if identity else None
        if current and current['created_by'] != actor.user_id and not actor.platform_admin:
            raise ReportError('template_edit_denied', '只有模板创建者或管理员可以修改', 403)
        identity = identity or 'tpl_' + uuid4().hex
        now = datetime.now(timezone.utc).isoformat()
        with self.database.connect(write=True) as connection:
            if current:
                changed = connection.execute('UPDATE report_templates SET name=?,blueprint=?,revision=revision+1,updated_at=? WHERE id=? AND revision=?', (name, json.dumps(content, ensure_ascii=False), now, identity, expected)).rowcount
                if not changed:
                    raise ReportError('revision_conflict', '模板已被修改，请重新读取', 409)
            else:
                connection.execute('INSERT INTO report_templates VALUES(?,?,?,?,?,?,?,?)', (identity, workspace, name, json.dumps(content, ensure_ascii=False), 1, actor.user_id, now, None))
        return self.read(actor, identity)

    def delete(self, actor, identity, revision):
        """删除模板不影响已经应用到报告的独立文档。"""
        actor.require_edit()
        value = self.read(actor, identity)
        if value['created_by'] != actor.user_id and not actor.platform_admin:
            raise ReportError('template_edit_denied', '只有模板创建者或管理员可以删除', 403)
        with self.database.connect(write=True) as connection:
            changed = connection.execute('UPDATE report_templates SET deleted_at=?,revision=revision+1 WHERE id=? AND revision=?', (datetime.now(timezone.utc).isoformat(), identity, revision)).rowcount
            if not changed:
                raise ReportError('revision_conflict', '模板修订已变化', 409)
        return {'deleted': True}

    def apply(self, actor, identity, jobs: list[Job]):
        """只绑定当前任务的目标作业；科学素材由正常固化链路重新读取。"""
        actor.require_edit()
        value = self.read(actor, identity)['blueprint']
        if len(jobs) < value['slots']:
            raise ReportError('template_jobs_required', f"此模板需要至少{value['slots']}个目标作业")
        elements = []
        for item in value['elements']:
            selected = [jobs[index].key for index in item['slots'] if index < len(jobs)]
            elements.append({'id': 'el_' + uuid4().hex, 'type': item['type'], 'version': item['version'], 'layout': item['layout'], 'settings': {**item['settings'], 'template_pending': bool(selected), 'template_missing_source': item['type'] in {'upload-image', 'upload-video', 'visualization', 'scene3d'} and not item['sources']}, 'jobs': selected, 'sources': item['sources'], 'snapshots': {}})
        return Document(jobs=jobs, current_job=jobs[0].key if jobs else None, elements=elements)
