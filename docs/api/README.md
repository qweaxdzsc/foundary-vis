# API兼容说明

当前挂载路径与方法直接查询 [应用装配](../../src/ai4e_viz/service/api.py)、[来源接口](../../src/ai4e_viz/modules/dataAssets/api.py)、[工作台接口](../../src/ai4e_viz/modules/visPhysField/api.py) 和 [配置输出接口](../../src/ai4e_viz/modules/visIO/api.py)。.context已清空，不再作为API注册表。其他模块通过公开Python门面使用。

保留现行URL、状态、请求和响应语义。变更前核对调用方、会话、来源与存储边界，并更新受影响测试和API文档；原Dojo的内部控制API、推荐/报告接口不因旧文档存在而成为独立VIS能力。

可信绑定及允许浏览的目录根来自CLI/Runtime或受控HTTP登记；公开上传产生资产身份，服务器文件打开只接受授权根身份及根内相对路径。当前没有Control生产接入接口或自动生成的MCP。接入目标见 [架构](../architecture/architecture.md)，历史宿主差异见 [接入记录](../migration/dojo-integration.md)。

目录迁移保持现有 HTTP 请求、响应与路由契约。`/workspace/` 改为包内轻量会话入口；完整表单位于 Trame，文件操作复用上述 API。当前接口未增加任意服务器路径、生产 Control 或 MCP 能力。


## 文件打开

- `GET /api/server-files?context_id=…&root_id=…&directory=…&offset=0`：首请求可省根与目录，返回授权根选项、当前相对目录、100条以内的目录/文件及是否还有下一页。只查元数据，不读取网格内容；未知上下文/根、越界返回422，缺失返回404，无权限返回403。
- `POST /api/phys/sessions/{identity}/files`：JSON为 `{"context_id":"…","root_id":"…","path":"作业/result.vtk"}`，可加非负整数 `block` 选择复合块。加载成功返回场景快照；不上传、不复制原文件。失败保留现有场景及绑定。
- `GET /api/examples?context_id=…`：返回独立案例id和名称。
- `POST /api/phys/sessions/{identity}/examples`：JSON为 `{"context_id":"…","example_id":"turbine-blade"}`，明确加载包内案例。
- `POST /api/phys/sessions`：未显式提供spec时创建空场景；显式spec及已有保存修订仍按固定引用读取，接口其余字段不变。

路径和绑定仅在服务器内部保存；以上上下文身份沿用本机工作台边界，不构成生产身份认证或任意跨域授权。

## 可信用户目录登记

`POST /api/contexts` 要求 `Authorization: Bearer <AI4E_VIS_CONTROL_TOKEN>`，缺失或错误返回403。输入为 `username`（非空用户标识，最多128字符）、`file_roots`（根ID到name/path对象）、可选scope/sources/bindings；未知顶层字段和无效用户/目录返回422。每根必须是已有绝对目录，根ID只用字母、数字、下划线和连字符。空清单表示无服务器目录浏览权限。来源绑定及scope由可信宿主决定，不接受浏览器自己登记。

成功201返回context_id、username、来源身份、作用域摘要和workspace_url，不返回目录路径或控制令牌。登记不会修改默认bootstrap。浏览器通过该能力打开本次工作台，GET /api/contexts/{id}和目录响应增加username；目录列表默认进入首个根。用户名是可信来源标识，不能作为认证凭据；前端改变用户名或绝对路径参数不能改变已登记权限。context能力仅在当前进程存在，必须保密定向交付。

本机CLI用--username或context.username，file_roots非空但没有有效用户名时拒绝登记。公网多用户模式不设公共默认context，由可信宿主每次登记。尚未实现Control生产登录接入，上传资产列表仍是原实例边界。
