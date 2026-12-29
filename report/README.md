# Foundry Report

独立的任务科学报告，前端在`web/`，后端在`server/`。不导入VIS、不直连MLflow/Compute、不挂载作业目录。目标和逐卡状态见[实施方案](../docs/report/implementation-plan.md)、[任务卡](../docs/report/task-cards.md)、[实际验证](../docs/report/verification.md)。代码、隔离验证、真实上游和正式发布分别记录。

## 开发与独立构建

本仓库使用已有Python3.12环境。worktree复用原仓库`.venv`的绝对路径，不运行`uv sync`或重装VIS。Node24、pnpm11.9.0仅用于报告前端。

```sh
/Users/jinzonghui/T3_working/dojo_vis/.venv/bin/python -P -m pytest -c report/server/pyproject.toml report/server/tests -q
pnpm --dir report/web check
pnpm --dir report/web test
pnpm --dir report/web build
uv build --wheel --project report/server
```

启动时显式提供源码外、独占的POSIX数据根，固定Control地址与公开origin。数据根不得放在对象存储上；SQLite实例使用文件锁，不能两个写入进程共用。服务读取`REPORT_WEB_ROOT`，缺构建时明确503。

```sh
# 连接 staging Control（注意必须包含 /api/v1 前缀）
REPORT_CONTROL_URL=https://staging.foundry.uniforceai.com/api/v1 \
REPORT_PUBLIC_ORIGIN=https://staging.foundry.uniforceai.com \
REPORT_WEB_ROOT=/绝对路径/report-web \
PYTHONPATH=report/server/src \
/Users/jinzonghui/T3_working/dojo_vis/.venv/bin/python -P -m ai4e_report \
  --data-root /独立数据盘/report --host 127.0.0.1 --port 8092

# 本地三方同源联调：Control(6838) + Report(8092) + Studio(6836)
# 1) Report 后端：REPORT_CONTROL_URL=http://127.0.0.1:6838/api/v1 REPORT_PUBLIC_ORIGIN=http://127.0.0.1:6836
# 2) Studio 开发服：STUDIO_CONTROL_TARGET=http://127.0.0.1:6838 STUDIO_VIS_TARGET=http://127.0.0.1:8091 STUDIO_REPORT_TARGET=http://127.0.0.1:8092 pnpm local
```

生产配置示例在`deploy/report.env.example`。凭据来自当前HTTP请求且只在内存转发，不写配置、快照、导出或日志。`REPORT_ARTIFACT_PROVIDER`与`REPORT_VISUALIZATION_PROVIDER`可独立配置（默认均为`vis_bridge`，后者未设置时跟随前者）；切为`control`后，可视化列表、缩略图预览、已完成成品的只读导入（`png`/`scene3d`/`mp4`/`webm`/`csv`/`png_sequence`）均经Control公开中转路由完成（需在Control配置`CONTROL_VIS_BASE_URL`与`CONTROL_VIS_CONTROL_TOKEN`，并与VIS的`AI4E_VIS_CONTROL_TOKEN`一致）。导入按固定修订和 export_id 标识成品；不再由报告创建 VIS 导出任务。默认的 `vis_bridge` 由 Report 带当前用户授权直接请求 VIS，无需 Control 主动访问 VIS。运行中只取当前能读到的内容，明确不可读与截断，不填造结果。

## 工作区资产与离线阅读

先部署支持 `include_assets` 及工作区表面和数据接口的 VIS，再部署 Report。选择“可视化资产”可查看任务自动保存的工作区和命名配置，含当前作业及任务共享的源网格、派生节点和数据文件。也可以从“作业产物”直接选择网格。旧 VIS 可继续列出已有 PNG，升级前无法读取工作区对象。

导入网格或切面会固定所选对象的表面、字段和视角，无需在 VIS 另存或导出。已有快照不会自动追随工作区修改。三维单对象支持切换标量字段、查看色条、设置背景、旋转、缩放、切换视角和还原相机。离线文件内嵌 VTP，在支持 WebGL 的浏览器中阅读，不提供重新计算切面或修改源工作流的能力。

搭建、预览和离线版均可放大元素，弹窗支持缩放、还原和关闭。参数表只有一个纵向滚动区，全局引用显示为 `global.cpus`。新画布工具随 Studio 共享阅读器构建发布。

## 数据分析与 Agent 工具

在搭建页打开“数据分析”，从当前作业的 MLflow 指标、已导入的表格或画布已有快照建图。将指标拖到已有曲线图上可增加系列。表格在右侧指定分类列和数值列。多作业堆叠需要采样对齐，含非正值的序列请使用线性轴。

使用左栏图表缩略图添加元素。先选图时可补选数据，先选数据时可直接拖入图表。右栏“快照指标”仅筛选当前快照，“更换上游指标”会重新取数。

