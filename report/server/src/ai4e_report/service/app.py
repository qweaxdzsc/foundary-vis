"""装配独立报告HTTP应用；没有构建前端时明确返回不可用。"""
from contextlib import asynccontextmanager
import re
import httpx
from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

from .. import __version__
from ..infrastructure.config import Settings
from ..infrastructure.errors import ReportError
from ..infrastructure.persistence import Database
from ..infrastructure.lease import RuntimeLease
from ..adapters.control import ControlArtifacts, ControlClient, ControlVisualizations
from ..modules.reports import ReportService
from ..modules.reports.api import router as reports_router
from ..modules.catalog import CatalogService
from ..modules.catalog.api import router as catalog_router
from ..modules.snapshots import SnapshotService
from ..modules.snapshots.api import router as snapshots_router
from ..infrastructure.blobs import BlobStore
from ..adapters.control_vis_bridge import VisBridge
from ..modules.analysis.application import AnalysisService
from ..modules.analysis.api import router as analysis_router
from ..modules.drafting import DraftingService
from ..modules.drafting.api import router as drafting_router
from ..modules.templates import TemplateService
from ..modules.templates.api import router as templates_router
from ..modules.exports import ExportService
from ..modules.exports.api import router as exports_router


def create_app(settings: Settings, *, control_transport: httpx.AsyncBaseTransport | None = None) -> FastAPI:
    """从显式配置创建服务，不装配VIS或训练运行时。"""
    lease = RuntimeLease(settings.data_root)
    control = ControlClient(settings, control_transport)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        """实例结束时释放上游连接，凭据不跨进程保留。"""
        yield
        await app.state.exports.close()
        await app.state.snapshots.close()
        if app.state.vis_bridge:
            await app.state.vis_bridge.close()
        await control.close()
        lease.close()

    app = FastAPI(title='Foundry Report', version=__version__, docs_url='/report/api/docs', openapi_url='/report/api/openapi.json', redoc_url=None, lifespan=lifespan)
    app.state.settings = settings
    app.state.control = control
    app.state.database = Database(settings.data_root)
    app.state.reports = ReportService(app.state.database, settings.max_document_bytes)
    app.state.blobs = BlobStore(settings.data_root, settings.max_snapshot_bytes)
    vis_provider = settings.effective_visualization_provider
    needs_vis_bridge = settings.artifact_provider == 'vis_bridge' or vis_provider == 'vis_bridge'
    app.state.vis_bridge = VisBridge(settings, app.state.blobs) if needs_vis_bridge else None
    artifact_adapter = app.state.vis_bridge if settings.artifact_provider == 'vis_bridge' else ControlArtifacts(control, app.state.blobs)
    vis_adapter = app.state.vis_bridge if vis_provider == 'vis_bridge' else ControlVisualizations(control, app.state.blobs)
    app.state.catalog = CatalogService(control, app.state.blobs, artifact_adapter, vis_adapter)
    app.state.snapshots = SnapshotService(app.state.database, app.state.blobs, app.state.reports, app.state.catalog)
    app.state.reports.snapshots = app.state.snapshots
    app.state.exports = ExportService(app.state.database, app.state.blobs, app.state.reports, app.state.snapshots, settings)
    app.state.drafting = DraftingService(app.state.reports, app.state.snapshots)
    app.include_router(drafting_router)
    app.state.analysis = AnalysisService(app.state.reports, app.state.snapshots, app.state.catalog, app.state.exports)
    app.include_router(analysis_router)
    app.state.templates = TemplateService(app.state.database, app.state.reports)
    app.include_router(templates_router)
    app.include_router(exports_router)
    app.include_router(reports_router)
    app.include_router(catalog_router)
    app.include_router(snapshots_router)

    @app.exception_handler(ReportError)
    async def report_error(_request: Request, error: ReportError):
        """只返回业务明确提供的安全错误，不回传上游异常文本。"""
        return JSONResponse({'code': error.code, 'message': error.message, 'details': error.details}, status_code=error.status)

    @app.middleware('http')
    async def frame_policy(request: Request, call_next):
        """页面只允许同源嵌入，所有响应禁止嗅探和共享缓存。"""
        response = await call_next(request)
        if 'Content-Security-Policy' not in response.headers:
            response.headers['Content-Security-Policy'] = "frame-ancestors 'self'; object-src 'none'; base-uri 'self'"
        response.headers['X-Content-Type-Options'] = 'nosniff'
        # 入口、权限和所有用户数据禁止缓存。仅本次构建输出的带哈希文件允许浏览器复用。
        asset = re.fullmatch(r'/report/assets/[^/]+-[A-Za-z0-9_-]{8,}\.(?:js|css|woff2)', request.url.path)
        response.headers['Cache-Control'] = ('private, max-age=31536000, immutable'
                                             if asset and response.status_code in (200, 304) else 'no-store')
        response.headers['Referrer-Policy'] = 'same-origin'
        return response

    @app.get('/report/api/studio-viewer.html', include_in_schema=False)
    def studio_viewer(request: Request):
        """独立发布时让在线和导出使用同一校验流程，常规部署仍由 Studio 托管。"""
        viewer = app.state.exports.viewer
        if not settings.studio_viewer_replaces_revision or viewer is None:
            return RedirectResponse('/embed/viewer.html')
        if request.query_params.get('online') == '1' and not viewer.uses_installed_replacement():
            return RedirectResponse('/embed/viewer.html')
        return HTMLResponse(viewer.load()[1])

    @app.get('/report/api/health')
    def health():
        """返回本实例程序版本，健康响应不代表产品验收。"""
        return {'service': 'ai4e-report', 'version': __version__}

    if settings.web_root and (settings.web_root / 'frame.html').is_file():
        app.mount('/report', StaticFiles(directory=settings.web_root, html=True), name='report-web')
    else:
        @app.get('/report/{path:path}', include_in_schema=False)
        def frontend_unavailable(path: str):
            """缺少构建产物时拒绝假页面，不用占位页冒充交付。"""
            raise ReportError('frontend_not_built', '报告前端尚未构建或未正确配置', 503)
    return app
