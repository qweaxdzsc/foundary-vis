"""按已核验用户作用域缓存目录和预览，内容与凭据均不持久化。"""
from collections import OrderedDict
import copy
import hashlib
import json
import time


class CatalogCache:
    """有界内存缓存；登录变化和手动刷新不会读取旧授权的数据。"""

    def __init__(self, max_bytes=32 * 1024 * 1024, max_entries=256):
        """目录与缩略图共享预算，避免大任务无限占用服务内存。"""
        self.max_bytes, self.max_entries = max_bytes, max_entries
        self.entries, self.size = OrderedDict(), 0

    def key(self, actor, credentials, job, source):
        """只在索引保存凭据摘要，不保存Cookie或CSRF原文。"""
        digest = hashlib.sha256((credentials.cookie + '\0' + credentials.csrf).encode()).hexdigest()
        return (actor.user_id, actor.project_id, actor.task_id, digest, job.version_id, job.run_id, source)

    def read(self, key):
        """返回副本，调用者修改响应不污染后续请求。"""
        entry = self.entries.get(key)
        if not entry:
            return None
        if entry[0] <= time.monotonic():
            self.remove(key)
            return None
        self.entries.move_to_end(key)
        return copy.deepcopy(entry[2])

    def remove(self, key):
        """失效与预算淘汰使用同一计数路径。"""
        previous = self.entries.pop(key, None)
        if previous:
            self.size -= previous[1]

    def remove_previews(self, key, kind):
        """仅清掉同一用户、任务、作业和素材分类下的预览，防止显式刷新后仍展示旧缩略图。"""
        prefix = 'preview:' + kind + ':'
        for candidate in list(self.entries):
            if candidate[:-1] == key[:-1] and candidate[-1].startswith(prefix):
                self.remove(candidate)

    def write(self, key, value, ttl):
        """过大或不可缓存响应直接交还调用者，不落盘或截断。"""
        self.remove(key)
        size = len(json.dumps(value, ensure_ascii=False).encode())
        if ttl <= 0 or size > self.max_bytes:
            return
        self.entries[key] = (time.monotonic() + ttl, size, copy.deepcopy(value))
        self.size += size
        while self.size > self.max_bytes or len(self.entries) > self.max_entries:
            self.remove(next(iter(self.entries)))
