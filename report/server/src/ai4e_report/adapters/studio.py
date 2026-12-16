"""只从部署指定的 Studio 读取公开构建产物，永不转发用户身份或科学数据。"""
import hashlib
import json
from pathlib import Path
import re
from threading import Lock

import httpx

from ..infrastructure.errors import ReportError

MAX_MANIFEST = 4096
MAX_VIEWER = 16 * 1024 * 1024


def _invalid():
    """不向用户暴露上游路径、响应正文或底层异常。"""
    return ReportError('studio_bundle_invalid', 'Studio 阅读器版本或摘要不匹配，请确认已完整发布同一干净构建后重试', 503)


def _manifest(raw: bytes) -> dict:
    """只保存协议约定字段，拒绝布尔协议号、非提交标识和未提交构建。"""
    try:
        value = json.loads(raw)
    except (ValueError, RecursionError) as error:
        raise _invalid() from error
    if (not isinstance(value, dict) or type(value.get('protocol')) is not int
            or value['protocol'] != 1 or value.get('dirty') is not False
            or not isinstance(value.get('revision'), str) or not re.fullmatch('[0-9a-f]{40}', value['revision'])
            or not isinstance(value.get('sha256'), str) or not re.fullmatch('[0-9a-f]{64}', value['sha256'])):
        raise _invalid()
    return {key: value[key] for key in ('protocol', 'revision', 'sha256', 'dirty')}


def _verify(build: dict, content: bytes) -> str:
    """同时验证单文件摘要和 Studio 写入页头的提交标识。"""
    marker = f'<meta name="studio-revision" content="{build["revision"]}">'.encode()
    if hashlib.sha256(content).hexdigest() != build['sha256'] or marker not in content[:1024]:
        raise _invalid()
    try:
        return content.decode('utf-8')
    except UnicodeError as error:
        raise _invalid() from error


def installed_viewer(root: Path) -> tuple[dict, str]:
    """隔离部署显式使用安装包，在线同步失败时禁止自动退回此路径。"""
    try:
        build = _manifest((root / 'studio-viewer.json').read_bytes())
        return build, _verify(build, (root / 'studio-viewer.html').read_bytes())
    except FileNotFoundError as error:
        raise ReportError('studio_offline_bundle_missing', '报告包含工作流或差异表，尚缺 Studio 离线展示包', 503) from error
    except OSError as error:
        raise _invalid() from error


class StudioViewer:
    """每次固化都确认当前版本，仅缓存最近一次已校验的单文件。"""

    def __init__(self, origin: str, *, transport: httpx.BaseTransport | None = None,
                 replaces_revision: str | None = None, web_root: Path | None = None):
        """来源在服务配置阶段验证，浏览器和清单都不能改变下载地址。"""
        self.origin = origin
        self.transport = transport
        self.replaces_revision, self.web_root = replaces_revision, web_root
        self._lock = Lock()
        self._cached: tuple[dict, str] | None = None

    def _read(self, path: str, limit: int) -> bytes:
        """限制响应大小、等待时间和跳转，每个请求独立且不继承代理或 Cookie。"""
        headers = {'Cache-Control': 'no-cache', 'Accept-Encoding': 'identity'}
        try:
            with httpx.Client(transport=self.transport, trust_env=False, follow_redirects=False,
                              timeout=httpx.Timeout(8, connect=3)) as client:
                with client.stream('GET', self.origin + path, headers=headers) as response:
                    if response.status_code != 200:
                        raise ReportError('studio_bundle_unavailable', '无法获取当前 Studio 阅读器，请确认 Studio 构建已就绪后重试', 503)
                    if response.headers.get('content-encoding', 'identity') != 'identity':
                        raise _invalid()
                    content = bytearray()
                    for chunk in response.iter_bytes():
                        if len(content) + len(chunk) > limit:
                            raise _invalid()
                        content.extend(chunk)
                    return bytes(content)
        except httpx.HTTPError as error:
            raise ReportError('studio_bundle_unavailable', '无法连接 Studio 获取当前阅读器，请稍后重试', 503) from error

    def uses_installed_replacement(self) -> bool:
        """在线模块随 Studio 发布，仅明确命中旧版本时切到已安装的兼容页。"""
        return bool(self.replaces_revision and
                    _manifest(self._read('/studio-viewer.json', MAX_MANIFEST))['revision'] == self.replaces_revision)

    def load(self) -> tuple[dict, str]:
        """滚动部署导致清单与页面错位时重新核对一次，绝不拼装不同提交的内容。"""
        with self._lock:
            build = _manifest(self._read('/studio-viewer.json', MAX_MANIFEST))
            # 仅在指定旧版仍在线时启用随包交付的同源阅读器。取清单失败不回退。
            if build['revision'] == self.replaces_revision:
                if self.web_root is None:
                    raise _invalid()
                return installed_viewer(self.web_root)
            if self._cached and self._cached[0] == build:
                return build, self._cached[1]
            content = self._read('/studio-viewer.html', MAX_VIEWER)
            try:
                page = _verify(build, content)
            except ReportError:
                updated = _manifest(self._read('/studio-viewer.json', MAX_MANIFEST))
                if updated == build:
                    raise
                build = updated
                page = _verify(build, self._read('/studio-viewer.html', MAX_VIEWER))
            self._cached = (build.copy(), page)
            return build, page
