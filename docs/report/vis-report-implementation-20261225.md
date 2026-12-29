# VIS、Report 与 Compute 内部实施计划

2026-12-25　评审稿 · 对应联调反馈单 A1–A5、P1–P5 · 尚未实施本轮新增项

**首个交付目标**是让执行端在浏览器关闭时，用两个 CAE 作业生成一份可复查的报告。报告中有两条 MLflow 曲线、一个可交互切面和来源版本。执行端能发现排版问题、局部修正、导出，用户重新打开页面后能看到同一修订。中途断线不会重复创建切面，取数失败不会替换原图。

## 1　实施顺序与责任

| 顺序 | 我方交付 | 依赖与退出条件 |
| --- | --- | --- |
| ① 立即开始 | AUTH-01 两端核验适配测试，VIS-01–VIS-02 只读与可靠保存，REP-01–REP-02 作业绑定与成组刷新，CMP-01 产物回归 | 并行使用本地 Control 替身。真实 VIS、Report 和测试产物跑通首次制图、断线重试和整组失败。可独立评审 |
| ② 补齐操作闭环 | VIS-03 取图与成品，REP-03 检查修正，REP-04 续做与下载 | 先把 V45 交互切面入稿跑通。独立视频或图片下载可以后交付，未完成前不对外宣称支持 |
| ③ 真实联调 | INT-01 用正式契约替换测试响应，按 VIS、Report 顺序启用试点 | Control 确认执行位置、A1–A5、读取白名单及受保护链路。通过第 6 节才开放对应工具 |

**改动范围。** VIS 和 Report 当前位于同一 Git 项目的两个工作树。VIS 在 `feat/vis-delegated-auth-20261224`，Report 在 `feat/report-inspect-refresh-20261224`。先分别保留既有未提交改动，按下列目录拆提交，集成时合并两边再跑跨服务测试。Compute 只做回归。Control、Studio、MCP、GitOps 由相应维护方负责，本计划不改这些仓库。

**当前起点。** 本地已有两端委托原型、Report 五个原生方法、局部渲染与网页成组刷新。前次用真实 Report 和 VIS 应用、Control 替身及临时 Compute 目录验证过 CSV 固化、撤权后拒绝再取源、已授权报告仍可读原快照。该证据未覆盖正式签发、双作业切面流程或 staging。可参照[第一批验证](batch1-verification.md)、[旧版适配说明](batch2-integration.md)和[原生工具契约](../../report/agent-tools.md)。

## 2　代码改动地图

以下为目标文件。带 + 的是建议新增文件，其余复用现有实现。

```text
VIS 工作树
server/
├── src/ai4e_viz/
│   ├── service/{access,delegated_access}.py                 AUTH-01 入口和动作
│   └── modules/
│       ├── dataAssets/delegation.py                         AUTH-01 核验协议
│       ├── visSession/{registry,persistence,autoSave}.py    VIS-01 私有会话与恢复，VIS-02 保存
│       ├── visPhysField/{api,application,contracts}.py      VIS-01 查询，VIS-02 批处理，VIS-03 抓帧
│       ├── visTaskManage/workspaceStore.py                  VIS-02 带条件的修订写入
│       ├── visTaskManage/operationReceipt.py             +  VIS-02 操作回执与恢复
│       └── visIO/{api,internal,exports,exportRepository}.py VIS-03 工作区成品
└── tests/{test_delegated_access,test_vis_session_lock_autosave,test_oss_and_workspace_store}.py

Report 工作树
report/
├── server/src/ai4e_report/
│   ├── service/access.py                                    AUTH-01 动作与准入
│   ├── adapters/control/{delegation,resources,visualizations}.py  AUTH-01 核验与分受众取数
│   └── modules/
│       ├── reports/{api,application,repository}.py           REP-01 创建与条件保存
│       ├── catalog/application.py                            REP-01 来源与不可用原因
│       ├── analysis/{api,application,contracts}.py           REP-01 作业与摘要，REP-02/REP-03 工具入口
│       ├── analysis/group_refresh.py                       + REP-02 候选与确认
│       ├── snapshots/application.py                          REP-02 固化，REP-04 续做
│       └── exports/{application,inspection}.py               REP-03 渲染，REP-04 导出
├── web/src/builder/state/groupRefresh.ts                     REP-02 网页改用同一服务
├── server/tests/{test_delegation,test_analysis,test_snapshots}.py
└── tests/browser/batch1.py                                  页面回归

Compute
└── 原有作业产物与 run_report.json                           CMP-01 保持写入协议
```

