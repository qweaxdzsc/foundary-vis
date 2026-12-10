# Foundry Report

独立的任务科学报告，位于 `report/web` 与 `report/server`，不导入VIS或直接访问MLflow/Compute。完整目标、任务状态见 [实施方案](../docs/report/implementation-plan.md) 和 [任务卡](../docs/report/task-cards.md)。未实现或未验收能力不能因出现目录而视为可用。

## 后端开发

使用本仓库既有Python3.12环境，不运行 `uv sync`。在独立worktree时将下例Python路径改为原仓库已有 `.venv/bin/python`，不重装共享环境。

```bash
PYTHONPATH=report/server/src .venv/bin/python -P -m pytest -c report/server/pyproject.toml report/server/tests -q
uv build --wheel --project report/server
```

启动须显式提供源码外数据根和固定Control地址：

```bash
REPORT_CONTROL_URL=https://staging.foundry.uniforceai.com/api/v1 \
REPORT_PUBLIC_ORIGIN=https://staging.foundry.uniforceai.com \
PYTHONPATH=report/server/src \
.venv/bin/python -P -m ai4e_report --data-root /绝对路径/report-data --port 8092
```

`REPORT_WEB_ROOT` 指向前端构建目录；未配置前端时页面返回503，不假称已可使用。进程日志禁止输出Cookie、CSRF或上游完整异常。报告元数据、快照和导出写自己的数据目录，不复用VIS数据库。
