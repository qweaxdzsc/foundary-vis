# 第二批｜VIS 与 Report 的 HTTP Bearer 接入决策

后续开发按 [VIS、Report 与 Compute 内部实施计划](vis-report-implementation-20261225.md) 拆分任务。下文保留早期协议提案，实际核验报文和执行位置以三方确认结果为准。

2026-12-24 · 供 Control、Studio、工具执行端及 VIS、Report 开发联调。本文是建议契约，尚未上线。若与旧文档中借用 Cookie 或依赖用户活动页面的设计冲突，以本次评审结论为准。

本地实施状态与对接字段见[第二批联调说明](batch2-integration.md)。以下为方案与验收目标。

## 1　推荐决定

**采用短期 Bearer，保留原有网页路径。** 工具名称、入参和用户用法尽量保持对方提出的六工具设计。业务侧无需知道工具名。Control 统一解释工具开关并发放受限权限，目标服务仍检查资源归属、并发和保存条件。外部六工具与 Report 当前五个报告级工具属于两层，不能按个数推导一一对应关系。已收到 Control 六工具回填稿。第一版必须接入 Report 五个原生工具和 VIS 的批处理、查询与抓帧能力。具体映射、网络选择、验收与双方分工见[六工具联合实施方案](control-vis-report-tools.md)。

| 评审点 | 决定与依据 |
| --- | --- |
| 用短期凭据填网页 Cookie | 不作为过渡方案。网页会话还有会话状态、CSRF、来源校验。换个凭据存放位置不会自动满足现有校验。为此模拟网页会话会扩大变更范围 |
| 仅改两处登录函数 | 复用这两个入口。另核对凭据类型、缓存、下游客户端、异步操作与下载，避免首次验证成功而二次取数失败 |
| 5 分钟有效期 | 作为默认上限建议。实际截止取签发后 5 分钟、父授权到期和任务授权到期中的最早者。撤权或对话结束可提前失效 |
| 单次核验 | 合并每个服务入口原有的账户、项目、任务三查，必要时同次取回下游读取委托。后续服务仍需独立核验，提交与下载时复验 |
| 转发同一个 Bearer | 对同一目标、同一范围内的多个获准请求可在有效期内复用。跨目标服务须取得对应受众的独立授权。由目标服务向 Control 做内省校验不等同于用该凭据访问 Control 数据 |
| 不验证 Origin 与 CSRF | 只有明确隔离、仅接受 Bearer 的服务 HTTP 分支不依赖浏览器 CSRF 配对，也不要求无头客户端构造 Origin。仍拒绝不可信跨站来源，保留 MCP HTTP 入口自身的 Origin 策略。Web、WS 维持现状 |
| 先发 VIS 再发 Report | 采用。Control 先具备可用授权契约。各服务先部署但保持新入口关闭，按任务逐步启用，旧网页路径全程可用 |

## 2　执行位置与网络边界

2026-12-25 核对后，六个工具的拟定执行位置为 control-api。保持 Control 不主动访问 193，优先由获准的业务侧执行端调用。若要改由 Control 主动访问网关，须另行确认。以下为不同拓扑的选择条件。

1. **工具由可达业务服务的受信执行端运行。** 该端向 Control 申请短期授权，再调用 VIS 或 Report。Control 只响应请求，符合不访问 193 的约束。执行端不得由模型任意指定目标地址。
2. **六个工具实际运行在 Control 进程内，且唯一实现是直接访问 193。** 此实现需要 Control 出站，Bearer 只解决鉴权。若网关不可用，需另行评估由业务侧主动领取任务并回传结果，或部署受信执行端。两者均不默认为本期已获批准的变更。
3. **Studio 的现有代理不能视为已验证的安全通路。** 参考版本的 deploy/nginx.conf 中 /vis-backend/ 使用 HTTP 访问 193。联调前核实实际部署是否已有受保护隧道、TLS 或服务网格。如无保护，先由该段链路的部署方补齐。新 Bearer 不直接经过未保护的明文段。无需为此增加 Control → 193 路由。

## 3　最小授权契约

