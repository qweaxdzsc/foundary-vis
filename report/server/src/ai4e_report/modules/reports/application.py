"""编排报告创建、保存、复制和软删除，修订更新是原子操作。"""
from datetime import datetime, timedelta, timezone
import json
from uuid import uuid4

from ...adapters.control import Actor
from ...contracts import Document
from ...infrastructure.errors import ReportError
from .repository import Repository


def now_iso() -> str:
    """统一使用带时区的UTC时间，避免跨时区排序错误。"""
    return datetime.now(timezone.utc).isoformat()


def valid_name(value: str) -> str:
    """名称为空时拒绝，不静默改写用户输入。"""
    value = value.strip()
    if not value or len(value) > 200 or any(ord(char) < 32 for char in value):
        raise ReportError('invalid_report_name', '报告名称需为1–200个可见字符')
    return value


class ReportService:
    """报告用例公开入口；快照门面由装配层注入。"""

    def __init__(self, database, max_document_bytes: int):
        """声明持久化边界和文档预算，不跨查快照私有表。"""
        self.repository = Repository(database)
        self.max_document_bytes = max_document_bytes
        self.snapshots = None

    def _document(self, document: Document) -> str:
        """校验序列化后的实际大小，不只依赖请求头。"""
        encoded = document.model_dump_json(by_alias=True)
        if len(encoded.encode()) > self.max_document_bytes:
            raise ReportError('document_too_large', '报告文档超过允许大小', 413)
        return encoded

    def _bind(self, connection, actor, report_id, document):
        """通过快照公开门面校验并绑定文档引用，和保存共享事务。"""
        identities = document.snapshot_ids()
        if self.snapshots:
            self.snapshots.bind_document(connection, actor, report_id, identities)
        elif identities:
            raise ReportError('snapshots_unavailable', '快照服务未就绪', 503)

    def read(self, actor: Actor, identity: str, *, deleted: bool = False) -> dict:
        """读取已鉴权任务中的单份报告。"""
        with self.repository.transaction() as connection:
            return self.repository.find(connection, actor.project_id, actor.task_id, identity, deleted=deleted)

    def list(self, actor: Actor, **query) -> dict:
        """列出当前任务报告，作用域不接受客户端覆盖。"""
        return self.repository.list(actor.project_id, actor.task_id, **query)

    def context(self, actor):
        """返回服务器核验的能力及完整任务筛选项。"""
        return {**self.repository.facets(actor.project_id, actor.task_id), 'capabilities': {'edit': actor.can_edit and not actor.archived, 'export': actor.can_export}}

    def create(self, actor: Actor, name: str, document: Document, request_id: str) -> dict:
        """首次实际修改时幂等创建报告，客户端不在空白进入时调用。"""
        actor.require_edit()
        name, encoded = valid_name(name), self._document(document)
        payload = {'name': name, 'document': json.loads(encoded)}
        with self.repository.transaction(write=True) as connection:
            replay, fingerprint = self.repository.replay(connection, actor.project_id, actor.task_id, 'create', request_id, payload)
            if replay:
                return replay
            identity, timestamp = 'rpt_' + uuid4().hex, now_iso()
            connection.execute('INSERT INTO reports VALUES(?,?,?,?,?,?,?,?,?,?,?)', (identity, actor.project_id, actor.task_id, name, encoded, 1, actor.user_id, actor.user_id, timestamp, timestamp, None))
            self._bind(connection, actor, identity, document)
            self.repository.index_jobs(connection, identity, document.jobs)
            result = self.repository.find(connection, actor.project_id, actor.task_id, identity)
            self.repository.remember(connection, actor.project_id, actor.task_id, 'create', request_id, fingerprint, result)
            return result

    def replay_edit(self, actor, identity, request_id, intent):
        """增量编辑按原始意图幂等重放，不基于新修订重复计算增量。"""
        actor.require_edit()
        with self.repository.transaction() as connection:
            self.repository.find(connection, actor.project_id, actor.task_id, identity)
            return self.repository.replay(connection, actor.project_id, actor.task_id,
                                          'edit:' + identity, request_id, intent)[0]

    def save(self, actor: Actor, identity: str, expected_revision: int, document: Document, request_id: str, *, name: str | None = None, intent: dict | None = None) -> dict:
        """条件修订保存，冲突不会覆盖已提交内容。"""
        actor.require_edit()
        encoded = self._document(document)
        command = ('edit:' if intent is not None else 'save:') + identity
        payload = intent if intent is not None else {'document': json.loads(encoded), 'expected_revision': expected_revision, 'name': name}
        with self.repository.transaction(write=True) as connection:
            replay, fingerprint = self.repository.replay(connection, actor.project_id, actor.task_id, command, request_id, payload)
            if replay:
                return replay
            current = self.repository.find(connection, actor.project_id, actor.task_id, identity)
            if current['revision'] != expected_revision:
                raise ReportError('revision_conflict', '报告已被其他成员修改，请载入最新版或另存副本', 409, current_revision=current['revision'])
            next_name = valid_name(name) if name is not None else current['name']
            self._bind(connection, actor, identity, document)
            connection.execute('UPDATE reports SET name=?,document=?,revision=revision+1,updated_by=?,updated_at=? WHERE id=? AND revision=?', (next_name, encoded, actor.user_id, now_iso(), identity, expected_revision))
            self.repository.index_jobs(connection, identity, document.jobs)
            result = self.repository.find(connection, actor.project_id, actor.task_id, identity)
            if intent and intent.get('candidate'):
                # 保存实际变更的元素编号，候选过期后仍可回放同一回执。
                previous = {el['id']:el for el in current['document']['elements']}
                result['_refreshed'] = [el['id'] for el in result['document']['elements']
                                        if previous.get(el['id']) != el]
            self.repository.remember(connection, actor.project_id, actor.task_id, command, request_id, fingerprint, result)
            return result

    def rename(self, actor, identity, expected_revision, name, request_id):
        """重命名使用保存相同的修订保护，保留原文档。"""
        current = self.read(actor, identity)
        return self.save(actor, identity, expected_revision, Document.model_validate(current['document']), request_id, name=name)

    def duplicate(self, actor, identity, request_id):
        """复制为独立报告，快照文件通过显式引用复用。"""
        current = self.read(actor, identity)
        return self.create(actor, (current['name'][:196] + ' 副本'), Document.model_validate(current['document']), 'duplicate:' + identity + ':' + request_id)

    def deletion(self, actor, identity, expected_revision, request_id, *, restore=False):
        """软删除与恢复均校验修订；超宽限期不恢复已待清理的报告。"""
        actor.require_edit()
        command = ('restore:' if restore else 'delete:') + identity
        with self.repository.transaction(write=True) as connection:
            replay, fingerprint = self.repository.replay(connection, actor.project_id, actor.task_id, command, request_id, {'expected_revision': expected_revision})
            if replay:
                return replay
            current = self.repository.find(connection, actor.project_id, actor.task_id, identity, deleted=True)
            if current['revision'] != expected_revision:
                raise ReportError('revision_conflict', '报告修订已变化', 409, current_revision=current['revision'])
            if restore and current['deleted_at'] and datetime.fromisoformat(current['deleted_at']) < datetime.now(timezone.utc) - timedelta(days=30):
                raise ReportError('restore_expired', '报告已超过30天恢复期限', 410)
            deleted_at = None if restore else current['deleted_at'] or now_iso()
            connection.execute('UPDATE reports SET deleted_at=?,revision=revision+1,updated_by=?,updated_at=? WHERE id=?', (deleted_at, actor.user_id, now_iso(), identity))
            result = self.repository.find(connection, actor.project_id, actor.task_id, identity, deleted=True)
            self.repository.remember(connection, actor.project_id, actor.task_id, command, request_id, fingerprint, result)
            return result

    def check_revision(self, actor, identity, revision):
        """供发布用例核对当前草稿，保持报告表私有。"""
        current = self.read(actor, identity)
        if current['revision'] != revision:
            raise ReportError('revision_conflict', '草稿修订已变化', 409)

    def expired_reports(self, cutoff):
        """清理用例只通过报告公开门面查询超期软删除身份。"""
        with self.repository.transaction() as connection:
            return [row['id'] for row in connection.execute('SELECT id FROM reports WHERE deleted_at IS NOT NULL AND deleted_at<?', (cutoff,))]

    def purge(self, identities):
        """最终移除报告及自身投影；其他模块先清理自己的引用。"""
        with self.repository.transaction(write=True) as connection:
            for identity in identities:
                connection.execute('DELETE FROM report_commands WHERE json_extract(result,\'$.id\')=?', (identity,))
                connection.execute('DELETE FROM reports WHERE id=? AND deleted_at IS NOT NULL', (identity,))