拖动顶部手柄移动图表，拖动右下角调整尺寸。在坐标图内按 Ctrl 滚轮缩放、拖动平移，或框选区间。点击“保存当前视野”才会把范围写进报告，原始快照不变。右侧“高级配置 · Option”接受样式和坐标轴等 JSON 配置，例如 `{"series":[{"lineStyle":{"type":"dashed","width":3}}]}`。数据由快照提供，不接受脚本、外部图片和自定义数据。

HTML 与 ZIP 内的离线报告保留交互。PDF 使用 SVG，Word 与 PowerPoint 内嵌 SVG 和兼容用的 PNG，不能在 Office 里编辑系列数据。

报告保存后，可打开“Agent 工具”查看本报告的 MCP 目录、校验编辑命令并确认写回。编辑器内的工具操作支持整批撤销。详细接入方式见 [报告工具接口](agent-tools.md)。

## Studio共享viewer

工作流画布通过 Studio 的 `ReadOnlyCanvas` 适配固定快照，挂载与编辑器相同的 `CanvasWorkbench`。只读会话接收固定文档，节点发生重叠时复用修订回放的位置避让逻辑，快照坐标不变。支持整理、仅显示原子、缩放和平移、小地图导航、节点搜索和关系定位。节点选中时打开 Studio 右侧面板，可查看参数、绑定、端口及同次编译的 YAML，不挂载编辑目录。画布新快照只保留摘要核验成功且脱敏后的 YAML。旧快照未保存该信息时仍可查看画布，面板不从其他修订补取。`VersionCompareDag` 只供版本比较使用。Report 负责传递内容和分配显示区域，画布内核由 Studio 维护。

[画布同步方案与验收](../docs/report/studio-canvas-sync.md)记录分仓改动、版本时序和回退方式。正常部署只需一次安装支持同步的 Report。之后由 Studio 同一次构建发布在线入口 `/embed/viewer.html`、清单 `/studio-viewer.json` 和离线单文件 `/studio-viewer.html`。在线草稿重新打开后跟随 Studio。新发布或从草稿导出时，Report 向 Studio 核对清单，仅在缓存缺失或版本变化时取包。旧发布及离线文件保留原阅读器。Studio 不可达或校验失败时，相关新导出明确失败。

默认读取 `REPORT_PUBLIC_ORIGIN`，要求 HTTPS 或同机回环地址。局域网 HTTP 联调让浏览器继续访问原局域网地址，同时在 Report 服务端设置 `REPORT_STUDIO_VIEWER_ORIGIN=http://127.0.0.1:6836`。开发服仅提供与当前干净提交匹配的 Studio 构建，修改 Studio 后执行常规构建。服务端请求不携带用户凭据，网关须允许 Report 直接读取这两个静态文件。

仅隔离安装使用 `REPORT_STUDIO_VIEWER_ORIGIN=installed`，先构建 Report 前端，再显式安装离线包。

```sh
python3 report/scripts/install-studio-viewer.py \
  --html /Studio构建/dist/studio-viewer.html \
  --metadata /Studio构建/dist/studio-viewer.json \
  --web-root /Report构建/dist
```

`--allow-dirty`仅用于明确的安装排障；正式冻结仍拒绝dirty构建。在线宿主提供`/embed/viewer.html`，Report入口为`/vis-backend/report/frame.html`，任务路由由Studio持有。消息只含公开任务身份和选定意图，不含Cookie/CSRF或任意服务URL。包含工作流/差异的报告缺少正确viewer时拒绝导出。

基础镜像：`docker build -f deploy/Dockerfile.report -t <镜像> --build-arg REPORT_REVISION=<提交> .`。同步模式直接使用基础镜像。仅隔离模式把已校验的viewer两文件放在独立构建上下文，使用`deploy/Dockerfile.report-viewer`和`--build-arg REPORT_BASE=<不可变基础镜像摘要>`组成候选。镜像仅含报告、Chromium、Office导出和必要媒体/字体依赖，不含VIS服务。

## 用户如何编辑与扩展

编辑时，左侧已导入的 MLflow 和 VIS 素材旁有刷新按钮，只更新当前作业的素材信息和预览。画布上的刷新按钮按该元素绑定的作业重新取数，保留标题、排版和展示设置。监控图像默认取最新步，已指定步数的图像仍取该步。VIS 只更新可确认属于同一对象的修订。旧工作区中仅保存序号的文件跨修订时需重新选择。刷新失败保留原快照，发布记录与已导出的文件保持不变。

