# Report 实施与验证记录

用户授权设计全部阶段、独立分支实施并最终合回本地main；明确先完成代码，正式发布另行确认。Report从193核对基线`e75524b`开始，已在报告分支整合此后新增的VIS main `fe79140`。Studio从真实最新`origin/main 1ca4060f`建立`feat/report-integration`，收尾再次fetch核对main未变。用户明确覆盖UniWork阶段审批；没有修改Studio依赖、锁文件、Control生成合同、CI或发布配置，没有伪造阶段批准。

## 代码交付

- 独立Report包：任务权限、报告中心、修订/幂等、目录/预览/完整快照、运行中截至时间、多作业比较、十二列画布、撤销/自动保存、文字/科学曲线/图片/表格/视频、冻结表面三维消费者、团队模板、Agent证据校验、固定发布、五格式导出、备份恢复和GC。
- Studio提交`521cbcfb59c958ac25d606e8f0913df5dcd97d41`：任务级报告路由/宿主、隐藏保留/导航保护、主题语言、同提交viewer、既有Core/参数/指标/Dag复用、选择运行或固定修订加入报告、确认当前模型后起草及请求终态关联。
- Studio离线viewer使用构建时Ajv静态校验器，保留原Core语义校验，不加入unsafe-eval。安装器和冻结器均校验协议、clean状态、提交与HTML实际摘要。
- 独立镜像、Compose、动态nginx转发配置、只在本地生成的发布审阅包、显式apply/rollback脚本已准备。脚本做语法检查，未在193执行；没有用语法检查冒充发布或回退演练。

## 已执行检查

| 检查 | 结果与边界 |
| --- | --- |
| Report后端 | 59 passed，2项现有FastAPI/Starlette弃用warning；最后导出像素修正另跑导出相关7项通过。真实SQLite/文件/权限/事务；Control/VIS为明确HTTP替身 |
| Report前端 | 12 passed；包括全点/重复步/CSV/安全对数刻度/布局插入、慢网/重试/冲突、多作业迟到结果与Tiptap挂载不产生文档更新 |
| Report构建与契约 | TypeScript、主入口/离线双构建、后端契约重建比较、生成客户端比较、wheel构建通过；Vite现有配置/包体积提示仍存在 |
| VIS整合 | `test_package_architecture.py` 4 passed；整合保留main全部VIS代码，Report不导入VIS、不同盘库、不增加VIS运行依赖 |
| Studio必需检查 | Core check、Core test:ci 802；Studio check、lint 0 error（5 warning、56 info）；test:ci含visualization 228与Studio 1019；build通过 |
| Studio浏览器 | 报告宿主/真实viewer 4项，与Agent Shell/版本比较组合回归25项；路由/身份/通道、模型确认、匹配终态、取消；生成输入和受控HTTP夹具 |

实际命令入口：

```sh
/Users/jinzonghui/T3_working/dojo_vis/.venv/bin/python -P -m pytest -c report/server/pyproject.toml report/server/tests -q
/Users/jinzonghui/T3_working/dojo_vis/.venv/bin/python report/scripts/contracts.py --check
pnpm --dir report/web test
pnpm --dir report/web contracts:check
pnpm --dir report/web build
uv build --wheel --project report/server
# Studio在其独立分支执行AGENTS规定的六项检查，并另外运行：
pnpm exec vitest run --project browser tests/report-integration.browser.test.tsx tests/agent-shell.browser.test.tsx tests/version-compare.browser.test.tsx
```

## 真实隔离浏览器与文件

隔离入口为本机28094，生成项目/任务`p-browser/t-browser`，没有请求真实训练或修改真实用户数据。最初完整曲线场景的截图/摘要保留在`evidence/isolated-20261210`；续作证据在`evidence/code-20261210`。

