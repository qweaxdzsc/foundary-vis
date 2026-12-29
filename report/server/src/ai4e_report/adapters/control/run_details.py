"""按单一索引修订读取步骤、尝试和环境。每次采集独立，禁止跨作业缓存。"""

import re
from ...infrastructure.errors import ReportError
from .client import unwrap


def _invalid():
    """页不完整时禁止宣称成功。"""
    return ReportError('incomplete_index', '运行明细分页不完整或查询修订已变化', 502)


class Details:
    """仅复用当前作业的查询修订，限制异常分页和明细请求数。"""

    def __init__(self, client, path, credentials):
        self.client, self.path, self.credentials = client, path + '/details', credentials
        self.revision = None
        self.meta = {}
        self.remaining = 80

    async def read(self, section, view='list', **filters):
        """第一页确定查询修订，后续视图与页码都固定到该修订。"""
        self.remaining -= 1
        if self.remaining < 0:
            raise _invalid()
        params = {'section': section, 'view': view, **filters}
        if self.revision:
            params['at_revision'] = self.revision
        result = unwrap(await self.client.get(self.path, self.credentials, params))
        meta = result.get('meta') or {}
        payload = result.get('payload', result)
        if not isinstance(payload, dict) or not isinstance(meta, dict) or result.get('section', section) != section:
            raise _invalid()
        revision = meta.get('revision')
        if self.revision and self.revision != revision:
            raise _invalid()
        if 'items' in payload and (type(revision) is not int or revision < 1):
            raise _invalid()
        if meta.get('read_state', 'ready') != 'ready' or payload.get('read_state', 'ready') != 'ready':
            raise _invalid()
        self.revision = revision
        if not self.meta:
            self.meta = {key: meta[key] for key in ('revision', 'observed_at', 'stale', 'read_state') if key in meta}
        return payload

    async def pages(self, section, view='list', **filters):
        """兼容旧环境单对象；分页异常不返回伪完整结果。"""
        result, seen = [], set()
        while True:
            data = await self.read(section, view, **filters)
            if 'items' not in data and not seen and section == 'environment' and view == 'list':
                return data.get('environment', data)
            items = data.get('items')
            if not isinstance(items, list) or not all(isinstance(r, dict) for r in items):
                raise _invalid()
            result.extend(items)
            if len(result) > 1000:
                raise _invalid()
            if data.get('has_more') is False:
                return result
            cursor = data.get('next_cursor')
            if not isinstance(cursor, str) or not cursor or cursor in seen:
                raise _invalid()
            seen.add(cursor)
            filters['cursor'] = cursor


def facts(item):
    """只保留允许显示的设备、版本与执行身份，不记录可执行路径和变量。"""
    row = {}
    for key in ('step_id','attempt_id','device','requested_device','python_version','python','cuda','torch','numpy','scipy','gpu_model','driver_version'):
        value = item.get(key)
        if isinstance(value, str) and re.fullmatch(r'[\w.+ :()-]{1,256}', value):
            if key in {'python','python_version','torch','numpy','scipy'} and not value[0].isdigit():
                continue
            row[key] = value
    for key in ('cpus','gpus','cpu_cores','gpu_count','memory_gib'):
        if type(item.get(key)) in (int,float) and item[key] >= 0:
            row[key] = item[key]
    packages = item.get('packages')
    if isinstance(packages, dict):
        row.update(facts({k.lower(): v for k, v in packages.items() if k.lower() in ('torch','numpy','scipy')}))
    return row


def identity(item):
    """禁止只按 step_id 合并多次执行。"""
    return item.get('step_id'), item.get('attempt_id')


async def live_environment(reader):
    """列表已有环境时不重复查；仅查询缺失视图，包名前缀需精确匹配。"""
    items = await reader.pages('environment')
    if isinstance(items, dict):
        return facts(items)
    rows = {}
    for item in items:
        row = facts(item)
        key = identity(row)
        if not all(key):
            raise _invalid()
        filters = {'attempt_id': key[1]}
        for view, field in [('summary','python_version'),('device','device')]:
            if not row.get(field):
                more = await reader.read('environment',view,**filters)
                if (more.get('step_id',key[0]),more.get('attempt_id',key[1])) != key:
                    raise _invalid()
                row = {**facts(more), **row}
        if 'packages' not in item and 'torch' not in row:
            packages = await reader.pages('environment','packages',q='torch',**filters)
            for package in packages:
                if str(package.get('name')).casefold() == 'torch':
                    row.update(facts({'torch':package.get('version')}))
        if key in rows and row != rows[key]:
            raise _invalid()
        rows[key] = row
    return {'attempts':list(rows.values())} if rows else None


