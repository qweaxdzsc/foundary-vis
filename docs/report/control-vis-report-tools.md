# Control、VIS、Report 六工具联合实施方案

> 2026-12-28 更新。以下保留早期设计供追溯。当前委托字段和动作以 [Report 工具契约](../../report/agent-tools.md) 及 VIS 工作树的 docs/api/DELEGATED_HTTP.md 为准。开发分支 599599a0 的 Control 签发与核验已在隔离环境联调。原件下载、编辑关闭、可信人工确认和正式网关仍有外部依赖，未发布。


2026-12-25 · 供 Control 的 work.md、design.md 和服务维护方共同评审。以下为拟实施范围。既有 HTTP 能力、本地开发能力和待开发项分别标明。未授权变更网络策略或启用新凭据。

## 一、调用和鉴权

保持用户现有 Control MCP 地址、登录方式、工作空间开关、个人收窄和项目任务权限。Control 是授权决策方。VIS 和 Report 使用已有 HTTP 接口执行业务并检查实际资源、版本和锁。无需读取彼此的 Git 仓库。

- 当前 Control 网页路径校验登录会话。部分路径可从 Authorization 读取网页访问令牌，仍遵守对应的 CSRF 规则。网页入口拒绝带用途限制的令牌。
- 当前 Control 的 /mcp 接受单个 Bearer。外部使用个人令牌，内置对话使用本轮 JWT。Control 会核对令牌状态、成员身份和工具清单。这是本期复用的用户鉴权入口。
- 现有 VIS 中转使用固定服务身份 x-control-token，不能代表具体用户执行通用编辑。新工具不复用这个身份，也不通过设置旧 CONTROL_VIS_BASE_URL 启用旧中转。
- 两份跨服务核验格式都是新增提案。建议以 Control 回填稿中的签发、在线核验、need、operation_id、audit_id 及错误分类为统一基础。保留服务侧的 workspace_id、真实动作与资源、子凭据受众、只读范围和有效期约束。两端各自生成的测试样例须合并成一套契约测试。
- 建议固定 POST /api/v1/service-access/verify，由每个服务以独立身份核验，委托仅对指定服务、任务和动作有效。具体报文建议沿用 Control 提议的服务认证头与 credential 字段，前提是该接口禁记请求体和敏感头。由业务服务修改本地适配器。凭据外形由签发端确定，不能依赖前缀代替验证。
- 工具端始终只使用 Control 当前的用户身份。原始 MCP 令牌不下发。Report 读取 Control 数据与 VIS 时分别申请目标只读委托。核验服务故障或服务密钥错误返回 503，用户身份失效返回 401，权限不足返回 403。复验失败不得降级为网页或通用服务身份。

## 二、网络选择

当前 Control 工具运行在 control-api。同步 HTTP 请求需要从执行进程连通服务地址。仅提供接口文档或将代码推到 Git 仓库不会建立网络连接。

1. 不新增 Control 到 10.0.1.193:24569 的直连。优先评估通过获准的服务网关访问现有 VIS 和 Report 路由。Studio 的 /vis-backend/ 是候选入口，代理运行不需要打开浏览器。单独配置新工具的受信地址和固定路径前缀，禁止模型传入任意 URL。
2. 2026-12-25 核查 GitOps main 81d16b20。staging 对 Control 到 193 的明确放行只有 TCP 18000 和 10000。Studio 7f505d3b 的代理到 193 使用 HTTP。本机访问 staging 的 /vis-backend/api/health 与 /vis-backend/report/api/health 均为 200，直连 193:24569 超时。未在 control-api 容器内测试，不能据此声称 Control 可达代理。
3. 由部署方从 control-api 验证网关 DNS、策略、证书、前缀、认证头和禁止重定向。网关到 193 需落实受保护传输。Report 到 VIS 的示例地址也是 HTTP，当前委托适配器要求 HTTPS。完成这些检查前只用无凭据健康检查，不向明文链路发送真实委托。
4. 若不允许 Control 向业务服务发起任何请求，则将执行移到获准的服务侧执行端，由它向 Control 领任务和回传结果。此选项需要新增执行协议和任务状态管理。不能以换用代理的方式绕过这一限制。

