# API兼容说明

当前挂载路径与方法直接查询 [应用装配](../../server/src/ai4e_viz/service/api.py)、[来源接口](../../server/src/ai4e_viz/modules/dataAssets/api.py)、[工作台接口](../../server/src/ai4e_viz/modules/visPhysField/api.py) 和 [配置输出接口](../../server/src/ai4e_viz/modules/visIO/api.py)。.context已清空，不再作为API注册表。其他模块通过公开Python门面使用。

保留现行URL、状态、请求和响应语义。变更前核对调用方、会话、来源与存储边界，并更新受影响测试和API文档；原Dojo的内部控制API、推荐/报告接口不因旧文档存在而成为独立VIS能力。

CLI的 `--ssl-certfile` / `--ssl-keyfile`（或 `AI4E_VIS_SSL_CERTFILE` / `AI4E_VIS_SSL_KEYFILE` 环境配置）可直接启用HTTPS，HTTP路由及字段保持不变。工作台自动使用同源WSS连接真实Trame会话。证书、部署与Compute纯iframe宿主边界见 [运行指南](../../STANDALONE.md#直接启用-https)；没有增加跨域凭据交接或登录协议。

可信绑定及允许浏览的目录根来自CLI/Runtime或受控HTTP登记；公开上传产生资产身份，服务器文件打开只接受授权根身份及根内相对路径。当前没有Control生产接入接口或自动生成的MCP。接入目标见 [架构](../architecture/architecture.md)，历史宿主差异见 [接入记录](../migration/dojo-integration.md)。

保留既有v1接口兼容；新增v2统一命令、查询、快照、事件与渲染连接。`/workspace/`由独立React站点交付，Python服务提供业务API和受控Trame/WSLink渲染；其直连`/workspace/`及子路径明确返回503 `frontend_not_served`，不再提供旧HTML。当前接口未增加任意服务器路径、生产Control或MCP能力。


委托回执和固定修订恢复见 [VIS 无浏览器 HTTP 接入](DELEGATED_HTTP.md)。

## 文件打开

- `GET /api/server-files?context_id=…&root_id=…&directory=…&offset=0`：首请求可省根与目录，返回授权根选项、当前相对目录、100条以内的目录/文件及是否还有下一页。只查元数据，不读取网格内容；未知上下文/根、越界返回422，缺失返回404，无权限返回403。
- `POST /api/phys/sessions/{identity}/files`：JSON为 `{"context_id":"…","root_id":"…","path":"作业/result.vtk"}`，可加非负整数 `block` 选择复合块。加载成功返回场景快照；不上传、不复制原文件。失败保留现有场景及绑定。
- `GET /api/examples?context_id=…`：返回独立案例id和名称。
- `POST /api/phys/sessions/{identity}/examples`：JSON为 `{"context_id":"…","example_id":"turbine-blade"}`，明确加载包内案例。
- `POST /api/phys/sessions`：未显式提供spec时创建空场景；显式spec及已有保存修订仍按固定引用读取。传入 `client_source: "studio"` 时可额外返回 `initial_state`，包含场景、呈现、界面修订、事件序号、状态、呈现参数和已恢复的工作台布局。与顶层 `snapshot`、`workspace_revision`、`restore_warnings`、`lock` 组成完整初始状态。旧服务缺少该字段时仍须回读状态，事件连接和重连继续复核。

路径和绑定仅在服务器内部保存；以上上下文身份沿用本机工作台边界，不构成生产身份认证或任意跨域授权。

## 可信用户目录登记

`POST /api/contexts` 要求 `Authorization: Bearer <AI4E_VIS_CONTROL_TOKEN>`，缺失或错误返回403。输入为 `username`（非空用户标识，最多128字符）、可选 `file_roots`（根ID到name/path对象）和scope/sources/bindings；未知顶层字段和无效用户/目录返回422。每根必须是已有绝对目录，根ID只用字母、数字、下划线和连字符。省略 `file_roots` 时继承后端环境默认范围：`AI4E_VIS_FILE_ROOT` 指定单目录，兼容 `AI4E_VIS_FILE_ROOTS` 多目录，均未配置时允许浏览进程可读的整个文件系统。显式清单替代环境默认，不合并；空清单表示无服务器目录浏览权限，null无效。来源绑定及scope由可信宿主决定，不接受浏览器自己登记。

成功201返回context_id、username、来源身份、作用域摘要和workspace_url，不返回目录路径或控制令牌。登记不会修改默认bootstrap。浏览器通过该能力打开本次工作台，GET /api/contexts/{id}和目录响应增加username；目录列表默认进入首个根。用户名是可信来源标识，不能作为认证凭据；前端改变用户名或绝对路径参数不能改变已登记权限。context能力仅在当前进程存在，必须保密定向交付。

本机CLI用--username或context.username，file_roots非空但没有有效用户名时拒绝登记。公网多用户模式不设公共默认context，由可信宿主每次登记。尚未实现Control生产登录接入，上传资产列表仍是原实例边界。


## React统一工作台协议

`object_create` 创建 Slice、Clip、Isosurface、Glyph 或 Streamline 成功后，在同一次场景事务中隐藏目标窗口的输入显示实例并显示新结果；失败不撤下输入，不改其他窗口。之后 `display` 仍只控制指定对象/窗口，不向父子传播。等值面未提供显示场时默认用计算场着色，显式显示草稿（含纯色）优先。请求/响应字段保持不变。

`preview_update.kind` 支持 `plot_over_line`，只显示两端点和连线，不执行取样。流线预览可附目标对象 `id`；若与当前流线及输入匹配，仅暂时隐藏该对象当前窗口的正式种子，清除预览后按最新眼睛和种子显隐恢复，不改科学参数。Probe 的默认参数提供一个标签字段；显式查询 `fields`、标签、侧栏和 CSV 使用同一字段子集，空列表不回退为全部字段，未传字段的既有查询仍返回全部。

唯一传输模型为 `server/src/ai4e_viz/modules/visPhysField/contracts.py`；HTTP快照由 `scripts/contract-check.py` 生成至 [openapi.json](../../contracts/openapi.json)，渲染能力来自同一后端装配生成至 [rendering.json](../../contracts/rendering.json)。修改后执行 `--write` 并生成前端类型；检查使用 `--check`，检查不会覆盖文件。生成文件不能代替真实协议测试。

- `GET /api/capabilities`：业务、渲染模式、视口上限及导出限制。
- `GET /api/phys/sessions/{identity}?context_id=…`：权威科学快照、`scene_revision`、`presentation_revision`、`ui_revision`、`event_seq` 与 `workspace_ui`。
- `GET /api/phys/sessions?context_id=…`：按最近活跃时间列出当前授权上下文下存活的物理场会话摘要（不含渲染连接密钥 `secret`），供外部接入用户正在查看的同一会话。
- `POST /api/phys/sessions/{identity}/commands`：v2包裹 `context_id`、`protocol_version:2`、`request_id`、可选 `expected_scene_revision` 和判别联合 `command`；同身份同请求防重，不同请求或旧修订冲突明确失败。`object_create` 与 `probe_create` 支持可选 `use_defaults: true` 自动合并后端默认科学参数；v1载荷保持独立兼容，不能伪装v2防重。
- `POST /api/phys/sessions/{identity}/commands/batch`：v2强类型批处理事务入口，支持 1~50 步有序声明式命令（含受控加载 `open_file` / `open_source` / `open_example` / `import_job_results`、既有确定性三维命令及 `workspace_ui_update`，拒绝 `preview_update`/`plane_drag` 等实时手势命令）。支持步骤别名 `as` 与 4 类白名单引用（`$alias.source_id` / `id` / `view_id` / `asset_key` 及 `[N]` 下标）、`use_defaults`、`request_id` 幂等重放、`expected_scene_revision` 乐观锁以及 `atomicity: "rollback" | "best_effort"`（默认 `rollback` 全量回滚且修订号不变）。整批成功后每种修订最多递增 1 次；失败返回 `failed_index`、`operation`、`error` 及可选 `available_fields`/`defaults` 诊断提示。
- `POST /api/phys/sessions/{identity}/render`：只读无头实时抓帧，直接复用活跃会话内存 VTK 场景返回 `image/png` 二进制响应，并在响应头携带 `X-VIS-Scene-Revision`、`X-VIS-Presentation-Revision`、`X-VIS-Ui-Revision`。支持 `view_id`、`width`/`height`（64~8192）、`transparent` 及临时 `camera`/`direction` 覆盖（抓帧结束后在 `finally` 自动复原）；不落库、不递增任何修订号。
- `PUT /api/phys/sessions/{identity}/workspace-ui`：独立同步工作台舞台布局（`layout`）、当前焦点（`active_target`）与非三维数据资产/窗口（`data_assets`/`data_windows`），支持可选 `client_id` 回音过滤与 `expected_ui_revision` 乐观锁（冲突返回 409）。仅递增 `ui_revision` 与 `event_seq`，与三维渲染同步链（`scene_revision`/`presentation_revision`）物理隔离，不触发后端三维重算或前端 WebGL 重绘。
- `POST …/queries`：`context_id`与受限`query`，提供默认值、字段、拾取、Probe、线段和图表查询。瞬态提取/查询不改正式科学配置。temporal保持原rows，并附同一组有效数值生成的chart.headers/body，缺帧保留缺失，不填0。
- `WS …/events?context_id=…`：仅发送变化计数（含 `ui_revision` 变更通知）；由会话变更即时唤醒并保留 1s 播放兜底，断线或缺口通过权威快照恢复，不作为持久消息账本。
- `POST …/render-connections`：`context_id`、数值`view_id`、`mode:local|remote`；只返回本会话受控WS地址、有效渲染窗口身份及短作用域连接凭据。Local同步几何、Remote消费图像；二者共用科学场景与相机。

前端工作台根容器 `.vis-workbench` 额外暴露纯观测渲染就绪栅栏属性：`data-scene-revision`、`data-rendered-scene-revision`、`data-ui-revision`、`data-rendered-ui-revision` 与 `data-render-busy`（`"true"` / `"false"`），供外部页面截图工具在 `local` / `remote` 渲染模式及非三维数据视图加载完成后精确等待，避免截到未完成同步的旧帧。外部修改触发 `scene_revision` 变更时，工作台自动清理已被外部删除对象的失效草稿，对仍存在对象的未应用草稿予以保留并给出温和提示，不静默覆盖用户输入。

v2错误保留request_id和服务端实际HTTP状态；验证失败422、上下文错误403、资源缺失404、修订冲突409。浏览器不能自动重放有副作用的请求。事件、业务命令与渲染协议使用独立连接，业务操作只能经过统一业务门面。

`field_info`查询沿真实字段关联与分量返回`range`及`default_value`（有限范围中值，常量取其值，无有效范围为null）。React只在用户换字段/分量且原首值不在新范围时将该默认值写入未应用草稿；重开和同字段手工越界不自动改科学声明。

完整路径定位：`GET /api/server-files/locate?context_id=…&location=…`，返回 `root_id`、根内 `directory` 和可空 `selection:{root_id,path}`。只允许当前上下文原有目录，目录与文件不读内容字节；根外、越界软链接或非VTK文件422，缺失404，权限不足403。可识别复制路径外围成对引号；不展开变量、URL或shell命令。随后仍通过原根身份/相对路径打开接口加载网格，不复制、不移动。

React“隐藏种子”复用现有 `display(id,view,helpers:{seeds_visible:false})` 后再 `preview_clear`，因此球/线/平面、实际点和命名面线框都隐藏；普通取消/切对象仍仅清临时预览。坐标文本中间态只在前端草稿，完整数值转换后提交原统一命令。


## 实时相机联动

沿用授权渲染连接，新增 WSLink RPC `viewport.camera.pose(window_id, camera, origin="")`。`window_id`必须属于本业务会话，未知窗口明确拒绝；不能访问其他会话或回落默认窗口。`camera`为完整声明：`position`、`focal_point`、`view_up`各3个有限数，`clipping_range`为正且递增的2个有限数，`parallel_scale`及`view_angle`为正有限数，`parallel_projection`为布尔值。非法声明拒绝且不改变原相机。返回实际完整姿态。

已联动时发布 `viewport.camera.subscription`，消息对象为 `{view_id, views, camera, origin}`：`view_id`是操作源的业务视图ID，`views`是共享该相机的业务视图ID，`camera`为实际完整姿态。WSLink订阅回调以参数数组承载该消息对象。`origin`仅用于本页识别回音，不作为鉴权。标准Remote鼠标/滚轮亦在过程中推送此消息及相关远程图像。

同页Local显示副本先同帧同步，再通过原WS连接交付后端共享相机；每连接最多一个在途包和一个最新待发姿态，丢弃中间旧帧，防止慢网堆积。实时姿态不计算过滤、不增加科学修订，结束仍走原统一HTTP `camera`命令保存最终状态；工具栏操作先结清在途渲染包。未联动保留原结束回写方式，组外不传播；生命周期结束撤订阅、清队列。HTTP契约和依赖保持不变。


## 中文Swagger文档

后端提供`/docs`（Swagger UI）、`/redoc`和`/openapi.json`。接口按服务与授权、网格与文件、物理场会话、配置与导出分组；摘要、输入参数、业务模型字段、动态命令用途和响应说明使用中文，字段名及枚举值保持原样。Swagger只描述HTTP，WebSocket与WSLink仍查渲染协议说明。

本机当前后端直连地址为`http://127.0.0.1:8094/docs`；前端8091的现有网关只转发`/api/`，`8091/docs`不适用。部署到其他地址时使用实际后端入口的`/docs`，不能从仓库更新推定193已采用。


## 作业结果与追加导入

Studio 宿主模式下，作业清单由 VIS 在 Control 已授权任务的目录（`作业根/<project_id>/<task_id>`）内现场读取，规则见 [Studio同域接入](WEB_CONNECT.md)「任务目录与作业清单」。可信服务器经 `/api/contexts` 登记时仍可显式提供 `job_results` 清单（项目、任务、版本、作业、产物身份与授权根内相对路径）。浏览器不能通过查询参数增加目录权限。

- `GET /api/job-results?context_id=…`：返回当前项目任务的作业结果索引；不返回根身份或服务器绝对路径。
- `POST /api/phys/sessions/{identity}/job-imports`：传 `context_id`、`request_id` 和 `artifact_ids`，先解析全部受权来源，再通过原物理场门面一次追加；保留原资产、过滤器、相机与窗口。同请求身份和同一组产物返回原回执，不重复追加；同请求身份换产物明确拒绝。
- `GET /api/phys/sessions/{identity}/job-imports/{request_id}?context_id=…`：读取该会话已有导入回执；未知结果不得盲目换请求身份重发。回执随内存会话回收，不是重启后持久作业队列。

## Studio 动态接入候选

`feat/vis_webconnect` 新增宿主身份验证、VIS动态context申请与撤销，既有session、统一业务与渲染接口继续复用。调用、权限、环境配置、可信目录/作业映射和入口维护人交接见 [Studio同域接入](WEB_CONNECT.md)。源码候选与正式部署分别验收；当前文档不表示staging入口已接通。

## 任务工作区只读资产接口

- `GET /api/visualizations?context_id=…&include_assets=true` 保留 `items`，增加 `assets`。每棵树包含工作区或命名配置的身份、修订、名称及 `nodes`。节点的 `parent` 指向输入。工作区额外返回 `data`，用固定修订中的序号标识表格和媒体。未传开关时响应不变。
- `POST /api/task-workspace/surface` 在请求体中提供 `context_id`、`job_id`、`version_id` 和作业 `artifact_id`，或在相同上下文和作业下改用 `visualization_id`、`revision`、`node`。自动保存的工作区用 `workspace`。服务端重验来源，沿依赖链仅生成选中对象的表面。二进制响应首行为 UTF-8 JSON，含 `scene` 和 `files`，换行后按清单顺序拼接 VTP。接收端逐个验证名称、长度和 SHA-256。表面上限五百万点，文件合计上限 128 MiB，报告实例还可设置更低上限。
- `GET /api/task-workspace/data` 接受 `context_id`、`job_id`、`version_id`、`revision`、`index`、`kind`（image、video 或 table）。媒体返回文件，数据沿用原预览协议，支持 `offset` 和 `limit` 分页。

项目和任务来自已授权的 VIS 上下文。接口不接受客户端指定的本地路径。已关联其他作业或版本、源失效、修订缺失或超限时拒绝取数，不回退到其他修订。读取不会创建命名配置、工作台会话或持久导出记录。


### 本地委托接口增量

[V16 私有会话、V20 写入、V56 回执、V57 文件及 V49 切面导出](DELEGATED_HTTP.md) 使用独立短期凭据。默认关闭，浏览器调用保留原有权限和操作方式。
