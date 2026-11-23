# Dojo 三维物理场工作台

从AI4E_Dojo的ai4e-viz提取的独立VIS单包，保留完整Trame/VTK工作台与必要上传、读取、配置和显式输出。不依赖Dojo其他Python包，不移入Compute，不将Compute代理作为新接入必经层。

## 启动

```bash
uv run --no-sync python scripts/service.py start
```

默认打开 http://127.0.0.1:8091/workspace/ 。同一命令的status/stop只管理本实例。安装和启停见 [STANDALONE.md](STANDALONE.md)，运行数据默认在相邻dojo_vis_data，不写原Dojo。

## 前后端

完整界面位于 `src/ai4e_viz/trameUI/`，包括导入、配置编辑、保存、打开、导出和录制。FastAPI提供唯一 HTTP/WS 入口，service在每个工作进程中装配Trame与VTK；没有独立 frontend 工程。

Studio后续只负责JS宿主适配，Control交接授权和结果上下文。VIS独立安装、发布与运维；生产宿主协议与MCP尚未实施。

工程目录为dojo_vis，发行名ai4e-viz、导入名ai4e_viz。保留原有模块优先、轻量DDD、六节PRD与中文代码文档规范。

## 开发导航

- [AGENTS.md](AGENTS.md)：长期入口、范围、工具和验收纪律。
- `.context/`（已清空，当前直接查源码）：不生成索引，直接用rg查源码。
- [架构正文](docs/architecture/architecture.md)：设计、当前与目标。
- [PRD规范与模块](docs/PRD/README.md)：长期产品功能。
- [测试基线](docs/testing/BASELINE.md)：真实用例与分层验收。
- [规范迁移记录](docs/migration/dojo-docs-migration.md)：来源、改写和Git初始化。
- [代码提取记录](EXTRACTION.json)：原始代码来源，历史记录不回写。
