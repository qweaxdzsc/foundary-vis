"""以完整提交清单固化科学内容，操作检查点不保存登录凭据。"""
import asyncio
from datetime import datetime, timedelta, timezone
import hashlib
import json
from uuid import uuid4

from ...adapters.control import Actor
from ...infrastructure.errors import ReportError
from ...infrastructure.redaction import RULE_VERSION, redact


def timestamp():
    """记录UTC观测时刻，区分操作开始和完成。"""
    return datetime.now(timezone.utc).isoformat()


def canonical(value) -> bytes:
    """稳定序列化且拒绝非有限数值，不把NaN作为合法JSON写盘。"""
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()


class Checkpoint:
    """把分页内容逐页存不可变文件，数据库只存进度和引用。"""

    def __init__(self, service, operation_id):
        """检查点作用域由已鉴权操作固定。"""
        self.service = service
        self.operation_id = operation_id

    def load(self, key):
        """恢复页清单，无Cookie或上游授权能力。"""
        with self.service.database.connect() as connection:
            row = connection.execute('SELECT value FROM snapshot_checkpoints WHERE operation_id=? AND key=?', (self.operation_id, key)).fetchone()
        if not row:
            return None
        state = json.loads(row['value'])
        state['pages'] = [json.loads(self.service.blobs.read(identity)) for identity in state.pop('page_blobs', [])]
        return state

    def save(self, key, state, *, progress):
        """相同已存页复用摘要，页数据不反复增长数据库事务。"""
        page_blobs = [self.service.blobs.put(canonical(page))['sha256'] for page in state.get('pages', [])]
        metadata = {field: value for field, value in state.items() if field != 'pages'}
        metadata['page_blobs'] = page_blobs
        with self.service.database.connect(write=True) as connection:
            connection.execute('INSERT INTO snapshot_checkpoints(operation_id,key,value) VALUES(?,?,?) ON CONFLICT(operation_id,key) DO UPDATE SET value=excluded.value', (self.operation_id, key, canonical(metadata).decode()))
            connection.execute('UPDATE snapshot_operations SET progress=?,updated_at=? WHERE id=?', (canonical(progress).decode(), timestamp(), self.operation_id))


