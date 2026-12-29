"""服务装配的上下文能力注册；存储路径只能由可信宿主或 CLI 注入。"""
import os
import secrets
from pathlib import Path
import hashlib
import json
from weakref import WeakValueDictionary
from ai4e_viz.modules.dataAssets import dependency_snapshot, source_fingerprint, default_file_roots, normalize_file_roots, AccessContexts, active_access_context, stored_access_context
from ai4e_viz.modules.visSession import SessionRegistry
from ai4e_viz.modules.visIO import Exports
from .session_worker import prepare, run


class Runtime:
    """每实例独立上下文、公共会话底座与导出生命周期。"""
    def __init__(self):
        """默认四个工作区，断连十五分钟回收，统一接入任务级单人编辑租约锁。"""
        self.contexts = {}
        self.http_context_locks = WeakValueDictionary()
        self.access = AccessContexts(self)
        self.default_file_roots = default_file_roots()
        self.sessions = SessionRegistry(
            int(os.getenv('AI4E_VIS_MAX_SESSIONS', '4')),
            int(os.getenv('AI4E_VIS_SESSION_TTL', '900')),
            int(os.getenv('AI4E_VIS_SESSION_IDLE', '45')),
            worker=run,
            prepare_worker=prepare,
        )
        self.exports = Exports()
        self.control_token = os.getenv('AI4E_VIS_CONTROL_TOKEN', secrets.token_urlsafe(32))

    def register(self, body):
        """注册可信宿主提供的存储及数据绑定，公开只返回不透明身份。"""
        body = {**body, 'bindings': [dict(binding) for binding in body.get('bindings', [])], 'sources': [dict(source) for source in body.get('sources', [])]}
        username = body.get('username')
        if username is not None or body.get('file_roots'):
            if not isinstance(username, str) or not username.strip() or len(username) > 128 or any(ord(char) < 32 or ord(char) == 127 for char in username):
                raise ValueError('目录授权必须提供有效用户名')
            body['username'] = username.strip()
        # 区分未传入与显式空清单；接口/CLI覆盖默认范围，不与环境目录合并。
        body['file_roots'] = normalize_file_roots(body.get('file_roots', self.default_file_roots))
        for binding in body['bindings']:
            if 'data_revision' in binding:
                continue
            path = Path(binding['path'])
            dependencies = dependency_snapshot(path)
            binding['dependencies'] = dependencies
            binding['data_revision'] = hashlib.sha256(json.dumps([source_fingerprint(path), dependencies, binding.get('frames', [])], sort_keys=True).encode()).hexdigest()
            for source in body['sources']:
                if source['ref'] == binding['ref']:
                    if source.get('data_revision') and source['data_revision'] != binding['data_revision']:
                        raise ValueError('source_revision_conflict')
                    source['data_revision'] = binding['data_revision']
        identity = secrets.token_hex(32)
        context = {**body, 'context_id': identity}
        self.contexts[identity] = context
        return {'context_id': identity, 'username': body.get('username'), 'sources': body.get('sources', []), 'writable': bool(body.get('scope', {}).get('writable')), 'project_id': body.get('scope', {}).get('project_id'), 'task_id': body.get('scope', {}).get('task_id')}

    def context(self, identity):
        """解析不透明上下文，未绑定时拒绝保存。"""
        if not identity:
            raise ValueError('storage_context_required_or_expired')
        if identity not in self.contexts:
            stored = stored_access_context(identity)
            if not stored:
                raise ValueError('storage_context_required_or_expired')
            self.contexts[identity] = stored
        value = self.contexts[identity]
        if value.get('user_id'):
            active_access_context(identity)
        return value

    def shutdown(self):
        """服务停止时回收全部专属工作。"""
        self.exports.shutdown()
        self.sessions.shutdown()