## 三、六个外部工具必须覆盖的原生能力

保留六个面向用户的入口。将以下能力列入首版验收，不能只接整份文档读写。工具根据 mode 选择动作，首次只返回摘要，详细参数、图表清单、图片及大结果按需获取。Control 不复制 Report 布局算法和 VIS 科学算法。

| Control 工具 | 必须复用的能力 | 首版结果与约束 |
| --- | --- | --- |
| read_visualization | V01 上下文、V43 工作区、V46 资产树、V13/V14 作业、V18 状态、V26 查询 | 按需查作业、对象、切面、字段范围、色标、对象默认值、探针与采样。对象查询需加载时使用隔离的只读会话。现有委托 V16/V17 属于编辑，须补受限的只读会话生命周期 |
| edit_visualization | V31 编辑锁、V20 批处理、V23 心跳、V34 保存、V32 释锁、V17 清理 | 导入、切面、着色、视角、时间步合批执行。持锁校验工作区版本，批内校验场景版本和栅栏令牌，采用 rollback。来源缺失拒绝写入，禁止自动接管。返回固定修订、节点和可引用的素材身份 |
| render_visualization | V27 单视口 PNG，V49/V50/V52 异步成品 | 按固定版本抓帧。即时预览与可下载成品分开授权。V49 公共链路需补 workspace 支持。成品下载单独授予 vis.download，不允许仅凭查看权限取图 |
| read_report | R05/R08、R02/R03、R18 的 report.discover、report.query、report.inspect | 查看报告、发现素材和可用表达方式、统计已有数据、对比作业、推荐图表、检查布局、按段或按元素获取预览。不能通过读取工具创建快照 |
| edit_report | R06、R26/R19/R21、R18 的 report.query 和 report.apply，必要时 R10 | 创建、固化、试算、添加或更新图表及元素、复制、移动、缩放、删除、局部修正和成组刷新。携带 job 的 query 会固化数据，必须按编辑授权。新建和已有报告均覆盖 |
| export_report | R18 的 report.export，或 R15/R16，最终 R17 | 创建、查进度、下载分开验证。HTML、PDF、DOCX、PPTX、ZIP 按服务实际支持交付。复用 export_id，禁止同时调用两套入口重复创建 |

## 四、Report 接入细则

已有端点 R18 为 POST /report/api/projects/{project}/tasks/{task}/reports/{report_id}/mcp。由受信执行端构造 tools/call 请求，固定允许以下五个名称。不同于把一整套工具声明原样塞给模型，六个外部工具可以只暴露简短参数并按需发现详细约束。检查 JSON-RPC error 和 result.isError，不能把 HTTP 200 直接认作业务成功。

| 原生工具 | Control 对外模式建议 | 实际能力 |
| --- | --- | --- |
| report.discover | read_report 的 discover | 返回已加载作业、元素、数据集、可用预设、尺寸和来源限制。当前本地登记 28 类元素，其中数据图表一类含 20 个 ECharts 预设 |
| report.query | read_report 的 analyze，edit_report 的 prepare | 使用 data_ref 分析，compare_refs 支持合计最多五个作业。按字段与步号筛选，返回统计、有效点、缺失、极值、样本。suggest=true 可获取与数据兼容的图表和排版建议 |
| report.apply | edit_report 的 apply | 支持 chart.add、chart.update、element.add、element.update、element.clone、element.move、element.resize、element.remove。单批最多 50 项。先 dry_run，再按 expected_revision 原子提交，保留未知元素和已有设置 |
| report.inspect | read_report 的 inspect | 结构检查、已保存修订的离线渲染、全篇分段、局部裁剪、宽度和溢出检查、三维加载失败定位。按元素编号返回问题，修正后重新检查 |
| report.export | export_report 的 create、status | 按固定报告修订生成文件，查状态后用独立授权下载。R21 只适用于素材续做，不能恢复失败的导出 |