- 实际UI加载三个作业，含同版本两个run，指标表独立三列。六类比较消费者均已实现；两作业对比模板在真实浏览器加入七元素、一次撤销全部移除、一次重做恢复。复杂真实科学工作流差异仍待正式集成验收。
- 外部素材拖到iframe中央曾失败，补齐原生拖动屏蔽后同路径成功。鼠标缩放标题后保存读回为8列/4行；完整内部移动、插入和所有并排组合不因此记作全通过。
- 明确生成的非对称VTP四面体通过真实vtk.js显示、字段着色、鼠标旋转与相机保存/重开；HTML以file://且浏览器断网打开，六个viewer真实rendered、三维ready，旋转前后像素变化，顶层resource列表为空。它是消费者夹具，不能代替VIS真实固定几何输出验收。
- 复制前端到源码外独立目录，按README新增note元素，真实build、UI修改正文和tone=warning、保存重开、导出HTML并本地打开通过。没有向主产品偷偷加入测试元素。
- 实际镜像内使用完整20001点、27行原生表、生成PNG与ffmpeg H264视频，运行正式Report导出门面。ZIP读回原始CSV 20001点；Office解包读回27行，视频真实探测解码/提取封面。
- 最终含同提交viewer、六类比较和三维的五格式结果、文件大小和摘要见证据JSON。PDF/Word/PPT实际经Chromium/LibreOffice输出并逐页检查；空工作流的空画布和一致参数空态为夹具预期，不代表真实复杂工作流验证。
- 长中文25段、长标题、10列长单元格宽表另作压力样例；Word全段保留，PPT18张所有行列标记读回，并逐页检查。初次PPT行高不足已修正并复验。

## 真实发现与修正

libatomic运行依赖、PPT宽表溢出、Ajv离线CSP、外部iframe拖放、Tiptap额外历史、屏幕外viewer渲染节流、WebGL打印像素丢失、Office的YAML空白截图和多来源页脚裁切均如实记录于`error.log`。不把先前“构建/ready/结构通过”算作这些场景通过。具体修复后重新运行相关检查与实际文件渲染。

`93d8bcc`修正Office逐项滚动后的真实绘制等待，并为多作业来源换行预留版面。新增集成断言读回Word/PPT嵌入图片的正文像素，旧空白文件被拒绝，修复后通过。最终实际检查PDF8页、Word6页、PPT15张，YAML第一行、三维固定图和三作业完整来源均可见；压力样例的18张PPT保留独立证据。完整下载文件在本机`/tmp/foundry-report-export-validation/final-code`，轻量结果在 [证据清单](evidence/code-20261210/summary.json)、[五格式摘要](evidence/code-20261210/exports.json)。

最终镜像为`foundry-report@sha256:b582881fcc45021e6b34d5473c4d4c5633fa703d9e101a7fbe920cee0689fd30`，OCI代码修订为`93d8bcc20244d4d8f21ed604de09f3f127445c5d`；后续仅证据/文档与本地合并记录变更。内含clean Studio `521cbcfb` viewer，HTML SHA256为`d51e76aa1959b067c398c4e4c995372df0e0ed5ebcf3e75a99524a4419f314f2`。最终wheel已在修复后重建，摘要随证据保存。隔离浏览器space已结束，28094/28095测试服务已停止。

## 尚未正式验收

1. R07–R10、R14、R19–R20：真实Control/VIS全任务资产、运行中与多成员、复杂工作流和三个版本组合，以及两仓真实端到端交接。
2. R22：真实VIS固定表面几何尚未交付；报告消费契约/存储/校验/在线离线交互已实现，整卡不能关闭。
3. R28：真实Control内容读取、覆盖范围、相对路径、多成员固定可视化四项切换条件尚未满足。对照工具已实现并测篡改/科学值，保留bridge，不自动切换。
4. R15、R17、R23–R25：完整拖放/对数轴范围/视频播放seek/跨任务模板UI/真实模型服务起草场景仍需正式逐项验收。已有单元与隔离覆盖按实际范围记录。
5. R29发布/回退组合未正式演练。R30正式发布与R31 Agent正式网页冒烟未获本次授权，不执行。
6. Studio受保护main需要Maintainer按后续流程合并，合并可能触发发布；本次保留代码任务分支，没有自动合并Studio main或推送发布。

## 本地合并与发布边界