## 3　统一鉴权和执行位置

### AUTH-01　一个核验约定，两端独立适配

当前原型把短委托放在核验请求的 Authorization，服务身份放在 X-Delegation-Service，并依赖 dgt_ 前缀和 allowed_actions。对方回填格式不同，直接改地址会失败。**先提交一组脱敏请求和响应样例给双方测试使用**，只在两端适配器转换，业务代码继续使用各自的细粒度权限。禁止试一种协议失败后再自动换另一种。

| 链路 | 拟执行规则 |
| --- | --- |
| 执行端 → VIS 或 Report | 单个 Authorization Bearer，仅传目标服务短委托。拒绝混合 Cookie、重复头、错误受众。原始个人令牌和对话 JWT 留在 Control。网页 Cookie、CSRF、Origin、WebSocket 沿用原流程 |
| 服务 → Control 核验 | 拟用 POST /api/v1/service-access/verify。Authorization 放各服务独立的核验密钥，正文 credential 放短委托。服务按实际路由及请求内容构造 project、task、action、资源和 need。核验请求头与正文全链路禁采集 |
| Control → 服务 | 核验主体、workspace_id、项目、任务、受众、有效期、动作及对象范围。若项目和任务在工作区间不唯一，存储定位也须隔离，未确认前关闭跨工作区试点。拒绝未明确允许的子动作 |
| Report → 数据源 | 按需申请 Control 数据与 VIS 两份只读子委托，绑定来源且不得晚于父授权，建议最长五分钟。仅发送到相应受众。不得用 Report 父凭据或服务密钥读取数据 |
| 失败与撤权 | 核验 HTTP 200 且 allowed=false 时按业务 status 返回 401 或 403。核验服务自身 401、超时、缺字段返回 503。禁止回落。写入、发布成品、下载和重放回执前复验。已提交后发生取消，返回实际修订并停止后续动作 |

AUTH-01 验收覆盖成功、过期、跨任务、错受众、工具关闭、缺子凭据、服务身份错误、不可达、混合凭据和日志脱敏。四个粗动作 view、edit、export、download 还要约束子动作。新建报告、接管、发布、删除报告、抓帧均不得由通用读写权自动推出。核验样例冻结前只对替身测试。

### INT-01　联调边界

保持 Control 不主动访问 193。若已有受信执行端能访问两端，直接用它完成验证。若工具只能在 control-api 内运行，需对方确认业务侧主动领取任务、租约、取消和结果回传协议。**执行位置未确认前不建队列，不改网络，不用 Compute 转发。** 仅有签发接口仍无法把作业送达到 VIS 和 Report。

Studio 的 HTTPS 健康检查成功只证明当时本机能经代理访问。代理后段和 Report 到 VIS 的示例仍有 HTTP。上线前从真实执行环境确认逐段传输保护、证书校验与日志脱敏。保持旧 CONTROL_VIS_BASE_URL 不变，防止启用旧中转。

## 4　VIS 任务卡

### VIS-01　读取时隔离会话，恢复时锁定来源

- 读资产树优先走无会话接口。需要 V26 查询或 V27 抓帧时，V16 创建私有只读会话，绑定主体、任务、操作与目标修订。V17 只能关闭自己创建的会话，超时回收。禁止自动保存、抢锁、写入和关闭网页会话。V27 单独核验取图权限。
- 对委托操作启用严格恢复。逐项核实作业、版本、产物、成员路径、节点及修订。取消首个候选兜底。来源缺失或多义时返回安全的对象编号与原因，停止依赖它的渲染与写入。
- **验收**　网页正持锁时 Agent 仍能查询指定历史切面。查询后原锁、工作区修订、网页场景均不变。构造两个同名文件时不误选，普通查看权不能取图。

### VIS-02　一次编辑只产生一个可追踪结果

1. 只申请或续约 V31 锁。在隔离会话用 V20 一批执行 import_job_results、切面、着色和相机，启用 rollback。推迟本批里程碑自动保存，网页自动保存保持原样。禁止先用 V24 单独落盘。
2. 提交前复验授权。在存储写入互斥范围内核对 workspace_revision 和当前锁的 fencing_token。expected_scene_revision 只保护会话内状态。版本变化返回冲突，禁止覆盖。现实现使用本地 POSIX 锁，跨主机写入须先验证共享互斥或存储条件写，否则限制为单写入实例。
3. 以主体、工作区、项目、任务和可信 operation_id 定位回执，校验规范化意图摘要。摘要包含目标、原修订和操作内容，排除会话号、临时锁及凭据。重试先核权再查回执，已成功返回原修订与节点，同号改参拒绝。
4. 有改动时把操作标识和摘要随不可变修订落盘，可从修订重建回执索引。内容相同时保留旧修订，单独持久化无变化回执。两种写入都要能识别中断状态。结果未知先对账，无法确定时返回待核对，禁止重放。清理会话失败单独处理。

