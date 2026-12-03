# 功能回归基线

## Python与真实VTK

从仓库根使用既有`.venv`，不重装环境。后端测试在`server/tests`，根pytest配置只指定`server/src`和importlib。

```bash
uv run --no-sync python -P -m pytest server/tests -q
```

- `test_standalone_api.py`：真实HTTP/worker、授权来源、固定修订、失败原子性和真实TLS/WSS握手。
- `test_package_architecture.py`：标准wheel、模块依赖方向、无旧UI与空.context。
- `modules/test_headless_workbench.py`、`test_headless_equivalence.py`、`test_headless_parity_remaining.py`：统一命令、防重、默认值、旧科学数值/显示/事务等价。
- `modules/test_render_runtime.py`、`test_local_display_serializers.py`：真实WSLink、数组、逐视图窗口、相机和注记。
- `modules/test_cfd_acceptance.py`：三维圆柱体场逐顶点切面/等值方程、皱折范围、剖切半空间、速度压力采样、流线积分和创建显示事务。
- 其余`test_phys_*`、`test_vis_*`与`test_server_files.py`：独立Scene/VTK、读写、来源、导出和目录权限。

旧Trame工作台及其专用client测试已经退役。纯VTK、Scene/layout和TLS/WSS门禁保留；不能以减少测试条数解释功能完成。逐函数迁移和退役前后测试ID见[旧测试映射](../implementation/20261124-react-workbench/legacy-test-map.md)。测试仅使用临时运行根、SQLite与受控夹具，不写用户数据。

## React、类型和统一契约

Node 24、pnpm 11.9.0，依赖按`frontend/package.json`及锁文件；生成类型不手改。

```bash
pnpm --dir frontend test
pnpm --dir frontend check
.venv/bin/python -P scripts/contract-check.py --check
pnpm --dir frontend contracts:check
pnpm --dir frontend build
```

前端组件/协议适配测试使用明确替身边界，不代表真实VTK/GPU验收。完整UI行为入口见`frontend/tests/README.md`。契约检查不覆盖快照；确有接口变化才评审后执行`--write`及`pnpm --dir frontend generate`。

## 独立发行包与宿主

```bash
uv build --wheel --project server
uv pip install --target /源码外/隔离安装 --python .venv/bin/python --no-deps server/dist/ai4e_viz-0.2.0-py3-none-any.whl
PYTHONPATH=/源码外/隔离安装 .venv/bin/python -P -m ai4e_viz --help
pnpm --dir frontend pack --out /源码外/foundry-vis.tgz
```

wheel包含统一业务、Trame渲染协议、入口和显式案例，不包含旧trameUI；API直连`/workspace/`及子路径明确503，React静态入口负责页面。源码外安装后启动独立API，配套实际构建的静态入口执行浏览器验收，核对安装路径/文件摘要。宿主例子复制到临时目录，安装实际tarball，验证共享单一React、替换transport、改Slice、插入Clip、保存导出PNG及owned/borrowed卸载；不修改Studio或共享.venv。

## 真实跨端浏览器

已有Playwright运行时由调用方指定，不自动下载浏览器。夹具生成只写显式隔离目录，参考`Temperature=x+2y+3z+t`、`Velocity=(-y,x,.25)`，含静态VTK、三帧PVD、双块VTM及中文目录。夹具不是NAS/OSSFS2实测。

```bash
.venv/bin/python -P tests/browser/make-fixtures.py --output /源码外/本次夹具
AI4E_VIS_PLAYWRIGHT=/已有依赖/playwright-core \
AI4E_VIS_TEST_URL=http://127.0.0.1:5194/workspace/ \
AI4E_VIS_FIXTURES=/源码外/本次夹具 \
AI4E_VIS_EVIDENCE=/源码外/本次验收 \
node tests/browser/acceptance.cjs
```

整链顺序运行样机、科学数值、文件/时序/输出、真实交互、细节和生命周期六组，每组报告实际断言，失败不掩盖其余组；生命周期额外断开真实事件WS，验证重连补快照及后续脚本变更继续显示。执行前后锁定源码/构建摘要。另运行`react-boundaries.cjs`验证Local录制、真实慢输出取消、LIC连接失败精确补偿、缺帧保留、临时预览隐藏及输出GET瞬断恢复；`react-host.cjs`针对实际tarball宿主独立运行。

