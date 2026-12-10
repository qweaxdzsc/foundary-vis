"""验证独立启动的配置、事务和构建边界。"""
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from ai4e_report.infrastructure.config import Settings
from ai4e_report.infrastructure.errors import ReportError
from ai4e_report.infrastructure.persistence import Database
from ai4e_report.service.app import create_app


def test_no_frontend_does_not_claim_working_ui(tmp_path):
    """服务健康不冒充报告前端可用。"""
    settings = Settings(data_root=tmp_path, control_url='https://control.example/api/v1', public_origin='https://studio.example')
    with TestClient(create_app(settings)) as client:
        assert client.get('/report/api/health').json()['service'] == 'ai4e-report'
        result = client.get('/report/frame.html')
        assert result.status_code == 503
        assert result.json()['code'] == 'frontend_not_built'
        assert "frame-ancestors 'self'" in result.headers['content-security-policy']


def test_migration_rollback_and_newer_version(tmp_path):
    """事务失败不留半迁移，未知较新版本不被覆盖。"""
    database = Database(tmp_path)
    database.migrate('example', 1, ['CREATE TABLE example (id TEXT PRIMARY KEY)'])
    with pytest.raises(RuntimeError):
        with database.connect(write=True) as connection:
            connection.execute('INSERT INTO example VALUES(?)', ('x',))
            raise RuntimeError('受控事务失败')
    with database.connect() as connection:
        assert connection.execute('SELECT COUNT(*) FROM example').fetchone()[0] == 0
    with database.connect(write=True) as connection:
        connection.execute('UPDATE migrations SET version=2 WHERE name=?', ('example',))
    with pytest.raises(ReportError, match='database_version_newer'):
        database.migrate('example', 1, [])


@pytest.mark.parametrize('url', ['file:///etc/passwd', 'https://user:password@host', 'https://host?a=1'])
def test_service_addresses_cannot_contain_credentials(tmp_path, url):
    """不允许配置带凭据或查询的转发地址。"""
    with pytest.raises(ValidationError):
        Settings(data_root=tmp_path, control_url=url, public_origin='https://studio.example')


def test_process_lease_rejects_second_scheduler(tmp_path):
    """第二个实例不得把第一个实例的运行操作改为中断。"""
    from ai4e_report.infrastructure.lease import RuntimeLease
    first = RuntimeLease(tmp_path)
    with pytest.raises(ReportError, match='runtime_already_running'):
        RuntimeLease(tmp_path)
    first.close()
    second = RuntimeLease(tmp_path)
    second.close()
