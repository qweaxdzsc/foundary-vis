# VIS 无浏览器 HTTP 接入

仅本地实现，默认关闭。沿用[网页接入](WEB_CONNECT.md)的业务 API 和 context_id。无浏览器调用方需要受信执行端向 Control 换取的任务级 VIS 委托。没有签发和核验服务时无法启用。Control 工具可经 Studio 网关调用 VIS，无需直接连 193。

## 试点配置

- 宿主模式继续配置 `AI4E_VIS_CONTROL_URL`、任务目录、工作区和授权存储。新增 `AI4E_VIS_DELEGATION_ENABLED` 仅在明确置为 `1` 时启用。
- `AI4E_VIS_DELEGATION_URL` 指向 Control 确认的内省 HTTPS 全地址。`AI4E_VIS_DELEGATION_SERVICE_TOKEN` 从密钥管理注入，用于服务身份。未设置或地址不安全会拒绝核验。不得写进仓库、浏览器、日志或业务参数。
- 执行端使用单个 `Authorization: Bearer <短期委托>`。不带 Cookie、CSRF 或控制通道密钥。仅接受紧凑 JWT 传输格式，最多 8192 字符。VIS 不自行解析授权。
- VIS 以服务身份调用 `POST /api/v1/service-access/verify`。正文仅含 credential、project_id、task_id、action、route、可选 operation、objects 及 need。objects 仅作审计，禁止记录核验头、原始凭据和业务文件内容。
- 按 allowed 判定。HTTP 200 中的拒绝也要处理。401 区分过期与撤权，403 拒绝范围或动作，503 表示核验不可用。只有原授权仍有效时 Control 才可重签。上下文到期须重新申请，已撤销不能复用。

## 操作顺序

1. V01 申请任务上下文，V13 列作业文件，V43 查工作区修订。均按 view 核验。
2. V16 只读私有会话按 view，指定已保存修订并严格恢复。编辑按 edit。只有不存在工作区时允许空白创建。返回真实 scene_revision。V18 读取状态，V26 科学查询，V27 抓帧需要 export。V17 只读关闭传 read_only=true，编辑关闭需要 edit。整个会话只接受原操作号。
3. V31 仅允许 acquire 和 renew，V32 释放。编辑来源为 mcp。强制接管始终拒绝。批次包含 object_delete 或 source_remove 时整批拒绝，待可信确认链路就绪。
4. 委托批量编辑用 commands/batch、rollback、expected_workspace_revision、expected_scene_revision 和 fencing_token。成功已完成提交。断线后凭原授权意图重发，返回原 aliases 和 workspace_revision。其他编辑路径释放锁前显式保存。没有在途身份的空闲回收和交接不替 Agent 保存。提交前核验被拒绝时不得把当前内存状态视为已保存。渲染连接、WebSocket、内部控制通道没有开放给委托方。
5. 关闭会话后，使用新授权重新打开已保存的任务修订。context_id、会话 id 和锁栅栏令牌均不能替代身份。

## 验收

[HTTP 委托测试](../../server/tests/test_delegated_access.py)覆盖混合凭据、撤权、过期、错用户、跨任务、跨工作区、错误受众、真实 VTK 导入、锁来源与提交前拒绝。核验服务为本地替身。正式发布前仍需验证真实密钥、代理清洗、长任务到期、资源范围和日志脱敏。

## V56 查询 V20 批处理回执

本节描述当前开发分支，须在新版本发布且 Control 委托联调通过后启用。查询只接受 V56 + view 委托。使用 V01 取得同一用户、工作区、项目和任务的有效 context_id。可重新申请上下文，查询无需原编辑会话和锁。

```http
GET /api/task-workspace/operations/op_0123456789abcdef0123456789abcdef?context_id=<有效上下文>
```

```json
{
  "request_id": "op_0123456789abcdef0123456789abcdef",
  "status": "completed",
  "workspace_revision": 12,
  "scene_revision": 3,
  "aliases": {"cut": {"id": "n7"}},
  "objects": [{"index": 0, "operation": "object_create", "id": "n7"}],
  "applied_count": 1,
  "atomicity": "rollback",
  "protocol_version": 2
}
```

