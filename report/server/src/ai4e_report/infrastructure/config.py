"""集中读取报告配置，服务地址不能由浏览器指定。"""
import os
from pathlib import Path
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, field_validator


class Settings(BaseModel):
    """独立报告实例的固定配置。"""
    model_config = ConfigDict(frozen=True, hide_input_in_errors=True)

    data_root: Path
    control_url: str
    public_origin: str
    vis_url: str = 'http://dojo-vis:8091'
    artifact_provider: str = 'vis_bridge'
    visualization_provider: str | None = None
    csrf_cookie: str = 'foundry_control_csrf_token'
    monitoring_concurrency: int = Field(default=2, ge=1, le=2)
    running_catalog_ttl: int = Field(default=15, ge=0, le=300)
    retention_days: int = Field(default=30, ge=30)
    max_snapshot_bytes: int = Field(default=512 * 1024 * 1024, ge=1024)
    max_document_bytes: int = Field(default=4 * 1024 * 1024, ge=1024)
    web_root: Path | None = None
    # 程序装配与命令行共用默认来源，仅显式 None 表示隔离安装。
    studio_viewer_origin: str | None = Field(default_factory=lambda data: data['public_origin'], validate_default=True)

    studio_viewer_replaces_revision: str | None = Field(default=None, pattern='^[0-9a-f]{40}$')

    @field_validator('studio_viewer_origin')
    @classmethod
    def viewer_origin(cls, value: str | None) -> str | None:
        """下载可执行阅读器仅信任 HTTPS 源或同机开发服务，禁止路径和凭据。"""
        if value is None:
            return None
        parsed = urlsplit(cls.fixed_http_url(value))
        if (parsed.path or parsed.username is not None or parsed.password is not None
                or parsed.port == 0 or any(char in value for char in ('?', '#', '\\'))
                or any(char.isspace() for char in value)
                or (parsed.scheme != 'https' and parsed.hostname not in {'127.0.0.1', 'localhost', '::1'})):
            raise ValueError('Studio 阅读器只允许 HTTPS 源或本机开发源')
        return value.rstrip('/')

    @field_validator('data_root')
    @classmethod
    def absolute_root(cls, value: Path) -> Path:
        """拒绝相对路径，避免把运行数据落到源码或安装目录。"""
        if not value.is_absolute():
            raise ValueError('报告数据目录必须是绝对路径')
        package = Path(__file__).resolve().parents[1]
        source = package.parents[3] if package.parent.name == 'src' else package
        resolved = value.resolve()
        if resolved == source or source in resolved.parents:
            raise ValueError('报告数据目录必须位于源码和安装目录之外')
        return resolved

    @field_validator('control_url', 'vis_url', 'public_origin')
    @classmethod
    def fixed_http_url(cls, value: str) -> str:
        """只接受不含用户凭据、查询和片段的固定HTTP服务地址。"""
        parsed = urlsplit(value)
        if parsed.scheme not in {'http', 'https'} or not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment:
            raise ValueError('必须配置不含凭据的固定HTTP地址')
        return value.rstrip('/')

    @field_validator('artifact_provider')
    @classmethod
    def known_provider(cls, value: str) -> str:
        """切换仅选择已有装配项，不接受任意模块或URL。"""
        if value not in {'vis_bridge', 'control'}:
            raise ValueError('未知的产物提供方')
        return value

    @field_validator('visualization_provider')
    @classmethod
    def known_vis_provider(cls, value: str | None) -> str | None:
        """可视化提供方独立于作业产物提供方；缺省沿用 artifact_provider 保持向后兼容。"""
        if value is not None and value not in {'vis_bridge', 'control'}:
            raise ValueError('未知的可视化提供方')
        return value

    @property
    def effective_visualization_provider(self) -> str:
        return self.visualization_provider or self.artifact_provider

    @classmethod
    def from_environment(cls, data_root: str) -> 'Settings':
        """将部署环境转成已验证配置，不读取其他服务的私有变量。"""
        raw_vis_provider = os.getenv('REPORT_VISUALIZATION_PROVIDER', '').strip() or None
        viewer = os.getenv('REPORT_STUDIO_VIEWER_ORIGIN', '').strip() or os.environ['REPORT_PUBLIC_ORIGIN']
        return cls(
            studio_viewer_origin=None if viewer == 'installed' else viewer,
            studio_viewer_replaces_revision=os.getenv('REPORT_STUDIO_VIEWER_REPLACES_REVISION', '').strip() or None,
            data_root=Path(data_root),
            control_url=os.environ['REPORT_CONTROL_URL'],
            public_origin=os.environ['REPORT_PUBLIC_ORIGIN'],
            vis_url=os.getenv('REPORT_VIS_URL', 'http://dojo-vis:8091'),
            artifact_provider=os.getenv('REPORT_ARTIFACT_PROVIDER', 'vis_bridge'),
            visualization_provider=raw_vis_provider,
            csrf_cookie=os.getenv('REPORT_CSRF_COOKIE', 'foundry_control_csrf_token'),
            monitoring_concurrency=int(os.getenv('REPORT_MLFLOW_CONCURRENCY', '2')),
            running_catalog_ttl=int(os.getenv('REPORT_RUNNING_CATALOG_TTL_SECONDS', '15')),
            retention_days=int(os.getenv('REPORT_RETENTION_DAYS', '30')),
            web_root=Path(os.environ['REPORT_WEB_ROOT']) if os.getenv('REPORT_WEB_ROOT') else None,
        )
