"""验证 Studio 构建来源、版本一致性和滚动更新时的行为。"""
import hashlib
import httpx
import pytest

from ai4e_report.adapters.studio import StudioViewer
from ai4e_report.infrastructure.config import Settings
from ai4e_report.infrastructure.errors import ReportError


def bundle(char):
    """构造带提交标识和真实内容摘要的协议样例。"""
    revision = char * 40
    body = f'<html><head><meta name="studio-revision" content="{revision}"></head></html>'.encode()
    return {'protocol': 1, 'revision': revision, 'dirty': False, 'sha256': hashlib.sha256(body).hexdigest()}, body


@pytest.mark.parametrize('change', [
    {'dirty': True}, {'protocol': True}, {'protocol': 2}, {'revision': 'x' * 40},
    {'revision': 'b' * 40}, {'sha256': '0' * 64}, {'sha256': None},
])
def test_reject_inconsistent_studio(change):
    """协议错误、脏构建、摘要错误及内外版本不同均拒绝。"""
    meta, page = bundle('a')

    def response(request):
        """HTML 不变，仅改变清单。"""
        return httpx.Response(200, json=meta | change) if request.url.path.endswith('.json') else httpx.Response(200, content=page)

    with pytest.raises(ReportError, match='studio_bundle_invalid'):
        StudioViewer('https://studio.test', transport=httpx.MockTransport(response)).load()


@pytest.mark.parametrize('status,content', [(302, b''), (404, b''), (200, b'<html>SPA</html>'), (200, b' ' * 4097)])
def test_reject_missing_or_oversized_manifest(status, content):
    """不追随重定向，不将错误页面和过大响应当成清单。"""
    def response(request):
        """模拟网关返回，确保不会请求新域名。"""
        assert request.url.host == 'studio.test'
        return httpx.Response(status, content=content, headers={'Location': 'https://other.test'})

    with pytest.raises(ReportError) as error:
        StudioViewer('https://studio.test', transport=httpx.MockTransport(response)).load()
    assert error.value.status == 503


def test_rolling_release():
    """先读旧清单后拿到新文件时重试，最终只接收完整新版本。"""
    old, _ = bundle('a')
    new, html = bundle('b')
    responses = iter([httpx.Response(200, json=old), httpx.Response(200, content=html),
                      httpx.Response(200, json=new), httpx.Response(200, content=html)])
    viewer = StudioViewer('https://studio.test', transport=httpx.MockTransport(lambda _: next(responses)))
    assert viewer.load() == (new, html.decode())


def test_environment_origin(monkeypatch, tmp_path):
    """默认跟随 Studio，同机联调使用回环地址，隔离模式必须明确选择。"""
    monkeypatch.setenv('REPORT_CONTROL_URL', 'https://control.test/api/v1')
    monkeypatch.setenv('REPORT_PUBLIC_ORIGIN', 'https://studio.test/')
    monkeypatch.delenv('REPORT_STUDIO_VIEWER_ORIGIN', raising=False)
    assert Settings.from_environment(str(tmp_path)).studio_viewer_origin == 'https://studio.test'
    for value in ['http://studio.test', 'https://u:p@studio.test', 'https://studio.test/a', 'https://studio.test?url=x']:
        monkeypatch.setenv('REPORT_STUDIO_VIEWER_ORIGIN', value)
        with pytest.raises(ValueError):
            Settings.from_environment(str(tmp_path))
    monkeypatch.setenv('REPORT_STUDIO_VIEWER_ORIGIN', 'http://127.0.0.1:6836')
    assert Settings.from_environment(str(tmp_path)).studio_viewer_origin == 'http://127.0.0.1:6836'
    monkeypatch.setenv('REPORT_STUDIO_VIEWER_ORIGIN', 'installed')
    assert Settings.from_environment(str(tmp_path)).studio_viewer_origin is None