**验收**　注入切面失败、失锁、提交前撤权、保存后断网、服务重启、无变化及同号改参。前三项不新增修订。成功后重试不重复导入。专测写完修订但回执索引未写的窗口。仅靠第二次写 save_reason 无效，现有内容哈希去重会直接返回旧修订。

### VIS-03　分开处理切面、预览和成品

| 用户目的 | 实施与验收 |
| --- | --- |
| 把切面放进报告 | V45 用作业、版本、visualization_id、revision、node 取表面，校验清单、长度与摘要。Report 以 scene3d 固化。改变上游后重开旧稿仍显示原切面且可旋转 |
| 查看指定视角 | V27 取有权限的指定视口 PNG，限制分辨率。返回实际修订。禁用抓帧后无法借普通查询取得同一图像 |
| 下载 VIS 成品 | 公共 V49/V50/V52 补 workspace 来源。复用内部导出实现，分别检查创建、查询、下载与文件归属。禁止借旧中转绕过授权。导出中撤权时下载被拒绝 |

## 5　Report 与 Compute 任务卡

### REP-01　让新报告能直接取数，减少重复返回

- 已有 R18 的 report.discover、query、apply、inspect、export 继续使用。外部 read_report、edit_report、export_report 按操作调用这些方法。VIS 对应 read_visualization、edit_visualization、render_visualization。无需新建 MCP 服务。
- 首次用 R06 携带初始 document.jobs，校验作业归属和 current_job 后一次创建。已有报告缺作业时，先由服务读取当前草稿，校验 expected_revision 后合并作业并条件保存，复用 R08/R10 逻辑。保留陌生字段和既有元素。R18 的 job 只能引用已加载作业。
- discover 增加可选摘要，保留原调用兼容性。首次只返回修订、作业、来源、可用预设 ID 和限制。用到某个预设才取字段要求。复用 28 类元素、20 个 ECharts 预设和最多五个作业对比。记录同一 CAE 请求的响应字节数和请求次数，比较优化前后。
- query 读已有快照按查看核权，指定 job 触发新固化按编辑核权。编译读取被拒绝时，仅将依赖该编译的画布、参数、YAML 和相关步骤标为不可用，继续返回已获准的曲线与切面。任务级拒绝直接终止。不得取最新修订冒充历史作业。
- **验收**　从无报告开始，成功创建带两个作业的草稿，重复请求仍为同一报告。跨任务作业拒绝。缺编译权限时看得见具体受影响项，其他已授权数据仍可分析。

### REP-02　固定快照，显式刷新

将网页 groupRefresh.ts 中的取源、对比与整组确认下沉到 Report。网页保留选择与差异展示。Agent 走相同服务，建议在原有 query 与 apply 增加可选模式，待接口评审后定名。

| 步骤 | 服务行为 | 用户看到的结果 |
| --- | --- | --- |
| 预览 | 固定报告修订和元素集合，按作业去重固化候选。绑定主体、报告、原引用、来源版本、筛选与到期时间。生成候选属于编辑操作 | 展示旧值与新值、指标范围、来源修订、失败项。草稿不变 |
| 确认 | 复验权限、候选归属、完整性和原报告修订。一次条件保存所有引用，复用原布局、样式和标题。重复确认返回原结果 | 一组产生一次草稿更新，网页可一次撤销 |
| 取消、冲突或失败 | 不写草稿，临时候选按过期策略回收。修订变化后重新预览。确认期间上游变化也只提交预览过的候选 | 任何一条曲线或切面失败，原组完整保留。旧稿不随上游自动漂移 |

**验收**　采集第二个作业时故意失败，比较刷新前后所有引用和修订。再让人手动改标题，旧候选提交必须报冲突。重新预览并确认只增加一个修订。网页与无浏览器调用返回相同差异。

### REP-03　复用排版和视觉检查，局部修复