class SnapshotService:
    """只交付完整快照；调用目录公开能力取数，报告只保存引用。"""

    def __init__(self, database, blobs, reports, producer):
        """快照独占自己的表，报告通过公开绑定方法参与同一事务。"""
        self.database, self.blobs, self.reports, self.producer = database, blobs, reports, producer
        self.tasks = {}
        self.slots = asyncio.Semaphore(2)
        database.migrate('snapshots', 1, [
            'CREATE TABLE snapshots (id TEXT PRIMARY KEY, project_id TEXT NOT NULL, task_id TEXT NOT NULL, kind TEXT NOT NULL, provenance TEXT NOT NULL, payload_hash TEXT NOT NULL, created_at TEXT NOT NULL)',
            'CREATE INDEX snapshots_scope ON snapshots(project_id,task_id)',
            'CREATE TABLE snapshot_refs (report_id TEXT NOT NULL, snapshot_id TEXT NOT NULL REFERENCES snapshots(id), purpose TEXT NOT NULL, expires_at TEXT, PRIMARY KEY(report_id,snapshot_id,purpose))',
            'CREATE TABLE snapshot_operations (id TEXT PRIMARY KEY, project_id TEXT NOT NULL, task_id TEXT NOT NULL, report_id TEXT NOT NULL, request_id TEXT NOT NULL, fingerprint TEXT NOT NULL, payload TEXT NOT NULL, status TEXT NOT NULL, result TEXT, progress TEXT NOT NULL, error_code TEXT, created_at TEXT NOT NULL, updated_at TEXT NOT NULL, UNIQUE(project_id,task_id,report_id,request_id))',
            'CREATE TABLE snapshot_checkpoints (operation_id TEXT NOT NULL REFERENCES snapshot_operations(id), key TEXT NOT NULL, value TEXT NOT NULL, PRIMARY KEY(operation_id,key))',
        ])
        # 崩溃恢复不重放隐含凭据，也不把中间态升级为成功。
        with database.connect(write=True) as connection:
            connection.execute("UPDATE snapshot_operations SET status='interrupted',error_code='process_interrupted',updated_at=? WHERE status IN ('queued','running')", (timestamp(),))

    async def close(self):
        """停止时取消在途工作，任务会在异常边界写入可恢复状态。"""
        tasks = list(self.tasks.values())
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)

    def bind_document(self, connection, actor: Actor, report_id: str, identities: set[str]):
        """公开的跨模块事务操作，只读写快照模块自己的表。"""
        for identity in identities:
            row = connection.execute('SELECT id FROM snapshots WHERE id=? AND project_id=? AND task_id=?', (identity, actor.project_id, actor.task_id)).fetchone()
            if not row:
                raise ReportError('snapshot_not_in_task', '草稿引用的快照不属于当前任务或尚未完成', 403)
        expiry = (datetime.now(timezone.utc) + timedelta(days=30)).isoformat()
        old = {row['snapshot_id'] for row in connection.execute("SELECT snapshot_id FROM snapshot_refs WHERE report_id=? AND purpose='draft'", (report_id,))}
        for identity in old - identities:
            connection.execute("INSERT INTO snapshot_refs VALUES(?,?,'history',?) ON CONFLICT(report_id,snapshot_id,purpose) DO UPDATE SET expires_at=excluded.expires_at", (report_id, identity, expiry))
        connection.execute("DELETE FROM snapshot_refs WHERE report_id=? AND purpose='draft'", (report_id,))
        for identity in identities:
            connection.execute("INSERT INTO snapshot_refs VALUES(?,?,'draft',NULL)", (report_id, identity))
            connection.execute("DELETE FROM snapshot_refs WHERE report_id=? AND snapshot_id=? AND purpose='pending'", (report_id, identity))

    def read(self, actor, report_id, identity):
        """下载前既验证任务，也验证报告对快照的实际引用。"""
        self.reports.read(actor, report_id)
        with self.database.connect() as connection:
            row = connection.execute('SELECT s.* FROM snapshots s WHERE s.id=? AND s.project_id=? AND s.task_id=? AND EXISTS(SELECT 1 FROM snapshot_refs r WHERE r.snapshot_id=s.id AND r.report_id=? AND (r.expires_at IS NULL OR r.expires_at>?))', (identity, actor.project_id, actor.task_id, report_id, timestamp())).fetchone()
        if not row:
            raise ReportError('snapshot_not_found', '报告未引用该快照或快照不存在', 404)
        result = dict(row)
        result['provenance'] = json.loads(result['provenance'])
        result['data'] = json.loads(self.blobs.read(result.pop('payload_hash')))
        return result

    def file(self, actor, report_id, identity, name):
        """只允许成功清单的文件名，不能通过裸摘要下载。"""
        snapshot = self.read(actor, report_id, identity)
        selected = next((file for file in snapshot['data'].get('files', []) if file['name'] == name), None)
        if not selected:
            raise ReportError('snapshot_file_not_found', '快照不包含该文件', 404)
        return selected, self.blobs.read(selected['sha256'])

    def operation(self, actor, report_id, identity):
        """操作查询和续取同样受任务及报告权限控制。"""
        self.reports.read(actor, report_id)
        with self.database.connect() as connection:
            row = connection.execute('SELECT * FROM snapshot_operations WHERE id=? AND project_id=? AND task_id=? AND report_id=?', (identity, actor.project_id, actor.task_id, report_id)).fetchone()
        if not row:
            raise ReportError('operation_not_found', '固化操作不存在', 404)
        return {'id': row['id'], 'status': row['status'], 'snapshot_id': row['result'], 'progress': json.loads(row['progress']), 'error_code': row['error_code'], 'created_at': row['created_at'], 'updated_at': row['updated_at']}

    async def create(self, actor, credentials, report_id, request_id, payload):
        """申请幂等固化操作，凭据只进入异步闭包而不落盘。"""
        actor.require_edit()
        self.reports.read(actor, report_id)
        if credentials and credentials.grant:
            payload = {**payload, '_delegated_owner': [actor.workspace_id, actor.user_id, credentials.grant.operation_id]}
        encoded = canonical(payload)
        fingerprint = hashlib.sha256(encoded).hexdigest()
        with self.database.connect(write=True) as connection:
            old = connection.execute('SELECT id,fingerprint FROM snapshot_operations WHERE project_id=? AND task_id=? AND report_id=? AND request_id=?', (actor.project_id, actor.task_id, report_id, request_id)).fetchone()
            if old:
                if old['fingerprint'] != fingerprint:
                    raise ReportError('request_id_reused', '请求身份已用于不同的固化意图', 409)
                identity = old['id']
            else:
                identity, now = 'op_' + uuid4().hex, timestamp()
                connection.execute('INSERT INTO snapshot_operations(id,project_id,task_id,report_id,request_id,fingerprint,payload,status,result,progress,error_code,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)', (identity, actor.project_id, actor.task_id, report_id, request_id, fingerprint, encoded.decode(), 'queued', None, '{}', None, now, now))
        if not old:
            self._start(actor, credentials, report_id, identity)
        return self.operation(actor, report_id, identity)

    def _start(self, actor, credentials, report_id, identity):
        """装配有界操作生命周期，不把异步Task当持久化状态。"""
        task = asyncio.create_task(self._run(actor, credentials, report_id, identity))
        self.tasks[identity] = task
        task.add_done_callback(lambda finished: self.tasks.pop(identity, None))

    async def resume(self, actor, credentials, report_id, identity):
        """明确用户续取后才使用新凭据，不自动恢复旧登录。"""
        actor.require_edit()
        operation = self.operation(actor, report_id, identity)
        with self.database.connect() as connection:
            stored = connection.execute('SELECT payload FROM snapshot_operations WHERE id=?', (identity,)).fetchone()
        owner = json.loads(stored['payload']).get('_delegated_owner')
        if owner != ([actor.workspace_id, actor.user_id, credentials.grant.operation_id] if credentials and credentials.grant else None):
            raise ReportError('operation_owner_mismatch', '只能由原委托主体续取', 403)
        if operation['status'] not in {'needs_login', 'interrupted', 'failed'}:
            raise ReportError('operation_not_resumable', '当前操作不能续取', 409)
        if identity in self.tasks:
            raise ReportError('operation_running', '操作仍在进行', 409)
        self._start(actor, credentials, report_id, identity)
        return self.operation(actor, report_id, identity)

    async def cancel(self, actor, report_id, identity):
        """取消只影响此操作，成功快照不可被取消删除。"""
        actor.require_edit()
        operation = self.operation(actor, report_id, identity)
        task = self.tasks.get(identity)
        if task:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
            self._status(identity, 'canceled', 'user_canceled')
        elif operation['status'] not in {'succeeded', 'canceled'}:
            self._status(identity, 'canceled', 'user_canceled')
        return self.operation(actor, report_id, identity)

    def _status(self, identity, status, error=None):
        """终态修改只写稳定错误码，底层异常不落日志或数据库。"""
        with self.database.connect(write=True) as connection:
            connection.execute('UPDATE snapshot_operations SET status=?,error_code=?,updated_at=? WHERE id=? AND status!=?', (status, error, timestamp(), identity, 'succeeded'))

    async def _run(self, actor, credentials, report_id, identity):
        """限制同时完整取数数量，排队取消也必须写入可恢复终态。"""
        try:
            async with self.slots:
                await self._collect(actor, credentials, report_id, identity)
        except asyncio.CancelledError:
            self._status(identity, 'interrupted', 'operation_interrupted')

    async def _collect(self, actor, credentials, report_id, identity):
        """完整收集、脱敏和文件提交后，在单事务中发布快照清单。"""
        self._status(identity, 'running')
        try:
            with self.database.connect() as connection:
                row = connection.execute('SELECT payload,created_at FROM snapshot_operations WHERE id=?', (identity,)).fetchone()
            payload = json.loads(row['payload'])
            payload.pop('_delegated_owner', None)
            if credentials and credentials.grant:
                # R21 以持久化的原始来源复核，不能依赖调用者重新声明任务或换源。
                credentials.grant.resource.update({key: payload[key] for key in ('kind', 'job', 'sources') if key in payload})
            if credentials:
                await credentials.recheck()
            data, provenance = await self.producer.collect(actor, credentials, payload, Checkpoint(self, identity))
            if data.get('kind') == 'scene3d':
                from ...contracts import GeometryScene
                scene = GeometryScene.model_validate(data.get('scene'))
                files = data.get('files', [])
                if len({item['name'] for item in files}) != len(files) or any(item.file not in {file['name'] for file in files} for item in scene.objects):
                    raise ReportError('geometry_manifest_incomplete', '三维表面清单缺少对应的完整文件', 422)
                for item in files:
                    self.blobs.read(item['sha256'])
                data['scene'] = scene.model_dump(by_alias=True, exclude_none=True)
            data = redact(data)
            stored = self.blobs.put(canonical(data))
            if credentials:
                await credentials.recheck()
            snapshot_id, now = 'snp_' + uuid4().hex, timestamp()
            provenance = redact({**provenance, 'started_at': row['created_at'], 'captured_at': now, 'redaction_version': RULE_VERSION})
            with self.database.connect(write=True) as connection:
                connection.execute('INSERT INTO snapshots VALUES(?,?,?,?,?,?,?)', (snapshot_id, actor.project_id, actor.task_id, payload['kind'], canonical(provenance).decode(), stored['sha256'], now))
                expiry = (datetime.now(timezone.utc) + timedelta(days=30)).isoformat()
                connection.execute("INSERT INTO snapshot_refs VALUES(?,?,'pending',?)", (report_id, snapshot_id, expiry))
                # 缺输入是固定作业的可核实事实，通知编辑器刷新时保留已有内容。
                if provenance.get('missing_input'):
                    connection.execute('UPDATE snapshot_operations SET progress=? WHERE id=?',
                                       (canonical({'missing_input': provenance['missing_input']}).decode(), identity))
                connection.execute("UPDATE snapshot_operations SET status='succeeded',result=?,updated_at=?,error_code=NULL WHERE id=?", (snapshot_id, now, identity))
        except asyncio.CancelledError:
            self._status(identity, 'interrupted', 'operation_interrupted')
        except ReportError as error:
            self._status(identity, 'needs_login' if error.status == 401 else 'failed', error.code)
        except Exception:
            self._status(identity, 'failed', 'snapshot_failed')

    def pin_document(self, connection, actor, report_id, identities, purpose):
        """发布与导出通过公开门面永久或限时保留证据，不访问私有表。"""
        for identity in identities:
            row = connection.execute('SELECT id FROM snapshots WHERE id=? AND project_id=? AND task_id=?', (identity, actor.project_id, actor.task_id)).fetchone()
            if not row:
                raise ReportError('snapshot_not_in_task', '固定文档引用的快照不属于此任务', 403)
            expiry = (datetime.now(timezone.utc) + timedelta(days=30)).isoformat() if purpose.startswith('export:') else None
            connection.execute('INSERT INTO snapshot_refs VALUES(?,?,?,?) ON CONFLICT(report_id,snapshot_id,purpose) DO NOTHING', (report_id, identity, purpose, expiry))

    def upload(self, actor, report_id, content, kind, *, credentials=None):
        """用户媒体也生成不可变快照，只有实际探测和完整落盘后才成功。"""
        from ...infrastructure.media import clean_image, probe_video
        actor.require_edit()
        self.reports.read(actor, report_id)
        if kind == 'image':
            data = clean_image(content)
            payload = {'kind': 'image', 'files': [{'name': 'upload.png', 'media_type': 'image/png', **self.blobs.put(data)}]}
        elif kind == 'video':
            details, cover = probe_video(content, self.blobs.pending)
            suffix = '.webm' if details['media_type'] == 'video/webm' else '.mp4'
            payload = {'kind': 'video', 'metadata': details, 'poster': 'poster.png', 'files': [{'name': 'video' + suffix, 'media_type': details['media_type'], **self.blobs.put(content)}, {'name': 'poster.png', 'media_type': 'image/png', **self.blobs.put(cover)}]}
        else:
            raise ReportError('invalid_media_kind', '上传只支持图片或视频')
        stored = self.blobs.put(canonical(payload))
        if credentials and credentials.grant:
            asyncio.run(credentials.recheck())
        identity, now = 'snp_' + uuid4().hex, timestamp()
        provenance = {'provider': 'upload', 'created_by': actor.user_id, 'captured_at': now, 'redaction_version': RULE_VERSION}
        with self.database.connect(write=True) as connection:
            connection.execute('INSERT INTO snapshots VALUES(?,?,?,?,?,?,?)', (identity, actor.project_id, actor.task_id, kind, canonical(provenance).decode(), stored['sha256'], now))
            connection.execute("INSERT INTO snapshot_refs VALUES(?,?,'pending',?)", (report_id, identity, (datetime.now(timezone.utc) + timedelta(days=30)).isoformat()))
        return {'snapshot_id': identity, 'kind': kind}

    def purge(self, report_ids, cutoff):
        """释放超期报告及撤销宽限引用，只有无引用且足够旧的快照才删除。"""
        with self.database.connect(write=True) as connection:
            for report_id in report_ids:
                connection.execute('DELETE FROM snapshot_checkpoints WHERE operation_id IN (SELECT id FROM snapshot_operations WHERE report_id=?)', (report_id,))
                connection.execute('DELETE FROM snapshot_operations WHERE report_id=?', (report_id,))
                connection.execute('DELETE FROM snapshot_refs WHERE report_id=?', (report_id,))
            connection.execute('DELETE FROM snapshot_refs WHERE expires_at IS NOT NULL AND expires_at<?', (timestamp(),))
            connection.execute("DELETE FROM snapshot_checkpoints WHERE operation_id IN (SELECT id FROM snapshot_operations WHERE updated_at<? AND status NOT IN ('queued','running'))", (cutoff,))
            connection.execute("DELETE FROM snapshot_operations WHERE updated_at<? AND status NOT IN ('queued','running')", (cutoff,))
            count = connection.execute('DELETE FROM snapshots WHERE created_at<? AND NOT EXISTS(SELECT 1 FROM snapshot_refs r WHERE r.snapshot_id=snapshots.id)', (cutoff,)).rowcount
        return count

    def retained_blobs(self):
        """向清理器提供本模块仍需的完整文件集合，不暴露数据库结构。"""
        with self.database.connect() as connection:
            payloads = [row['payload_hash'] for row in connection.execute('SELECT payload_hash FROM snapshots')]
            checkpoints = [json.loads(row['value']) for row in connection.execute('SELECT value FROM snapshot_checkpoints')]
        result = set(payloads)
        for identity in payloads:
            data = json.loads(self.blobs.read(identity))
            result.update(file['sha256'] for file in data.get('files', []))
        for checkpoint in checkpoints:
            result.update(checkpoint.get('page_blobs', []))
        return result
