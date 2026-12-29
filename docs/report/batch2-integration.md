# 第二批｜Report 和 VIS 无浏览器授权联调单

> 2026-12-28 更新。以下保留早期设计供追溯。当前委托字段和动作以 [Report 工具契约](../../report/agent-tools.md) 及 VIS 工作树的 docs/api/DELEGATED_HTTP.md 为准。开发分支 599599a0 的 Control 签发与核验已在隔离环境联调。原件下载、编辑关闭、可信人工确认和正式网关仍有外部依赖，未发布。


本地分支 `feat/report-inspect-refresh-20261224` 和 `feat/vis-delegated-auth-20261224`。保留原 Cookie、CSRF、Origin 和网页 WebSocket。新分支默认关闭，尚未在 193 或 staging 启用。完整背景见[第二批方案](batch2-plan.md)。

2026-12-25 已收到回填稿。下文记录现有本地适配格式，双方拟统一的协议、六工具映射与新增验收见[联合实施方案](control-vis-report-tools.md)。

## 交接给 Control 和 Studio

| 负责方 | 交付项 | 验收 |
| --- | --- | --- |
| Control 必需 | 受信工具执行端按实际用户、工作区、项目、任务、动作、来源与目标服务申请短期委托。把个人凭据或对话权限换成单目标委托，保留父级撤权关系 | 关闭浏览器后仍能调用。错受众、过期、撤销、超范围、归档写入均被拒绝。业务侧拿不到个人令牌 |
| Control 必需 | 提供服务内省，按当前操作确认资源权限。Report 按需取得 Control 数据与 VIS 两份分别限权的只读委托 | Report 令牌不可读 Control 作业数据或直接访问 VIS。VIS 读取委托不能编辑、接管或创建导出。传入的对象、修订及来源必须在授权范围内 |
| Control 必需 | 让授权范围内的任务、作业、编译、监控、文件等读取路径接受 Control 数据委托，维持项目、版本、作业和文件归属校验 | 直接取作业和 MLflow 成功。非授权资源返回 403。不可使用传给 Report 的父令牌 |
| 工具执行端与网络 必需 | 执行端可向 Control 换证并直连目标服务，使用 HTTPS。由部署侧注入互相独立的服务身份，过滤网关、APM、日志中的凭据 | 不要求 Control 主动访问 193。若六个工具目前只能由 Control 进程直连 193，需要先落实独立执行端。确认六工具与下表动作映射 |
| Studio 条件项 | 执行端直连时无需修改 Studio 页面。若借道 Studio 代理，保留单个 Authorization、不注入 Cookie 或 CSRF、不透传客户端伪造的服务头，保护到 VIS 和 Report 的每一段传输 | 当前仓库有代理至 193 的 HTTP 配置，部署方需确认实际保护方式。禁止明文转发委托。代理和网页不会保存或输出委托 |
| Studio 可选 | 网页显示 mcp 锁来源，外部更新时提示用户比较修订或重载 | 重开 Studio 可以看到 Agent 保存的版本，未保存的网页改动不被覆盖。没有要求前端后台保活 |

**接入前请确认**实际核验地址、服务鉴别方式、委托格式与时限、是否允许下载既有 VIS 成品、项目和任务标识在工作区间是否唯一。当前数据层沿用项目与任务定位资源，Control 必须保证工作区归属。若上述契约不同，请先调整适配器。不能直接打开开关试用真实个人令牌。

## 已实现的本地契约

执行端只向目标服务发送单个 `Authorization: Bearer <短期委托>`。当前适配器默认使用 `dgt_` 前缀（两端可通过各自的 `_DELEGATION_TOKEN_PREFIX` 配置），后接 16 到 512 位字母、数字、连字符或下划线。前缀仅用于识别凭据类型。每个请求必须由 Control 在线批准。不在调用 URL、业务参数、模型上下文或持久任务记录中放凭据。

| 变量 | Report | VIS |
| --- | --- | --- |
| 开关，默认关闭，只有 1 开启 | REPORT_DELEGATION_ENABLED | AI4E_VIS_DELEGATION_ENABLED |
| 内省 HTTPS 全地址，无默认值 | REPORT_DELEGATION_URL | AI4E_VIS_DELEGATION_URL |
| 服务身份，分别由密钥管理注入 | REPORT_DELEGATION_SERVICE_TOKEN | AI4E_VIS_DELEGATION_SERVICE_TOKEN |
| 数据读取地址 | REPORT_CONTROL_URL、REPORT_VIS_URL 均须 HTTPS | 原 AI4E_VIS_CONTROL_URL 继续启用宿主模式 |

目标服务向 `POST /api/v1/service-access/verify` 发起 HTTPS 请求。Authorization Bearer 仅携带该服务的核验密钥，正文 credential 放用户短期委托。网关、追踪和异常日志必须屏蔽头和正文。端点由部署方固定，超时 5 秒，禁止重定向。以下是拟议示例，截止时间和令牌仅为格式示意。

```json
{
  "audience": "report",
  "project_id": "p",
  "task_id": "t",
  "action": "edit", "subaction": "report.edit",
  "credential": "<受限短委托>", "need": ["control","vis"],
  "resource": {
    "route": "create_snapshot", "project": "p", "task": "t", "report_id": "r",
    "kind": "scene3d",
    "job": {"key": "j1", "run_id": "run_1", "version_id": "v1", "revision": 1},
    "sources": [{"kind": "geometry", "visualization_id": "model", "revision": 3, "key": "cut"}]
  }
}
```

