"""报告模块独占报告、作业检索与命令幂等表。"""
from contextlib import contextmanager
import hashlib
import json

from ...infrastructure.errors import ReportError
from ...infrastructure.persistence import Database


class Repository:
    """在应用用例的同一事务中保存文档与检索投影。"""

    def __init__(self, database: Database):
        """按模块版本创建表，不接触快照或导出的私有结构。"""
        self.database = database
        database.migrate('reports', 1, [
            'CREATE TABLE reports (id TEXT PRIMARY KEY, project_id TEXT NOT NULL, task_id TEXT NOT NULL, name TEXT NOT NULL, document TEXT NOT NULL, revision INTEGER NOT NULL, created_by TEXT NOT NULL, updated_by TEXT NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL, deleted_at TEXT)',
            'CREATE INDEX report_scope ON reports(project_id,task_id,updated_at,id)',
            'CREATE TABLE report_jobs (report_id TEXT NOT NULL REFERENCES reports(id) ON DELETE CASCADE, key TEXT NOT NULL, version_id TEXT NOT NULL, run_id TEXT, display_name TEXT NOT NULL, PRIMARY KEY(report_id,key))',
            'CREATE INDEX report_job_lookup ON report_jobs(version_id,run_id)',
            'CREATE TABLE report_commands (project_id TEXT NOT NULL, task_id TEXT NOT NULL, command TEXT NOT NULL, request_id TEXT NOT NULL, fingerprint TEXT NOT NULL, result TEXT NOT NULL, PRIMARY KEY(project_id,task_id,command,request_id))',
        ])

    @contextmanager
    def transaction(self, *, write: bool = False):
        """公开本模块事务边界给同一应用用例使用。"""
        with self.database.connect(write=write) as connection:
            yield connection

    def find(self, connection, project: str, task: str, identity: str, *, deleted: bool = False) -> dict:
        """资源身份必须与项目任务一同查询，避免猜ID跨作用域。"""
        row = connection.execute('SELECT * FROM reports WHERE id=? AND project_id=? AND task_id=?', (identity, project, task)).fetchone()
        if not row or (row['deleted_at'] and not deleted):
            raise ReportError('report_not_found', '报告不存在或已删除', 404)
        result = dict(row)
        result['document'] = json.loads(result['document'])
        return result

    def replay(self, connection, project, task, command, request_id, payload):
        """重复身份只能重放同一意图，不允许用旧身份覆盖新内容。"""
        fingerprint = hashlib.sha256(json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
        row = connection.execute('SELECT fingerprint,result FROM report_commands WHERE project_id=? AND task_id=? AND command=? AND request_id=?', (project, task, command, request_id)).fetchone()
        if row and row['fingerprint'] != fingerprint:
            raise ReportError('request_id_reused', '请求身份已用于不同的修改', 409)
        return (json.loads(row['result']) if row else None), fingerprint

    def remember(self, connection, project, task, command, request_id, fingerprint, result):
        """命令结果与业务提交在同一事务中落盘。"""
        connection.execute('INSERT INTO report_commands(project_id,task_id,command,request_id,fingerprint,result) VALUES(?,?,?,?,?,?)', (project, task, command, request_id, fingerprint, json.dumps(result, ensure_ascii=False)))

    def index_jobs(self, connection, identity, jobs):
        """检索索引从有效文档派生，不维护第二份业务作业状态。"""
        connection.execute('DELETE FROM report_jobs WHERE report_id=?', (identity,))
        connection.executemany('INSERT INTO report_jobs VALUES(?,?,?,?,?)', [(identity, job.key, job.version_id, job.run_id, job.display_name) for job in jobs])

    def list(self, project, task, query, versions, updater, deleted, sort, direction, page):
        """白名单排序与参数化筛选，返回固定每页20项。"""
        if sort not in {'name', 'updated_at', 'created_at'} or direction not in {'asc', 'desc'}:
            raise ReportError('invalid_sort', '不支持的排序条件')
        conditions, args = ['r.project_id=?', 'r.task_id=?', 'r.deleted_at IS ' + ('NOT NULL' if deleted else 'NULL')], [project, task]
        if query:
            # LIKE中的通配符按普通字符搜索，素材选择器另行实现显式*语义。
            needle = '%' + query.replace('\\', '\\\\').replace('%', '\\%').replace('_', '\\_') + '%'
            conditions.append("(r.name LIKE ? ESCAPE '\\' OR EXISTS(SELECT 1 FROM report_jobs j WHERE j.report_id=r.id AND (j.run_id LIKE ? ESCAPE '\\' OR j.display_name LIKE ? ESCAPE '\\'))) ")
            args.extend([needle] * 3)
        if versions:
            conditions.append('EXISTS(SELECT 1 FROM report_jobs j WHERE j.report_id=r.id AND j.version_id IN (' + ','.join('?' for _ in versions) + '))')
            args.extend(versions)
        if updater:
            conditions.append('r.updated_by=?')
            args.append(updater)
        where = ' AND '.join(conditions)
        with self.transaction() as connection:
            count = connection.execute('SELECT COUNT(*) FROM reports r WHERE ' + where, args).fetchone()[0]
            rows = connection.execute('SELECT r.* FROM reports r WHERE ' + where + f' ORDER BY r.{sort} {direction}, r.id {direction} LIMIT 20 OFFSET ?', [*args, (page - 1) * 20]).fetchall()
            items = []
            for row in rows:
                item = dict(row)
                document = json.loads(item.pop('document'))
                job_meta = {job.get('key'): job for job in document.get('jobs', []) if isinstance(job, dict)}
                jobs = []
                for job in connection.execute('SELECT key,version_id,run_id,display_name FROM report_jobs WHERE report_id=? ORDER BY rowid', (item['id'],)):
                    entry = dict(job)
                    meta = job_meta.get(entry['key'], {})
                    entry['color'] = meta.get('color') or '#2a78d6'
                    entry['version_name'] = meta.get('version_name') or ''
                    jobs.append(entry)
                item['jobs'] = jobs
                items.append(item)
        return {'items': items, 'total': count, 'page': page, 'page_size': 20}

    def facets(self, project, task):
        """筛选候选来自整个任务，避免翻页后可选条件消失。"""
        with self.transaction() as connection:
            versions = [row[0] for row in connection.execute('SELECT DISTINCT j.version_id FROM report_jobs j JOIN reports r ON r.id=j.report_id WHERE r.project_id=? AND r.task_id=? ORDER BY j.version_id', (project, task))]
            updaters = [row[0] for row in connection.execute('SELECT DISTINCT updated_by FROM reports WHERE project_id=? AND task_id=? ORDER BY updated_by', (project, task))]
        return {'versions': versions, 'updaters': updaters}