async def environment(reader, run):
    """完整留存直接使用。部分留存的实时补充必须匹配观测修订和尝试。"""
    saved = run.get('environment_snapshot') or {}
    if saved.get('schema') != 1 or saved.get('source') != 'compute':
        saved = {}
    rows = [facts(row) for row in saved.get('attempts', []) if isinstance(row,dict)]
    rows = [row for row in rows if all(identity(row))]
    metadata = {key:saved[key] for key in ('query_revision','captured_at','observed_at','missing') if key in saved}
    if rows and saved.get('state') == 'complete' and not saved.get('missing') and len(rows)==len(saved['attempts']):
        return {'attempts':rows}, metadata, {'state':'ready','source':'snapshot'}
    try:
        if run.get('compute_access') not in (None, 'active'):
            raise ReportError('foundry_compute_target_mismatch','原计算环境不可访问，无法补查实测信息',409)
        if rows:
            reader.revision = saved.get('query_revision')
            if not reader.revision:
                raise _invalid()
        live = await live_environment(reader)
        if not live:
            raise ReportError('empty_environment','没有可读取的环境记录',409)
        if rows:
            merged = {identity(row):row for row in rows}
            if not live.get('attempts'):
                raise _invalid()
            for item in live['attempts']:
                key = identity(item)
                merged[key] = {**item, **merged.get(key,{})}
            live = {'attempts':list(merged.values())}
        incomplete = reader.meta.get('stale') or any(not (r.get('device') and r.get('python_version')) for r in live.get('attempts',[]))
        state = {'state':'ready','source':'combined' if rows else 'live'}
        if incomplete:
            state.update(state='partial',reason='环境索引过期或部分尝试缺少设备、Python 版本')
        return live, reader.meta, state
    except ReportError as error:
        if error.status in {401,403}:
            raise
        return ({'attempts':rows} if rows else None), metadata, {
            'state':'partial' if rows else 'unavailable','source':'snapshot' if rows else 'none',
            'reason_code':error.code,'reason':error.message}


async def step_attempts(reader, steps):
    """按尝试去重。重试的时间不得从整个步骤继承。"""
    by_step = {s['step_id']:s for s in steps if s.get('step_id')}
    fields = ('step_id','node_id','started_at','finished_at','status','duration_seconds')
    if not steps or any(not s.get('started_at') or not s.get('finished_at') for s in steps):
        for s in await reader.pages('steps'):
            if s.get('step_id'):
                prior = by_step.get(s['step_id'],{})
                by_step[s['step_id']] = {**{k:s[k] for k in fields if k in s}, **{k:v for k,v in prior.items() if v is not None}}
    if not by_step:
        return []
    attempts = {}
    for item in await reader.pages('attempts'):
        key = item.get('step_id'), item.get('attempt_id') or item.get('id')
        if all(key):
            attempts[key] = {**{k:item[k] for k in (*fields,'scheduler_try_number','local_attempt_number') if k in item}, 'attempt_id':key[1]}
    result = []
    for step_id in dict.fromkeys([*by_step, *(k[0] for k in attempts)]):
        step = by_step.get(step_id,{})
        group = [v for k,v in attempts.items() if k[0]==step_id]
        if len(group)<2:
            result.append({**step, **{k:v for k,v in (group or [{}])[0].items() if v is not None}})
        else:
            group.sort(key=lambda item:(item.get('scheduler_try_number') or item.get('local_attempt_number') or 0, item.get('started_at') or '',item['attempt_id']))
            for n, item in enumerate(group,1):
                result.append({'node_id':step.get('node_id'), **item, 'attempt_number':item.get('scheduler_try_number') or item.get('local_attempt_number') or n})
    return result