图表预设包括折线、面积、阶梯、堆叠面积、柱状、条形、堆叠柱状、双轴组合、雷达、散点、热力、箱线、平行坐标、饼图、环形、漏斗、矩形树图、旭日、桑基和树图。受来源与数据形状限制。其余 27 类按登记表发现，包含工作流、参数、YAML、对比、标题正文、图像和三维结果等。没有输入权限的素材需明确返回不可用。

首版调用样例。以下是拟新增的 Control 参数，内部 args 对应原生工具入参。

```json
{"tool":"read_report","report":"report:42","mode":"analyze","args":{"data_ref":"element:baseline","compare_refs":["element:experiment"],"suggest":true,"sample":2}}
```

```json
{"tool":"read_report","report":"report:42","mode":"inspect","args":{"render":true,"expected_revision":12,"element_id":"cut","width":1200}}
```

```json
{"tool":"edit_report","report":"report:42","mode":"apply","args":{"request_id":"fix-12-01","expected_revision":12,"dry_run":true,"operations":[{"op":"element.resize","id":"cut","w":6,"h":12}]}}
```

- 检查模式独立授权 report.inspect。按元素或按 segment 查看，宽度 480 至 1600。返回 revision、issues、boxes、capture。外部 Agent 需要图片时，通过短期受控引用取 JPEG，不能把大段 Base64 塞进 48 KiB 文本返回。内置对话先返回结构化问题和对应元素位置，无法接收图像时明确标注。截图来自已保存修订的阅读器，不能声称看到了用户当前浏览器。
- 成组刷新是已有网页编排。新增 edit_report 的 refresh_preview 和 refresh_commit 模式，按原始来源和节点重新固化，返回旧新采样、末值、差异和候选引用。全部成功且目标修订未变才允许一次性替换。对 R18 无法表达的作业绑定或批量引用，复用 R08 与 R10 做一次条件保存，不能逐项提交。拒绝、失败和冲突均保留原报告。
- VIS 切面用固定任务、作业、版本、工作区修订和节点绑定。通过 V45 固化三维几何，不依赖先导出图片。报告检查返回渲染证据，新增数据不得静默改变已交付报告。

## 五、开发任务与联调门槛

| 负责方 | 改动与验收 |
| --- | --- |
| Control | 在现有 MCP 注册六工具，保留工具开关与调用审计。按实际模式限定可调用路由，签发单目标凭据并支持核验与下游只读委托。完成 R18 五方法适配、分页、结果裁剪、文件引用、超时查重。给出实际数据路径清单，补充指定作业的受限编译读取能力，否则明确隐藏受影响素材 |
| VIS | 对齐核验格式，补只读会话、严格恢复、提交回执和 workspace 导出。支持固定版本抓帧与成品下载分权。跨会话重试必须识别已成功的批次，不能依赖可编辑保存说明 |
| Report | 对齐核验格式，R21 绑定 Control 稳定操作号、工作区、用户、任务、报告与素材意图。补成组刷新编排和检查结果的受控引用。已有五方法继续复用。一次重试不能重复添加元素或生成重复文件 |
| 部署与 Studio | 确认执行端网络和逐段传输保护。Studio 页面和原 Cookie 鉴权保持不动。验证站内下载、编辑来源和重开后的修订。不把前端代理健康检查当作 Control 可达性证明 |

验收使用同一个 CAE 任务。关闭用户页面，查两个作业、导入网格、切面着色、查询场值并取图。在报告中固定该切面和两条 MLflow 曲线，通过分析建议生成对比图，试算布局后保存。再检查全篇，针对一个错误元素局部修正，复检后导出并验证下载。模拟单来源失败、跨轮续取、编辑冲突、丢回包重试、下载前撤权及关闭工具，最后在 Studio 重开核对修订。只跑通创建和导出不算完成。