Report本地main已通过合并提交`af177d3`纳入`feat/report-module 2bb7bba`。报告分支可达main，合并时整树与报告分支一致；相对`fe79140`的VIS `frontend/`、`server/`、`contracts/`均无差异。该次合并的报告运行代码与导出候选镜像的`93d8bcc`一致；后续局域网兼容修正另见下节。没有推送远端。

原工作区11个未跟踪设计文件已逐文件核对，与报告分支副本完全一致；合并前保留源码外完整备份并移动原目录，合并后再次逐摘要核对，未删除原稿。备份位于`/Users/jinzonghui/T3_working/.report-backups/design-before-main-20261210T181042Z`，其中`verified-copy`和`moved-original`均保留。Git祖先、父提交及文件核对事实见 [本地合并证据](evidence/code-20261210/local-merge.json)。

本地发布审阅包由`scripts/release-report-193.sh`在源码外生成，包含不可变镜像标识、同提交viewer、Compose/env/nginx候选及显式apply/rollback；不连接193。正式环境采用仍需要后续确认。

193、正式nginx、Studio和VIS容器、正式报告服务均未发布/重启。代码合并、真实上游集成、正式发布与正式网页验收是不同状态，不能把本记录解释为设计全部阶段正式验收通过。

## 局域网交互预览（2026-12-11）

按用户要求启动本机局域网预览：`http://172.16.20.203:28094/`，监听`0.0.0.0:28094`。运行当前Report源码与此前同提交viewer构建，Control/VIS边界沿已标注的受控样例；预览数据从原隔离数据复制到源码外独立目录，含三个作业、20001点曲线、指标比较与生成VTP。它不是正式数据接入或193发布。

HTTP局域网实测发现浏览器不发送Fetch Metadata，导致文件GET被拒绝。`fix/report-lan-preview`仅为GET/HEAD在缺该头时增加精确同源Referer校验，写入仍须CSRF头，现有跨站/权限检查继续执行。`test_access.py`共16项通过；实际LAN浏览器固定VTP读取200、scene ready且无错误提示。原有导出镜像与发布审阅包仍对应`93d8bcc`候选，不含本次鉴权兼容修正，正式采用前须重建。

预览运行记录及日志在`/Users/jinzonghui/T3_working/.report-preview/20261210/`，页面使用演示身份且数据明确标注样例；服务按用户要求保留运行。未修改正式服务，未动现有未跟踪的`server/uv.lock`。

## Control 与 MLflow 独立适配层接入验证（2026-12-11）

不改动 `foundry-control`，全部兼容与协议适配集中在 Report 独立适配层 `report/server/src/ai4e_report/adapters/control/`（`client.py`、`resources.py`、`monitoring.py`、`images.py`、`artifacts.py`），并补充 Report 结构化环境展示、监控状态提示与 `foundry-studio-report` 仅开发态 `STUDIO_REPORT_TARGET` 代理。

