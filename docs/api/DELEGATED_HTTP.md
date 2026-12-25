# VIS 无浏览器 HTTP 接入

仅本地实现，默认关闭。沿用[网页接入](WEB_CONNECT.md)的业务 API 和 context_id。无浏览器调用方需要受信执行端向 Control 换取的任务级 VIS 委托。没有签发和核验服务时无法启用。无需 Control 主动访问 VIS。

## 试点配置

- 宿主模式继续配置 `AI4E_VIS_CONTROL_URL`、任务目录、工作区和授权存储。新增 `AI4E_VIS_DELEGATION_ENABLED` 仅在明确置为 `1` 时启用。
- `AI4E_VIS_DELEGATION_URL` 指向 Control 确认的内省 HTTPS 全地址。`AI4E_VIS_DELEGATION_SERVICE_TOKEN` 从密钥管理注入，用于服务身份。未设置或地址不安全会拒绝核验。不得写进仓库、浏览器、日志或业务参数。
- 执行端仅发送 `Authorization: Bearer <委托>`，不带 Cookie、CSRF 或控制通道密钥。VIS 通过 HTTPS POST 调用 Control 的 /api/v1/service-access/verify。Authorization Bearer 放核验密钥，credential 放委托。头和正文禁止记录。拟议格式是 `dgt_` 后接 16 至 512 位字母、数字、下划线或连字符。正式字段待 Control 确认。
- 核验请求包括 audience=vis、project_id、task_id、action、subaction、need 和实际 resource。resource 有 method、path、受限 query 与 body 选择器。Control 必须验证服务身份、用户、工作区、任务、动作、来源范围、撤权、父授权和时效。成功时返回 allowed、audience、user_id、workspace_id、project_id、task_id、subaction、archived、operation_id、audit_id、expires_at。时间为 Unix 秒，最长 300 秒。VIS 不接受再委托。
- 无效或过期返回 401，权限、范围或来源不符返回 403，核验服务故障返回 503。上下文过期沿用 403。锁冲突仍为 423。拒绝双凭据、重复头和非同源浏览器来源。关闭开关后继续保留网页登录。

## 操作顺序

1. `POST /api/access-contexts` 发送项目与任务，需 `vis.read`。记录 context_id，后续每次请求仍需独立委托。上下文有效期不会超过申请时的委托。不能迁移到其他任务或接管网页会话。
2. `vis.read` 可以读取作业、任务资产目录、修订、表格、表面及已有会话的查询。私有会话创建传 read_only=true、restore_task_workspace=true 和 workspace_revision。关闭时传 read_only=true，操作号必须一致。静帧另需 vis.render。报告读取具体切面时，核验选择器包括作业、版本、可视化、修订与 node。Control 应对只读委托限制可调用路径和对象。
3. `vis.edit` 可以创建独立会话、导入、编辑、锁定、保存与释放。来源由服务端标为 mcp。委托拒绝接管，输出与取消需 `vis.export`，下载已提交输出另需 `vis.download`。完整路由见 [delegated_access.py](../../server/src/ai4e_viz/service/delegated_access.py)。
4. 委托批量编辑用 commands/batch、rollback、expected_workspace_revision、expected_scene_revision 和 fencing_token。成功已完成提交。断线后凭原授权意图重发，返回原 aliases 和 workspace_revision。其他编辑路径释放锁前显式保存。没有在途身份的空闲回收和交接不替 Agent 保存。提交前核验被拒绝时不得把当前内存状态视为已保存。渲染连接、WebSocket、内部控制通道没有开放给委托方。
5. 关闭会话后，使用新授权重新打开已保存的任务修订。context_id、会话 id 和锁栅栏令牌均不能替代身份。

## 验收

[HTTP 委托测试](../../server/tests/test_delegated_access.py)覆盖混合凭据、撤权、过期、错用户、跨任务、跨工作区、错误受众、真实 VTK 导入、锁来源与提交前拒绝。核验服务为本地替身。正式发布前仍需验证真实密钥、代理清洗、长任务到期、资源范围和日志脱敏。