建议只约定两个逻辑动作，Control 可以复用同一内部接口或已有等价能力。以读取切面并入稿为例，以下字段为提案。

| 动作 | 调用方和输入 | 返回和约束 |
| --- | --- | --- |
| 签发 | 受信工具执行端提交已授权的主体引用、实际动作、workspace、project、task、目标服务及请求号 | 返回仅供目标服务使用的短期 Bearer。原始个人令牌和对话凭据不下发业务服务。服务身份不能代替用户 |
| 核验及按需委托 | Report 以自身服务身份提交待核验的 Report 凭据、实际路由动作、报告和来源范围，按需声明要读的下游资源 | 返回 user_id、workspace_id、project_id、task_id、archived、allowed_actions、expires_at、decision_id。若获准，可同时签发 Control 数据读取和 VIS 指定节点读取两份短期授权 |

- 示例动作分开表达查看、编辑、创建导出、下载、发布和接管。若 Control 使用 can_view、can_edit、can_export 等布尔量，也需明确下载是否包含在导出内，禁止从 edit 自动推出 publish 或 takeover。来源读取单独按资源判断。
- 每次授权只能缩小范围。允许 Report 读取切面时，Control 必须明确用户具备来源读取权，且允许本次报告操作引用它。VIS 收到专属只读凭据后复核节点、工作区修订和所属任务，不能用它保存、删对象或拿锁。
- 读取 Control 的作业、版本、MLflow 和文件时，仅接受 Control 数据受众的只读凭据，限定到必要的路径与对象。沿用现有成果下载限制。无需使全部网页 API 接受个人 MCP 令牌。
- 若独立连接器自身是 MCP Server，客户端给它的访问令牌须由它校验受众，不得原样交给 Control 或其他业务服务。与 Control 的用户关联使用既有受信授权关系或标准的独立令牌获取流程。若 Control 自身承接 MCP 入口，可在认证后内部签发委托。签发、核验请求仅用受保护通道。
- 同时出现 Cookie 与 Bearer、重复 Authorization、非法方案或目标受众不匹配均拒绝。凭据放在 Authorization 头，不放 URL、工具参数、日志、错误消息和持久任务记录。无凭据或失效返回 401，权限不足返回 403，授权服务不可用返回 503。保留现有参数、版本、锁及上游错误码。

### 无浏览器请求时序

```text
执行端 → Control     申请仅供 Report 使用、限定当前任务的短期凭据
执行端 → Report      持 Report Bearer 请求固化指定切面与曲线
Report → Control     核验本次动作，并按需申请两份独立的只读授权
Report → Control     用 Control 数据读取授权取作业和指标
Report → VIS         用 VIS 只读授权取指定节点与修订
VIS → Control        复核读取动作，VIS 本地核对来源与修订
Report → Control     提交前复验，成功后再提交快照
执行端 → Report      查操作结果，更新草稿，获取渲染证据
```

若要先创建切面，执行端另取 VIS 编辑授权。报告读切面无需 VIS 编辑锁。每次服务核验包含真实动作与资源，不能信任工具调用参数声称的用户、来源或角色。

## 4　按现有源码实施