1. **单元与契约测试**：Report 后端 `contracts.py --check` 与 `pytest report/server/tests/` 共 71 项通过；Report 前端 `pnpm check`、`pnpm test`（5 文件 14 项）、`pnpm contracts:check`、`pnpm build` 及 `install-studio-viewer.py` 通过；Studio `tsc --noEmit` 与 `vitest run --project unit tests/report` 共 7 项通过。
2. **本地三进程同源代理实测**：`foundry-studio-report`（`127.0.0.1:6836`，`STUDIO_REPORT_TARGET`）+ 本地运行中的 Control（`127.0.0.1:6838`，`feat/agent-context-compact`）+ Report（`127.0.0.1:8092`）实测 `/foundry`、`/api/v1/openapi.json`、`/vis-backend/report/api/health`、`/vis-backend/report/frame.html` 与 `/studio-viewer.html` 均返回 200，无 Cookie 与无效 Cookie 分别返回 401 `login_required`。
3. **未改动最新 `foundry-control`（`origin/main` `039e3fce`）11 类快照全链路 HTTP 实测**：通过 `git archive origin/main` 在临时目录启动未改动最新版 Control FastAPI（启用 `RunMonitoringService` 与 `FoundryJobQueryService`），以真实会话 Cookie 与 CSRF 驱动 Report（`REPORT_ARTIFACT_PROVIDER=control`）跑通全部 11 类快照（`job-info`、`steps`、`environment`、`workflow-canvas`、`parameters`、`yaml`、`key-metrics`、`metric-curve`、`monitor-image`、`artifact-image`、`table`），验证版本 `description` 透传、`/details?section=environment` + MLflow `runtime_tags` 合并、双页 `metric-history`、双页 `/artifacts`、`+step+` 与 `%step%` 图像命名兼容及缺失 `images/` 目录 404 容错，以及无凭据 401 与错 CSRF 403 拒绝。
4. **Staging 实时契约与 TLS 转发验证**：`https://staging.foundry.uniforceai.com/api/v1/openapi.json` 与 `foundry-control origin/main`（`039e3fce`）路径零差异，Report 适配层调用的 17 个 Control/MLflow/`job-query/1` 端点及 5 个核心响应模型 100% 匹配；Report 直连 `https://staging.foundry.uniforceai.com/api/v1`（`trust_env=False` 绕过系统代理）TLS 转发探针返回预期 401 `login_required`。注：在线 Staging 账号登录实测因提供的账号密码返回 401 且二次凭据输入超时未完成，待提供有效 Staging 登录凭据后即可执行只读在线 MLflow 实数据回放。

## Control 中转接入 VIS 全格式可视化资产验收（2026-12-11）

按已批准的三卡方案完成 VIS 任务共享与内部中转、Control 无状态中转（独立分支 `feat/vis-relay`，基于 `origin/main` `039e3fce`，隔离 worktree `/Users/jinzonghui/T3_working/foundry-control-vis-relay`）以及 Report 后端/前端解耦接入，并完成真实三服务 HTTP 联调：

1. **VIS 侧 (`dojo_vis/server`)**：任务共享目录 `tasks/<project>/<task>/visualizations/` 写入 + 旧个人目录只读回落合并、任务共享工作区（`visualization_id="workspace"`）纳管、同管线 `scene3d` 表面导出（输出符合 `GeometryScene` 契约的 `scene.json` 与 ASCII 无压缩 `.vtp`，500 万点预算保护）及 6 个受 `x-control-token` 保护的 `/api/internal/projects/{project_id}/tasks/{task_id}/visualizations...` 接口。验证：`pytest` 41 项全过，`scripts/contract-check.py --check` 通过。
2. **Control 侧 (`foundry-control` `feat/vis-relay`)**：新增 `src/foundry_control/visualizations/` 客户端、模型与中转服务，挂载 6 个 `/api/v1/foundry/projects/{project_id}/tasks/{task_id}/visualizations...` 路由；任何具备任务 `view` 权限的成员（含已归档项目 `can_edit=False` 只读成员）均可列举、查看、触发 `POST .../exports` 按需渲染与流式下载（强制 `Content-Security-Policy: sandbox` 与字节上限），未配置 `CONTROL_VIS_BASE_URL` 时降级 `{"status":"disabled","items":[]}`。验证：`pytest` 9 项通过、`scripts/check_boundaries.py` 一致、`ruff check/format`、`pyright` 0 错、`flake8` 0 错、`pylint` 10.00/10、`openapi.json` 重新生成一致。
3. **Report 侧 (`dojo_vis/report`)**：新增 `ControlVisualizations` 适配器与独立配置 `REPORT_VISUALIZATION_PROVIDER`（默认跟随 `REPORT_ARTIFACT_PROVIDER`），支持 `png` / `scene3d` / `mp4` / `webm` / `csv` / `png_sequence` 已有成品零重复复用与按需触发导出及 SHA-256 核验；前端 `MaterialBrowser` 增加可视化导入格式选择、已有成品标识与未启用告警，`Library` 按固定资产修订匹配磁贴，`ElementView` 增加多帧 `png_sequence` 帧切换器。验证：后端 `contracts.py --check` 与 `pytest` 74 项通过；前端 `tsc --noEmit`、Vitest 17 项、`pnpm contracts:check` 及线上/离线构建通过。
4. **真实三服务 HTTP 端到端联调（隔离临时目录与端口，未触碰既有运行服务）**：启动真实 `ai4e_viz`（`:18091`）、`foundry-control feat/vis-relay`（`:16838`）、`ai4e_report`（`:18092`，`REPORT_ARTIFACT_PROVIDER=control`、`REPORT_VISUALIZATION_PROVIDER=control`），验证：
   - 匿名 401、非成员 403/404 拒绝；
   - 任务成员经 Report 目录同时发现任务共享可视化（`viz-shared`）、历史个人目录回落（`viz-legacy`）与任务工作区（`workspace`）；
   - 首次 PNG 固化经 Control 触发 VIS 无头渲染成功、`POST /preview` 命中已有 PNG 返回缩略图、第二次 PNG 固化零重复导出复用同一 `export_id`；
   - `scene3d` 固化通过 Report `GeometryScene` 严格校验并读回完整 `.vtp` 网格（23,282 B），且首次联调实测捕获并修复了 `camera_spec` 附加 `clipping_range`/`view_angle` 与 `GeometryCamera` 严格契约的字段差异；
   - 归档项目后只读成员（`capabilities.edit.allowed == False`）仍可经 Control 触发 `viz-legacy` 按需 PNG 渲染并流式下载带沙箱头的 PNG（14,579 B）。