```json
{
  "allowed": true, "subaction": "report.edit", "audience": "report",
  "user_id": "u", "workspace_id": "w", "project_id": "p", "task_id": "t",
  "archived": false, "operation_id": "op-stable", "audit_id": "audit-per-decision", "expires_at": 1800000000,
  "delegations": {
    "control": {"audience": "control", "scope": "read", "token": "<独立数据委托>", "expires_at": 1800000000},
    "vis": {"audience": "vis", "scope": "read", "token": "<独立可视化委托>", "expires_at": 1800000000}
  }
}
```

expires_at 为 Unix 秒，不能超过当前时间 300 秒，且应由签发端限制在签发后 5 分钟、任务权限和父授权有效期内。复验不能延长原请求的截止时间。无来源读取需求时可省略 delegations。VIS 的核验请求使用实际 method、path、query、body 中选定的来源字段，响应不再附带子授权。子令牌必须分别绑定同一用户与任务、目标受众和具体获准资源，正式内省服务负责生成、限制和撤权。

| 动作 | 当前入口与限制 |
| --- | --- |
| report.read、report.inspect | 读报告、作业与快照、查操作状态。检查报告另需 inspect |
| report.create、report.edit、report.delete、report.restore | 创建或复制，保存或改名、固化、上传、恢复固化、取消，删除，恢复报告 |
| report.publish、report.export、report.download | 发布、创建导出、下载分别核验。R17 每次下载重新核验。已发布 HTML 及原始快照文件也需下载授权 |
| report.template.read、report.template | 团队模板列表单独授权。保存、删除和应用另需模板权限，保留所有者限制 |
| R18 工具入口 | 服务按工具实际行为选取上述动作。discover 和普通 query 为 read，带 job 或 refresh 的 query 会固化，按 edit。apply 含试算需 edit。export 生成与查状态分开，inspect 单独校验 |
| vis.read、vis.edit、vis.render、vis.export、vis.download | 申请上下文和读取、编辑会话和保存、抓帧、导出、下载。委托禁止接管。报告读已导出图片需授权该文件的只读下载。WebSocket、内部控制通道与渲染密钥不开放 |

HTTP 200 且 allowed=false 时按 status 返回 401 或 403。核验密钥被拒、非 200、超时或响应不完备均为业务 503。委托不复用网页权限缓存，不回退到 Cookie 或服务密钥。业务冲突沿用原来的修订和锁规则。

R21 快照续取要由相同用户和工作区持新授权，在同一任务、报告和原操作上继续。核验端必须维持原 operation_id，audit_id 可以变化。复核原始来源后才收集和提交。身份过期进入 needs_login，撤权不提交。导出失败需要重新授权并创建新导出请求。VIS 上下文和网页登录隔离，任务不能切换。委托会话应在释放锁前显式保存，过期、空闲回收与换人接管时不代为刷盘。

## 代码位置与联调顺序

```text
Report
├── report/server/src/ai4e_report/
│   ├── service/access.py                       实际路由及工具动作
│   ├── adapters/control/{delegation,client}.py  内省、子凭据与复验
│   ├── adapters/control_vis_bridge/bridge.py    VIS 只读上下文与身份
│   ├── infrastructure/{cache,http_auth}.py     缓存与客户端 Cookie 隔离
│   └── modules/{analysis,catalog,exports,reports,snapshots}/
└── report/server/tests/test_delegation.py
VIS
├── server/src/ai4e_viz/
│   ├── service/{access,delegated_access}.py     协议、路由和锁动作
│   └── modules/
│       ├── dataAssets/                         内省、上下文与上传范围
│       ├── visPhysField/                       服务端标记来源
│       ├── visSession/                         编辑锁、保存与回收
│       └── visIO/                              输出提交复验
└── server/tests/test_delegated_access.py
```

两个服务为独立镜像，各带一份相同的 delegation.py。正式契约调整需同步修改并比较两份文件。无新增数据库迁移。Compute 沿用已有产物目录，本次没有改 Compute、Control、Studio 或 MCP。

1. Control 和执行端确认协议及作用域，先在测试环境完成签发、撤权、日志脱敏和 TLS 校验。核对没有 Control 到 193 的出站依赖。
2. 先开 VIS 指定任务，再开 Report。按任务灰度由 Control 策略约束。需检查真实任务的普通成员、只读成员、归档、撤权、跨项目和跨工作区。
3. 关闭浏览器，创建切面并保存，从 Report 读取切面和 MLflow，生成报告并下载。核对过期续取、导出期间撤权、已有文件下载撤权和编辑锁。重开 Studio 验证修订。
4. 回退时先撤销 Control 签发，再关闭两个开关并重启。原网页路径保持可用。不要把短期委托写进网页 Cookie。

## 本地结果与局限

- Report 后端 191 通过，前端 78 通过。构建、接口类型校验、Chromium 验收通过。第一批 7 段回放无浏览器错误。
- VIS 513 通过。9 个阴影测试要求 Linux 远程渲染，本机跳过。3 个失败在原始 db59f2b 上独立复现，分别是对象可见性与两个探针温度字段断言。本次没有调整这些科学行为。
- 本地跨服务测试使用两个真实 ASGI 应用，Control 数据和授权网络为替身。由任务目录读取 flow.csv，核对表格快照中的 0.25，撤销 VIS 权限后重新取源返回 403，既有快照在保留报告读取权时仍可读。单独测试真实 VTK 会话、编辑锁、提交前撤权和重新保存。
- 仍缺真实签发、真实 Control 数据授权、生产 TLS、网关与 Studio 复开验证。没有在 staging 或 193 做此次联调，也未验证全部外部工具的映射。