| 负责人 | 当前入口与事实 | 建议改动 |
| --- | --- | --- |
| Control | src/foundry_control/auth/sessions.py 第 390、408 行分离网页与 MCP 验证。agent_access/schemas.py 第 89 行限制个人凭据最长 365 天 | 复用身份与工具策略。核验工作区、项目、任务、动作、归档和授权生命周期。先确认有无等价内部能力 |
| Control | src/foundry_control/api.py 第 128 行的文件下载针对特定外部授权 | 不扩大原始个人令牌的可用范围。提供明确的受限数据读取路径与撤销复验 |
| VIS | server/src/ai4e_viz/service/access.py 的 authenticated_headers，modules/dataAssets/access.py 的 verify_control、授权缓存与 _latest_auth | 仅 HTTP 增加 Bearer 分支。通过核验结果生成上下文，Web 缓存与无头权限隔离。不在 WS 最新登录头中保存 Agent 令牌。业务访问与提交复验 |
| VIS | modules/visSession/registry.py 当前把非 studio 的来源归入 standalone | 核验成功后由服务端标记 mcp，同步检查协议枚举和锁持有者显示。来源标识只用于展示和审计 |
| Report | report/server/src/ai4e_report/service/access.py 的 task_access，adapters/control/client.py 的 Credentials、Actor、verify 和 verify_list | 增加两类凭据，按真实动作核验。浏览器原有权限不变。检查 R18 内实际调用的方法，不能让只读令牌通过工具入口写稿 |
| Report | adapters/control_vis_bridge/bridge.py 与 infrastructure/cache.py 当前依赖 Cookie、CSRF 摘要 | 根据受众选取下游授权。缓存按主体、工作区、任务、有效动作和授权代次分区，过期清理。禁止空 Cookie 形成共享缓存键 |
| Report | modules/snapshots/application.py 的 resume 已接收新凭据。modules/exports/application.py 的 create、download 允许按报告阅读权限操作 | R21 复用原操作恢复，校验同一主体、任务和来源。R15 生成及 R17 下载执行独立动作校验。保留 R16 查询与 R23 发布的不同权限 |
| Studio | 现有任务入口与 iframe | 仅核对权限设置、重开资产和草稿冲突。若已有执行端和受保护通路，不要求改页面、WS 或宿主协议 |

## 5　验收和发布

1. Control 提供脱敏样例，确认六工具执行位置和动作映射。校验错误受众、跨工作区、跨任务、只读写入、归档和撤权。代理层确认不记录凭据。
2. VIS 先开测试任务。创建切面、保存、释放并重读。浏览器原会话不受影响。无头令牌不能连接原 WebSocket 或借旧上下文越权。
3. Report 分别读取 MLflow 和 VIS。令牌过期时，快照可沿用现有 needs_login 状态，另附重新授权原因。以同一用户新授权调用 R21，检查不重复提交。已撤权不得靠恢复绕开。R21 只用于快照操作，不用于恢复导出。
4. 测试可以阅读但不能导出、可生成但无权下载、文件已生成后撤权三种情况。对 R17、R18 的导出动作和其他同类路径做一致校验。下载时重新认证，不能依赖原导出请求的权限。
5. 最后启用工具。用户关闭浏览器完成操作，重开 Studio 能核对相同修订。出现越权或数据串用即停用新入口，保留原网页访问，禁止回退到模拟 Cookie 或通用服务密钥。

## 6　规范依据

参考 [MCP 授权规范 2025-11-25](https://modelcontextprotocol.io/specification/2025-11-25/basic/authorization) 的访问令牌受众与上游 API 规则。该规范明确约束 MCP Server 不能原样透传客户端令牌。内部 HTTP 服务按目标分发独立凭据是本方案的安全设计，不把它误称为规范对所有内部 REST 请求的强制要求。

## 7　任务卡与启用顺序

| 卡片 | 实施位置 | 验收 |
| --- | --- | --- |
| B1 身份 | 两端 service/access.py、Control 适配器、缓存 | 拒绝混合凭据与错受众，无回退，撤权生效 |
| B2 可视化 | VIS 会话、资产与渲染 | 拒绝抢锁，关闭会话后可读已保存修订 |
| B3 报告 | Report 下游读取、快照、导出 | 复用第一批检查与成组刷新。新授权下续做不重复写入，下载独立核权 |
| B3a 工具接入 | Control 六工具适配、Report R18 与 VIS V20/V26/V27 | 按需获取能力，复用五个报告动作，验证跨作业分析、三维素材入稿、批量编辑与分段检查 |
| B3b 修正与刷新 | Report 已保存版本检查、快照与草稿写入 | 定位元素、局部修正后复检，成组刷新任一失败不替换。原始画面与结果状态分开返回 |
| B4 灰度 | 控制端与实际执行端、VIS、Report | 先核验授权和网络，按任务放开，关闭用户浏览器完成操作，重开 Studio 核对版本 |

失败回退只关闭新增身份入口，保留[第一批](batch1-plan.md)的业务能力与网页登录。