### 可视化成品只读导入（2026-12-13，本地联调）

本节取代前文报告端选择输出格式并按需触发渲染的行为。VIS 保留独立的导出能力。Report 只列出当前修订已成功且具备相应文件清单的输出，每份输出单独一项。选中后保存 visualization_id、revision 和 export_id。预览与固化按原身份获取并校验文件；成品消失、类型不匹配或旧来源存在多个匹配时提示重选，不触发新渲染。已保存快照可直接重开。临时 vis_bridge 路径仅消费 PNG，依赖 VIS 的 include_exports 目录选项。

- 本地 Report 后端与 VIS 中转测试共 76 项、前端 18 项通过，契约检查、类型检查及构建通过。
- CAE 工况 001 使用当前作业已有的压力场 PNG、速度场 PNG 与压力场 VTP。录制覆盖按类型筛选、跨筛选多选、批量放入报告、保存和交互旋转，5 幕通过。录制窗口内 VIS 端记录 15 次 GET、0 次 POST。
- 独立会话重新读取报告，经 Control 逐项比对三份快照的成品身份及文件摘要，21 次 HTTP 请求均成功。仅本地开发服务验证，未发布。

## 2026-12-14 · CAE 历史作业与环境留存

### 来源边界

- 原归档对应 `prj_dh2bv8g6 / tsk_rq7jex01 / v1-r2 / run_3065dxrpfh`。同步包中该作业的 112 个文件与本地映射逐个比对 SHA-256，112 个一致。运行报告只含 ok、run_dir 和 outputs。候选 staging Control 未登录读取返回 401，独立核验脚本另遇连接失败。没有确认原 Control 的保存状态。
- 本地映射为 `prj_44j3e9jg / tsk_vis_runs / v2-r1 / run_3065dxrpfh`。固定编译和修订均无节点，缺参数、编译 YAML 和步骤，原计算环境查询 409。只展示本地 MLflow 的四条监控记录、21 点残差曲线及已保存 VIS 压力场图片。没有把监控记录推算成作业用时，也没有回填模板或复跑。
- 联调报告 `rpt_9154215b72c14718841fb5cc87b1baa9` 含 9 个元素。重新登录后通过 Studio 打开，改名仍保留。旧稿 `rpt_0b200b9ed462459c88b46276f27b118d` 仍有 5 个元素。导出 HTML 在 Chromium 断网打开，9 个元素就绪，未发出外部请求。
- 隔离报告使用 Studio 多几何 CAE 模板和测试步骤。使用模拟 Compute 接口，经真实 Control 采集器、数据库、作业详情 HTTP 读回两次执行摘要。将该响应作为独立 Report 浏览器测试的固定上游输入，禁用实时详情。下载服务导出的 HTML 后断网打开，两个阅读器都有渲染回执，五节点、source_from_inputs=true、六条用时、CPU 和 CUDA 均可读，未发出外部请求。该演练分两段执行，未连接真实集群。