1. query 复用已有推荐与筛选。apply 用十二列网格、现有八种操作和单批 50 项上限。dry_run 检查类型、来源、位置和尺寸，不写入。确认时带 expected_revision，一批提交。
2. inspect 优先返回指定修订的元素框、问题类型、element_id、渲染状态与建议改动。只有需要时才请求 segment 或 element_id 图。保留现有 JPEG 兼容模式，新增按权读取的短效预览引用，避免每轮携带整页 Base64。图片及其下载各自校验权限。
3. 只对问题元素 move、resize 或 update。若服务端禁止制造重叠，用预置溢出样本验证。复查问题元素及邻居，核对未选中元素无变化。发生并发冲突先重新读取。
4. **验收**　返回保存修订、实际渲染修订和剩余问题。渲染器失败明确标记未验证。离线 Chromium 结果仅代表报告阅读器。用户浏览器是否已刷新须单独验证，重开页面核对版本，保留用户未保存改动。

### REP-04　续做、导出与回执

| 标识 | 用途 |
| --- | --- |
| Control operation_id | 标识一次经授权的意图，重新获批后关联原操作。必须由可信核验结果确认 |
| request_id | 每个新建、固化、保存、导出子请求分别稳定去重，同号改参拒绝 |
| Report operation.id | R26 产生的具体素材操作，R19 查状态，R21 仅恢复符合条件的原素材 |
| audit_id | 每次授权决策单独留痕，关联父操作，不参与幂等判断 |

续做时对比原主体、工作区、任务、报告、来源意图与父操作，换新授权后只续待处理项，不重复成功项。持久层不存凭据。导出走 report.export 单一路径，按 export_id 查询。应答丢失先查原任务，确认终态失败后才允许另建尝试并关联原操作。R21 不恢复导出。R17 下载独立复验对象归属和下载权限。

**验收**　第二条曲线固化时授权到期，原稿不变。新授权只能恢复原来源。撤权后不能重新取源或下载。对仍有报告读取权的用户，既有已固化内容按报告策略展示。若报告本身撤权，预览、快照和下载全部拒绝。

### CMP-01　只验证 Compute 输出

复用已有 `runs/id/<project>/<task>/<version>-r<revision>/<run>/outputs/<step>/attempts/<attempt>/…` 与 run_report.json。构造同名文件、多次尝试、失败重跑和历史版本样本。验证 VIS 与 Report 选中指定作业和尝试，来源缺失时明确报错。只有样本证明缺少必要定位字段，才单列 Compute 兼容扩展任务并保留旧产物读取。无需 Compute 新增鉴权或代理服务。

## 6　CAE 联调验收单

先用本地替身执行，再以真实签发和受控试点重复同一套步骤。每次保留脱敏请求、修订、节点、快照、操作回执、局部预览和下载校验结果。

| 顺序 | 操作与通过标准 |
| --- | --- |
| 1 | 关闭用户浏览器。选定同任务的 CAE 作业 A、B，记录 version、run、attempt 与指标。A 有 field.vtk。查询资产树与字段范围，工作区不新增修订 |
| 2 | A 导入、切面、着色、定视角一次提交。模拟回包丢失后重发，返回同一个切面 ID 和修订。用户持锁时写入失败且无接管 |
| 3 | 新建报告并选择 A、B 同名 MLflow 指标，按实际 Step 对齐，缺失不补零。用 V45 加入指定切面。试算后保存，核对两条曲线和三维来源 |
| 4 | inspect 定位问题，修正一个元素再复检。对比前后修订及其他元素。保存成功、阅读器渲染成功、网页已显示分别记录 |
| 5 | 改动上游后检查旧稿。分别测试第二项失败、授权到期、重授权、并发改稿和整组刷新。失败零替换，确认一次替换 |
| 6 | 生成 HTML、ZIP、PDF、DOCX、PPTX。核对 HTML 与 ZIP 离线交互、静态格式中的图表和切面视图、分页与裁切。逐项记录实际支持程度。下载撤权后拒绝 |
| 7 | 重开 Studio 检查真实修订、mcp 编辑来源与锁释放。回归网页 Cookie、CSRF、Origin、WS 和正常自动保存。核对服务及代理日志无凭据 |

**发布与回退。** 先保留两端新入口默认关闭。安全链路和核验契约确认后先试 VIS 再试 Report。任何串任务、泄密、重放写入或错误覆盖都暂停试点，协调 Control 停签和撤销在途授权，关闭 AI4E_VIS_DELEGATION_ENABLED 和 REPORT_DELEGATION_ENABLED，核对已提交修订。网页保持可用。未解决的编译读取、独立成品或页面即时刷新按能力明确标注，禁止以本地替身通过替代线上验收。
