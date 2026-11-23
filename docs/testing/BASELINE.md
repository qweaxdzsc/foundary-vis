# 功能回归基线

## Python与真实VTK

从本仓库根使用 `.venv`，测试路径已集中到 `tests/`，pyproject配置src及importlib，不注入旧backend。

```bash
uv run --no-sync python -P -m pytest tests/test_standalone_api.py tests/test_package_architecture.py -q
uv run --no-sync python -P -m pytest tests/modules -q
```

来源/上传看test_phys_sources和test_standalone_api；服务器目录边界与分页看test_server_files；配置/输出看test_vis_asset_storage和test_vis_exports；会话看test_phys_session；草稿、显示、交互、过滤和布局看其余test_phys_*；纯内核看test_vis_engine。文件表单见test_file_actions，包布局与依赖方向见test_package_architecture。用临时根和SQLite，不写用户数据。

## 浏览器资源

```bash
node --test tests/client/*.cjs
```

使用Node原生test，无React/Vitest构建依赖。interaction覆盖原视口拖动归属、手柄确认、相机导航和几何重载；workspace覆盖同源前缀、固定修订、未保存拒绝导出、失败保留和迟到响应。

## 发行包

```bash
uv build --wheel
uv pip install --target /源码外/隔离安装 --python .venv/bin/python --no-deps dist/ai4e_viz-0.1.0-py3-none-any.whl
PYTHONPATH=/源码外/隔离安装 .venv/bin/python -P -m ai4e_viz --help
```

确认wheel包含Trame Python、JS/CSS、入口和样例；从安装副本启动后再浏览器操作，不能只从源码跑。活动正式实例用的环境不覆盖。

## 浏览器与正式入口

`tests/browser/workspace.cjs`使用已准备的Playwright运行时，环境变量指定模块路径、目标地址和证据目录；不用npm工程，也不自动下载浏览器。仅操作显式隔离目标。

```bash
AI4E_VIS_PLAYWRIGHT=/已有依赖/playwright \
AI4E_VIS_TEST_URL=http://127.0.0.1:8092/workspace/ \
AI4E_VIS_EVIDENCE=/源码外/浏览器证据 \
AI4E_VIS_TEST_SERVER_FILE=验收作业/涡轮叶片.vtk \
node tests/browser/workspace.cjs
```

先验证空工作区，再经菜单浏览授权根内指定的测试文件（AI4E_VIS_TEST_SERVER_FILE为根内相对路径）、明确导入案例、独立上传中文文件，验证配置编辑失败保留、保存重开、透明PNG下载读回、实际视口录制。服务器测试文件须事先放入目标实例授权根，不用API注入绕过目录浏览。不要把mock、HTTP200或构建通过报为浏览器验收。

正式8091入口的安装/重启需当次授权。源码、隔离安装、实际进程、正式入口分别报告。Linux远程渲染、Surface LIC、跨域/WSS、生产Control/Studio和MCP分别验收，不由本地用例推定通过。原Dojo的8000/5173禁止干预。

## 历史基线与本次证据

原Dojo/旧React/旧提取测试为历史，见迁移history；不沿用为当前结果。本次迁移记录见 `docs/implementation/20261120-package-trame.md` 与验收报告。未运行、跳过和失败明确记录。

- 服务器文件成熟组件：`tests/client/server-files.test.cjs` 验证 JupyterLab只读Contents适配、分页及中文目录；`tests/browser/workspace.cjs` 在实际入口浏览组件、过滤/切根并打开原文件，保留空场景、上传/案例、保存/重开、图片/录制回归。