### 版本与验证

- Control 分支 feat/vis-relay 基于 b19069fc，接口提交 3137b864。升级、回退、再升级使用隔离 PostgreSQL 和 SQLite。采集仅登记开启开关后新建的可提交作业。每轮最多 4 项，租约 3 分钟，失败最多尝试 5 次，至多返回 64 次执行，超过标记 partial。关闭开关后留存仍可读。未迁移局域网 Control 数据库，运行中的旧 Control 仍提供原有转发。
- Studio 分支 feat/report-latest 合并 c6f4366c，按本地 Control 候选契约生成 152 个操作、279 个结构。阅读器由干净提交 c801b2d4 制作，协议 1。后续提交只增补浏览器断言。Compute 在 origin/main 9cc4988c 上核对运行查询协议，未改工作区。VIS 分支 feat/cae-report-evidence 已包含远端 main 9cfb6a6。
- Control 161 项，Report 后端 78 项、前端 24 项，Studio 单元 20 项、Chromium 4 项，VIS 32 项均通过。Report 契约检查、前端构建、Studio 构建和阅读包摘要校验通过。回放包含本地 5 幕、隔离 5 幕和 7 条环境接口测试请求。
- 本地交付范围为联调 Report 和 Studio 阅读器。正式部署前需按目标环境先升级 Control 到 0028_run_environment，核对同源 Compute 实测响应后再启用 CONTROL_RUN_ENV_CAPTURE_ENABLED，按已合入提交重新同步 Studio 契约。未推送、未发布、未启用共享集群采集。

## 2026-12-14 · 报告工作流共用 Studio 主画布

- Studio `feat/report-latest` 提交 `2e4ad5a0` 在工作流目录增加 `ReadOnlyCanvas` 只读装配入口。直接使用主编辑器的 FlowGram 画布、节点、端口、命中和连线渲染。删除了版本比较图为报告增加的 fullGraph 模式。节点有重叠时沿用历史修订回放的显示偏移，避免改写快照。
- Report 只负责画布区域尺寸。在线调用宿主的 `/embed/viewer.html`，冻结使用同一次 Studio 构建的离线资源，HTML 内嵌一份阅读器。验证时包大小为 3,021,732 字节，SHA-256 为 `8e39c0b00c2f268288a7a02a15301771d986cfc48a9ef6623ac9f108b1aa616c`。线上代码与离线文件没有运行期更新连接，部署时应使用同一次构建的两个产物。
- 使用五节点多几何 CAE 模板生成隔离草稿，由真实 Report 下载 HTML。在线和断网读取均为 5 个 Studio 节点和 4 条边。验证了变更缩放、适配视野、点击节点查看参数和缩窄窗口，断网浏览器请求外部资源 0 次，页面错误 0 条。局域网 Studio 开发入口另用英文深色模式读取该固定模板。历史作业缺少工作流，未给旧稿塞入示例。
- Studio 阅读器 Chromium 4 项、Report 前端 24 项和两个构建通过。扩大到 Studio 编辑器测试后有 9 项浏览器用例首次失败，单独串行重跑剩余 1 项缩放快捷键断言失败。另有 9 个 binding-viewport 场景失败，涉及缺少 agent_chat_list、model_endpoint_list 模拟接口，以及测试指定缩放值与编辑器打开时自动居中不一致。剩余失败在改动前提交 05b94575 同样复现。

## 2026-12-14 · Studio 升级同步

[分仓方案和验收](studio-canvas-sync.md)记录了两个真实构建间的升级过程。Studio `a98b3340` 的在线页与离线清单提交一致，SHA-256 为 `43f29ab3c4ef8fb988cc23079b5a1f4c1f80945564f7eed2268c4501dc68599f`。本地 Report 已启用按需同步。在仍装有旧包的情况下，通过局域网导出、下载并断网打开 CAE 历史报告，读回当前 Studio 版本。旧发布保留原阅读器。未推送或部署到共享环境。