| status | 含义和调用方动作 |
| --- | --- |
| none | 当前主体范围内尚未找到请求登记。请求可能仍在网络中。若重发，必须复用原请求和原操作身份。 |
| running | 批次在途。等待后查询，避免新建一批。 |
| completed | 已有工作区持久回执。以 workspace_revision 为准，按 aliases 或 objects 的零基步骤序号取新对象编号。 |
| failed | 请求已经登记，执行已结束或中断，未发现成功提交。结合原错误核对锁、授权和修订。更改命令或修订须新建请求。 |

- V20 的 request_id 和 V56 的路径编号均使用 Control 返回的 operation_id（op_ 后接 32 位十六进制）。V56 按 view 核验。Control 对同一批的重试及提交前复核保持 operation_id 不变。查询允许另一个只读操作号。不同批次各用新的操作号和请求号。重复提交相同意图返回原回执，改参或改操作身份返回 409。重新申请的上下文和锁允许不同。
- 只改显示或相机也走保存流程。持久内容相同时复用修订，没有新对象时 objects 为空。受理后网络断开不取消已进入处理的命令。命令失败按 rollback 撤销，保存前复核锁、授权和基础修订。收到超时或连接错误先查询，不能据此认定已回滚。进程崩溃不保证自动续做。
- 回执索引和请求登记写入任务工作区的 operations/、requests/。新增修订内也保留回执。单写入节点使用本地文件锁，多个独立写入节点需另行协调。旧版本未登记的历史请求无法仅凭 request_id 查回。接口权限失败返回 401/403，存储异常不能确认时返回 503，均不可解释为 none。
- 状态端点仅覆盖委托 V20。浏览器已有命令和 V25 导入回执的语义不变。

## V16 只读私有会话与严格恢复

```http
POST /api/phys/sessions
Content-Type: application/json

{"context_id":"<有效上下文>","read_only":true,"strict_restore":true,"restore_task_workspace":true,"workspace_revision":12}
```

- 委托只读会话指定已保存修订，禁止传入自定义 spec。委托恢复默认严格，不允许显式关闭。网页调用未指定严格模式时沿用原有降级恢复。私有会话只能由创建时的操作身份访问和关闭，不能持编辑锁。
- 权限不足返回 403，指定修订不存在返回 404。可读修订的来源缺失、版本不符或绑定不完整时返回 409，不创建部分会话。issues 标明对象、下游依赖和原因。不能安全公开的键使用类别与零基序号，例如 asset:1。调用方不得将失败当作空白工作区保存。

```json
{"code":"workspace_restore_incomplete","issues":[{"kind":"source","id":"s1","reason":"source_missing"},{"kind":"pipeline","id":"n7","reason":"dependency_unavailable"}]}
```

## 从目录下载文件

- V13 的 items[].files 与 V46 的 uploads 返回原始文件引用。V46 请求 include_assets=true 可读工作区节点和表格、媒体。附加 include_exports=true 返回已生成文件。action 标识来源是否可读或需要生成，实际下载单独核权。
- V57 为 `GET /api/task-workspace/files/{file_id}?context_id=…`。工作区成员另传 revision。按 download 核验并重新解析当前任务的服务端清单。文件版本变化重新列目录，不接受用户路径。续传支持 Range 与 If-Range，版本不符返回 412，失效引用返回 404。此接口仅面向委托调用。
- V48 的 workspace 支持固定修订。V49 生成切面文件时向 `POST /api/visualizations/workspace/exports` 提交下例，替换为目录的真实编号。V50 查询终态，V52 按成功清单下载。输出保持坐标及科学字段，生成前后均核验权限。重复请求复用原任务，不同参数返回冲突。

```json
{"context_id":"ctx","revision":1,"request_id":"cut-file-1","options":{"format":"vtp","node":"cut-id","job_id":"job","version_id":"v1"}}
```

截至 Control 开发版 599599a0，V57、V49、V17 编辑关闭尚需登记权限，V52 尚无 VIS 工具获得 download。V39 和 V44 返回完整媒体时也要求 download。V20 需调用方补 expected_workspace_revision。未获授权不能切换为 view 读取原件。路径规则以 [委托路由](../../server/src/ai4e_viz/service/delegated_access.py) 为准。