测试业务动作来自可见UI，API用于回读自己测试会话的权威结果；故障注入只精确中断目标连接，单独标出预期错误。所有自建会话finally清理。云图、Isosurface、Contour分别验，Probe/线采样/图表/表格/CSV逐值对照。六手柄必须是成功响应、草稿参数确实变化、正式修订不变；也验证平面可见时轨道/滚轮不回弹。

真实视口要检查中央科学模型像素，不能只看色标/轴或ready。LIC隐藏其他对象后核对实际纹理。PNG/RGBA、CSV、三帧序列、MP4、Local及Remote WebM均下载读回/解码；输出到独立证据子目录，避免同名文件覆盖前次证据。

三维分析及显隐复核使用 `tests/browser/make-cfd.py /源码外/夹具目录` 生成圆柱绕流解析体场（不是Navier–Stokes求解结果），再在只允许该目录的自有context上运行 `react-cfd.cjs`。该脚本分别执行Local和Remote：每个分析结果单独显示、眼睛隐藏至空画面并恢复；三轴和三旋转环必须按住连续回执，不能用一次短拖动代表持续交互；拖动期间正式修订不变，应用后才核对新几何。Probe和线采样核对解析真值及自动表格/图窗。设置 `AI4E_VIS_TEST_URL`、`AI4E_VIS_EVIDENCE` 与既有 `AI4E_VIS_PLAYWRIGHT`；默认两模式，也可显式 `AI4E_VIS_MODES=local` 或 `remote` 分层验证。保留失败报告，后续通过另建证据目录。

LIC与Local往返的方向标记回归使用 `tests/browser/react-lic-axis.cjs`：真实服务器文件打开后，依次验证LIC显示、隐藏回Local、恢复表面、鼠标旋转及再次LIC隐藏。坐标轴保持开启，读取实际vtk.js相机核对平行投影、尺度与方向，并测标记区域蓝色占比，不能靠隐藏坐标轴通过。`frontend/tests/synchronization.test.ts`同时以真实vtk.js相机复现同ID重建时的全局一次性初始化遗漏，验证补偿只作用于方向标记。验收环境变量与上述真实浏览器用例相同。

XYZ与采样控件的定向浏览器入口为 `tests/browser/react-preview-controls.cjs`：使用自有context，允许目录内含 `cylinder-flow-3d-volume.vtu`。逐项验证双模式四类种子形状及真实采样点像素、显式刷新与隐藏、Probe两个复选框/唯一应用组/字段子集及空选择、线段仅预览与应用后真实取样、已应用种子替换、保存重开。只记录精简指标，不保存几何回执。`react-lic-axis.cjs`可用 `AI4E_VIS_CFD_FILE` 指定同一授权目录内的体网格文件名。

## 实际采用与证据边界

87项的实现、组件/后端/浏览器与剩余子边界见[功能状态](../implementation/20261124-react-workbench/feature-status.json)及[实施回执](../implementation/20261124-react-workbench/README.md)。不能由构建通过批量填写passed。

正式8091/193的安装、重启及会话回收须本次授权，源码、隔离安装、实际进程和正式入口分别报告。实际发布和Agent自己操作正式页面是两项门槛。未运行、跳过、失败不计通过；Linux阴影、NAS/OSSFS2现场、可信TLS/DNS、生产Control/Studio和MCP各有独立边界。原Dojo的8000/5173禁止干预。

2026-11-25：`react-input-seeds.cjs`在候选及正式8091各10项通过，覆盖系统剪贴板粘贴路径、官方Shadow DOM筛选输入、逐键负数/小数、无效中间态阻止应用，以及四类已应用种子的Local/Remote完整显隐和刷新。后端相关121项、前端全量165项通过，详见[修复记录](../implementation/20261125-input-and-seed-visibility.md)。


2026-11-25：相机实时联动入口`tests/browser/react-live-camera.cjs`，设置`AI4E_VIS_TEST_URL`、`AI4E_VIS_EVIDENCE`、`AI4E_VIS_CFD_FILE`及既有Playwright路径。四种Local/Remote组合各验旋转/平移/缩放及右窗反向旋转，另验关闭联动；必须在鼠标仍按住时读到至少两个不同中间姿态、两窗完整相机一致、目标模型像素已变化且科学revision不变，不能用松手后的最终一致代替。候选和正式8091各17项通过；前端全量173项及追加客户端定向9项、后端相关58项、契约和构建通过，详见[修复记录](../implementation/20261125-live-camera-link.md)。
