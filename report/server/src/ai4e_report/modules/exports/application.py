"""固定修订后异步导出；发布版本不可修改并独立保留快照引用。"""
import asyncio
from datetime import datetime, timezone
import hashlib
import json
from uuid import uuid4

from ...adapters.studio import StudioViewer
from ...contracts import Document
from ...infrastructure.errors import ReportError
from .freeze import encoded, freeze, zip_package


class ExportService:
    """仅通过报告和快照公开门面读取内容，拥有自己的发布和导出表。"""

    def __init__(self, database, blobs, reports, snapshots, settings):
        """发布资源和导出文件使用同一个不可变内容仓库。"""
        self.database, self.blobs, self.reports, self.snapshots, self.settings = database, blobs, reports, snapshots, settings
        self.viewer = StudioViewer(
            settings.studio_viewer_origin, replaces_revision=settings.studio_viewer_replaces_revision,
            web_root=settings.web_root,
        ) if settings.studio_viewer_origin else None
        self.tasks, self.slots = {}, asyncio.Semaphore(1)
        database.migrate('exports', 1, [
            'CREATE TABLE publications (id TEXT PRIMARY KEY, report_id TEXT NOT NULL, project_id TEXT NOT NULL, task_id TEXT NOT NULL, number INTEGER NOT NULL, revision INTEGER NOT NULL, name TEXT NOT NULL, package_hash TEXT NOT NULL, html_hash TEXT NOT NULL, created_by TEXT NOT NULL, created_at TEXT NOT NULL, request_id TEXT NOT NULL, UNIQUE(report_id,request_id), UNIQUE(report_id,number))',
            'CREATE TABLE exports (id TEXT PRIMARY KEY, report_id TEXT NOT NULL, project_id TEXT NOT NULL, task_id TEXT NOT NULL, revision INTEGER NOT NULL, format TEXT NOT NULL, status TEXT NOT NULL, package_hash TEXT NOT NULL, html_hash TEXT NOT NULL, result_hash TEXT, error_code TEXT, created_at TEXT NOT NULL, request_id TEXT NOT NULL, UNIQUE(report_id,request_id))',
        ])
        database.migrate('export_attempts',1,[
            'CREATE TABLE export_attempts (export_id TEXT PRIMARY KEY, retry_of TEXT UNIQUE NOT NULL)'])
        with database.connect(write=True) as connection:
            connection.execute("UPDATE exports SET status='interrupted',error_code='process_interrupted' WHERE status IN ('queued','running')")

    async def close(self):
        """关闭时取消任务，保留已固定输入供明确重试使用。"""
        for task in self.tasks.values():
            task.cancel()
        await asyncio.gather(*self.tasks.values(), return_exceptions=True)

    def publications(self, actor, report_id):
        """在线历史始终通过当前任务权限读取。"""
        self.reports.read(actor, report_id)
        with self.database.connect() as connection:
            return [dict(row) for row in connection.execute('SELECT id,number,revision,name,created_by,created_at FROM publications WHERE report_id=? AND project_id=? AND task_id=? ORDER BY number DESC', (report_id, actor.project_id, actor.task_id))]

    def publication(self, actor, report_id, identity):
        """发布包和展示程序固定，草稿继续编辑不影响历史内容。"""
        self.reports.read(actor, report_id)
        with self.database.connect() as connection:
            row = connection.execute('SELECT * FROM publications WHERE id=? AND report_id=? AND project_id=? AND task_id=?', (identity, report_id, actor.project_id, actor.task_id)).fetchone()
        if not row:
            raise ReportError('publication_not_found', '发布版本不存在', 404)
        return dict(row)

    def _freeze(self, actor, report):
        """草稿导出和发布走同一条阅读器选择路径，取包期间不持有写事务。"""
        return freeze(actor, report, self.snapshots, self.settings.web_root, self.settings.max_snapshot_bytes, self.viewer)

    async def inspect(self, actor, report, **options):
        """按固定修订用同一离线浏览器检查版面，不保存文件或发布。"""
        from .render import render
        async with self.slots:
            package, markup, _ = await asyncio.to_thread(self._freeze, actor, report)
            return await render('inspect', package, markup, **({'inspection': options} if options else {}))

    def _publish_result(self, connection, report_id, request_id, revision):
        """在取包前和写事务内检查请求，合并取包期间到达的重复提交。"""
        old = connection.execute('SELECT * FROM publications WHERE report_id=? AND request_id=?', (report_id, request_id)).fetchone()
        if old:
            if old['revision'] != revision:
                raise ReportError('request_id_reused', '发布请求身份已用于其他修订', 409)
            return {key: old[key] for key in ['id', 'number', 'revision', 'created_at']}

    def publish(self, actor, report_id, revision, request_id, *, credentials=None):
        """核对修订和全部资源成功后一次发布，不复制尚在进行的数据。"""
        actor.require_edit()
        report = self.reports.read(actor, report_id)
        with self.database.connect() as connection:
            existing = self._publish_result(connection, report_id, request_id, revision)
            if existing:
                return existing
        if report['revision'] != revision:
            raise ReportError('revision_conflict', '草稿已变化，请刷新后重新发布', 409)
        package, markup, _ = self._freeze(actor, report)
        package_file, html_file = self.blobs.put(encoded(package).encode()), self.blobs.put(markup)
        if credentials and credentials.grant:
            # 同步发布在 FastAPI 工作线程执行，复验不占用写事务。
            asyncio.run(credentials.recheck())
        identity, now = 'pub_' + uuid4().hex, datetime.now(timezone.utc).isoformat()
        with self.database.connect(write=True) as connection:
            existing = self._publish_result(connection, report_id, request_id, revision)
            if existing:
                return existing
            # 与草稿并发保存时再次核对，固定内容只能对应明确的修订。
            self.reports.check_revision(actor, report_id, revision)
            number = connection.execute('SELECT COALESCE(MAX(number),0)+1 FROM publications WHERE report_id=?', (report_id,)).fetchone()[0]
            connection.execute('INSERT INTO publications VALUES(?,?,?,?,?,?,?,?,?,?,?,?)', (identity, report_id, actor.project_id, actor.task_id, number, revision, report['name'], package_file['sha256'], html_file['sha256'], actor.user_id, now, request_id))
            self.snapshots.pin_document(connection, actor, report_id, Document.model_validate(report['document']).snapshot_ids(), 'publication:' + identity)
        return {'id': identity, 'number': number, 'revision': revision, 'created_at': now}

    def publication_html(self, actor, report_id, identity):
        """只下载固定版本成功保存的HTML，不重新构建历史展示程序。"""
        row = self.publication(actor, report_id, identity)
        return self.blobs.read(row['html_hash'])

    def _create_result(self, connection, actor, report_id, request_id, revision, format, retry_of=None):
        """在取包前和写事务内检查请求，合并取包期间到达的重复提交。"""
        old = connection.execute('SELECT * FROM exports WHERE report_id=? AND request_id=?', (report_id, request_id)).fetchone()
        if old:
            parent = connection.execute('SELECT retry_of FROM export_attempts WHERE export_id=?',(old['id'],)).fetchone()
            if (parent['retry_of'] if parent else None) != retry_of or old['revision'] != revision or old['format'] != format:
                raise ReportError('request_id_reused', '导出请求身份已用于其他输入', 409)
            return self.read(actor, report_id, old['id'])

    async def create(self, actor, report_id, revision, format, request_id, publication=None, *, credentials=None, retry_of=None):
        """阅读成员也可导出，输入修订与请求身份一同固定。"""
        report = self.reports.read(actor, report_id)
        with self.database.connect() as connection:
            existing = self._create_result(connection, actor, report_id, request_id, revision, format, retry_of)
            if existing:
                return existing
            if retry_of:
                parent = connection.execute('SELECT * FROM exports WHERE id=? AND report_id=? AND project_id=? AND task_id=?',
                    (retry_of,report_id,actor.project_id,actor.task_id)).fetchone()
                if not parent:
                    raise ReportError('export_not_found','导出任务不存在',404)
                if (publication or parent['status'] not in ('failed','interrupted') or
                        parent['revision'] != revision or parent['format'] != format):
                    raise ReportError('invalid_retry','仅支持以原格式、原修订重试失败或中断的导出',409)
        if retry_of:
            package = json.loads(self.blobs.read(parent['package_hash']))
            markup = self.blobs.read(parent['html_hash'])
        elif publication:
            record = self.publication(actor, report_id, publication)
            if record['revision'] != revision:
                raise ReportError('revision_conflict', '发布修订不匹配', 409)
            package = json.loads(self.blobs.read(record['package_hash']))
            markup = self.blobs.read(record['html_hash'])
        else:
            if report['revision'] != revision:
                raise ReportError('revision_conflict', '草稿已变化，请保存后重新导出', 409)
            package, markup, _ = await asyncio.to_thread(self._freeze, actor, report)
        package_file, html_file = self.blobs.put(encoded(package).encode()), self.blobs.put(markup)
        if credentials:
            await credentials.recheck()
        identity = 'exp_' + uuid4().hex
        with self.database.connect(write=True) as connection:
            existing = self._create_result(connection, actor, report_id, request_id, revision, format, retry_of)
            if existing:
                return existing
            if retry_of:
                if connection.execute('SELECT 1 FROM export_attempts WHERE retry_of=?',(retry_of,)).fetchone():
                    raise ReportError('export_already_retried','请查询已创建的重试任务',409)
                connection.execute('INSERT INTO export_attempts VALUES(?,?)',(identity,retry_of))
            connection.execute('INSERT INTO exports VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)', (identity, report_id, actor.project_id, actor.task_id, revision, format, 'queued', package_file['sha256'], html_file['sha256'], None, None, datetime.now(timezone.utc).isoformat(), request_id))
            self.snapshots.pin_document(connection, actor, report_id, Document.model_validate(package['document']).snapshot_ids(), 'export:' + identity)
        self.tasks[identity] = asyncio.create_task(self._run(identity, package, markup, format, credentials))
        self.tasks[identity].add_done_callback(lambda task: self.tasks.pop(identity, None))
        return self.read(actor, report_id, identity)

    def read(self, actor, report_id, identity):
        """操作状态不暴露存储摘要或其他报告存在性。"""
        self.reports.read(actor, report_id)
        with self.database.connect() as connection:
            row = connection.execute('SELECT id,revision,format,status,error_code,created_at FROM exports WHERE id=? AND report_id=? AND project_id=? AND task_id=?', (identity, report_id, actor.project_id, actor.task_id)).fetchone()
        if not row:
            raise ReportError('export_not_found', '导出任务不存在', 404)
        return dict(row)

    def download(self, actor, report_id, identity):
        """只有完整成功文件可下载，裸摘要不构成授权。"""
        value = self.read(actor, report_id, identity)
        if value['status'] != 'succeeded':
            raise ReportError('export_not_ready', '导出尚未完成', 409)
        with self.database.connect() as connection:
            row = connection.execute('SELECT result_hash FROM exports WHERE id=?', (identity,)).fetchone()
        return value['format'], self.blobs.read(row['result_hash'])

    async def _run(self, identity, package, markup, format, credentials=None):
        """有界工作进程；失败只记录安全错误码，不公布部分文件。"""
        try:
            async with self.slots:
                self._status(identity, 'running')
                if credentials:
                    await credentials.recheck()
                if format == 'html':
                    content = markup
                elif format == 'zip':
                    binaries = {key: __import__('base64').b64decode(value.split(',', 1)[1]) for key, value in package['files'].items()}
                    content = await asyncio.to_thread(zip_package, package, markup, binaries)
                else:
                    from .render import render
                    content = await render(format, package, markup)
                if credentials:
                    await credentials.recheck()
                stored = self.blobs.put(content)
                self._status(identity, 'succeeded', result=stored['sha256'])
        except asyncio.CancelledError:
            self._status(identity, 'interrupted', error='process_interrupted')
        except ReportError as error:
            self._status(identity, 'failed', error=error.code)
        except Exception:
            self._status(identity, 'failed', error='export_failed')

    def _status(self, identity, status, *, error=None, result=None):
        """状态与成功文件身份在同一事务内提交。"""
        with self.database.connect(write=True) as connection:
            connection.execute('UPDATE exports SET status=?,error_code=?,result_hash=? WHERE id=?', (status, error, result, identity))

    def purge(self, report_ids, cutoff):
        """报告超期后删除其固定发布和导出，活跃报告只清理超期导出文件。"""
        with self.database.connect(write=True) as connection:
            for identity in report_ids:
                connection.execute('DELETE FROM publications WHERE report_id=?', (identity,))
                connection.execute('DELETE FROM exports WHERE report_id=?', (identity,))
            connection.execute("DELETE FROM exports WHERE created_at<? AND status NOT IN ('queued','running')", (cutoff,))

    def retained_blobs(self):
        """发布和导出的输入及结果都纳入文件引用，不让清理器猜测。"""
        with self.database.connect() as connection:
            publications = connection.execute('SELECT package_hash,html_hash FROM publications').fetchall()
            exports = connection.execute('SELECT package_hash,html_hash,result_hash FROM exports').fetchall()
        return {identity for row in [*publications, *exports] for identity in row if identity}