画布十二列；设置修改展示参数，刷新才重新固化科学数据。对比元素右侧可替换已加载作业、选择基准/参数参照与指标优劣；失败保留旧成功快照。批量模板、整份刷新及Agent建议接受各有一次撤销边界。模板只保留结构及逻辑选择器，目标任务重新取数；媒体需重新选择或上传。

真实扩展示例在`examples/note.tsx`：复制为`web/src/elements/note.tsx`，在`registry.ts`导入并调用`defineElement(noteDefinition)`。新增元素通过`View`消费自身设置、`Settings`发出统一编辑命令、`initialSettings`设置初值。`local:true`表示不要求科学快照，`exportKind:'text'`表示Office使用`settings.content`中的原生文字。修改`tone`选项即可改变提示样式；新增科学输出须通过公开快照门面提供，不在View取网络数据。

```ts
import { noteDefinition } from './note'
// 保留所有原登记，在文件末尾插入：
defineElement(noteDefinition)
```

重新执行前端build会生成`element-types.json`，后台以部署目录的登记清单判断扩展，浏览器不能自行声称本地类型。复制目录已实际完成构建、编辑、参数修改、保存重开和下载HTML读回，证据见验证记录。新增非文字导出能力需扩展Office映射并实际打开文件验收。

## 导出、备份与清理

五种导出格式均固定到发起导出时的修订。下载后不会跟随上游数据或草稿的变化。详细策略、开源参考、兼容性和本地验证见[画布导出实验](../docs/report/export-layout-experiment.md)。

| 格式 | 使用方式 |
| --- | --- |
| HTML | 单文件保留曲线、Studio 工作流和三维视角。离线三维需要浏览器支持 WebGL。 |
| ZIP | 解压后从 `index.html` 打开报告或下载指定元素的数据。包含原始点 CSV、常规表格、已核验的 YAML、快照、引用媒体、视角和摘要。范围限于报告引用的内容。归档 v2 的 `report.json` 通过 `media_paths` 定位资源。 |
| PDF | A4 自动分页，曲线和工作流使用矢量图。支持 FitR 的阅读器可点击索引放大节点、点击画布返回整页。三维保留保存视角。长参数、配置和指标明细按需放入可跳转的附录。 |
| Word | 以原生段落、表格、内部书签和代码组织内容。同排图并列。放大文档可查看工作流。节点旁的“参数”链接定位到同作业、同工作流的参数表行。 |
| PowerPoint | 按章节、同排和说明关系组合成 16∶9 幻灯片。可编辑的 XY 图保留真实步号，不适合转换的曲线使用静态图。长技术内容见演讲者备注。放映时点击主节点或索引打开隐藏详情页，点击返回链接或节点图回到总览。支持 Morph 的阅读器可按同名对象切换，旧版使用标准缩放或直接跳转。前 4 个三维场景尝试生成相机转动短片，保留静态海报。 |

导出工作流时，Report 从冻结的 Studio 读取节点边界、文本和实际连线路径，统一为 SVG。仅 Office 在图片部件中附带兼容 PNG。节点数量或身份不匹配、缺线、预览空白会中止导出。空工作流显示缺失说明。图中保留全部节点，定位索引与 PPT 详情优先取前 10 个原子，无原子时取前 10 个节点。只有报告同时包含匹配的参数表且节点名唯一时，才提供参数链接或详情值。缩放和链接支持因阅读器而异，完整的 Studio 交互请使用 HTML。

必要的快照、Studio 回执或 WebGL 视图未完成时，导出失败。视频功能取决于编码和播放环境，完整三维操作保留在 HTML。

```sh
ai4e-report --data-root /data/report backup --output /backup/report-唯一时间.zip
ai4e-report restore --archive /backup/report-唯一时间.zip --target /data/report-restored
# 停止本实例后，用同一配置执行；30天宽限及最后引用规则仍生效。
ai4e-report --data-root /data/report gc
```

备份输出必须在数据根外且尚不存在；恢复只允许新目录，并逐摘要校验。发布和导出引用、复制共享快照、撤销宽限均参与清理，Control不可用或403不推断任务已删。维护不读取VIS私有存储。

## 提供方对照与发布准备

`python3 report/scripts/provider-parity.py bridge.zip control.zip --output parity.json`核对真实导出包的清单、所有字节摘要和完整科学值。工具不切换来源；全任务、多成员、运行中和固定修订的真实上游四项条件未满足前，保留bridge。

`scripts/release-report-193.sh <新输出目录> <镜像摘要> [隔离安装的viewer目录]`只生成本地审阅包，不访问193。`report/release/apply.sh`和`rollback.sh`为另行授权后在目标机器显式执行的容器更新/备份恢复脚本；网关和Studio更新仍需配套发布审核。两种本地审阅包均已检查，未在193执行。正式发布及Agent正式网页冒烟是两项独立验收，不能以本地测试替代。
