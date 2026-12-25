# Studio 同域接入

以下说明适用于网页会话。另见[无浏览器 HTTP 委托接入](DELEGATED_HTTP.md)，该入口默认关闭。

本文对应 `feat/vis_webconnect` 应用候选。193 容器已于 2026-12-03 启用宿主认证（见文末「193 采用记录」）；staging 入口的 `/vis-backend/` 路由尚未生效。Compute 不转发。

## 调用步骤

1. Studio 读取 `/vis-config.json`，默认 `{"visBaseUrl":"/vis-backend"}`。它是公开运行时配置，可由部署静态文件覆盖，不包含账号、令牌或内部地址；仅允许同源路径。`VITE_VIS_CONTEXT_ID` 不再是生产初始化条件。
2. 浏览器使用当前Control登录Cookie及 `X-CSRF-Token` 调用 `POST /vis-backend/api/access-contexts`，body仅传 `project_id`、`task_id`。VIS从Control既有 `/account/profile`、项目详情、任务详情验证真实身份和访问权限，生成context。不会信任浏览器提交的用户名、角色、目录。
3. 以返回的context创建 `/api/phys/sessions`。Context是授权范围，Session是独立科学场景；多个会话可属于同一context。Cookie不是这两个ID，不写入VIS数据库。
4. 所有HTTP业务带原有body/query context或 `X-VIS-Context`（URI编码）。多处身份不一致拒绝；缺省Content-Type、大小写和application/*+json与普通JSON采用相同校验。上传用该header。同一context的HTTP操作与任务切换串行，不能把旧任务的写权限带到新任务。启用宿主模式后列表和资产加载均按当前用户隔离，旧无拥有者资产不自动公开。
5. 事件与Trame渲染WS保持同一context/session及公开路径前缀。浏览器自动带Cookie，VIS核对精确Origin并用Cookie中的CSRF配对值向Control验证。连接默认每10秒复核，失效/撤权后关闭。Cookie过期后需现有宿主登录恢复，不长期保存旧Cookie维持连接。
6. `DELETE /api/access-contexts/{context_id}` 撤销自己的授权并回收worker；Studio登出或工作空间身份变更时调用。可信服务器登记 `/api/contexts` 的内部控制令牌不进入浏览器，生产模式不能回退独立站 `/api/bootstrap`。维护方可通过仅服务器持有的 `X-Control-Token` 调用 `DELETE /api/contexts/{context_id}` 收回指定授权；不得把控制令牌交给Studio。后台也会回收已到期/撤销授权的worker。

切项目/任务仍先提示，取消不动场景；确认打开作业导入时，申请接口额外传自己的context_id，在原context和原worker中切换目标任务，不清空已导入数据。版本/Job切换不重建授权。VIS保留已导入任务集合，并持续检查这些任务的访问权。保存作用域跟随明确选中的当前任务；已有固定配置身份不能跨作用域读取或覆盖。

成功加载的来源绑定保存在VIS自己的授权记录中，不复制网格。刷新或重新登录后新context仍创建空场景，但会恢复同用户、同保存作用域的历史来源映射，以便实际应用保存配置或导出。历史记录只提供固定引用：每个原任务重新核对当前Control权限，每个原路径重新核对是否仍在当前任务目录内；本人上传和显式包案例使用对应来源门面。已撤销的任务或目录不因历史记录恢复权限，实际加载仍严格复核内容身份。登出后即使卸载时的DELETE因Cookie已失效而失败，已接受的WS监督也会在下一次复核发现登录失效时撤销授权并停止worker；Control暂时不可用只关闭连接，不永久撤销有效授权。

## VIS 后端运行配置

- `AI4E_VIS_CONTROL_URL`：193可访问的Control API根，包含 `/api/v1`。开启后启用宿主认证；未配置时申请接口返回503，原独立站模式兼容保留。
- `AI4E_VIS_PUBLIC_ORIGIN`：外侧精确来源，例如 `https://staging.foundry.uniforceai.com`，不能用通配符。193内侧仍可为HTTP。
- `AI4E_VIS_RUNS_ROOT` / `AI4E_VIS_WORK_ROOT`：作业根，与 Compute 的 `AWF_RUNS_ROOT` / `AWF_WORK_ROOT` 同一约定。`AI4E_VIS_RUNS_ROOT` 优先；未设置时取 `AI4E_VIS_WORK_ROOT/runs/id`。必须是容器内可读的绝对路径。见下文「任务目录与作业清单」。
- `AI4E_VIS_ACCESS_ROOT`：本地POSIX输出根，服务端按用户、项目、任务的摘要隔离保存配置与导出。不是原网格目录；SQLite、临时文件不放OSSFS2。
- `AI4E_VIS_CONTEXT_TTL`：授权有效秒数，默认28800，至少60。`AI4E_VIS_AUTH_RECHECK_SECONDS` 默认10，用于长连接复核。CSRF Cookie改名时配置 `AI4E_VIS_CSRF_COOKIE`，与Studio/Control保持一致。

## 任务目录与作业清单

授权以 Control 为准，VIS 不再审批目录（2026-12-04 起，取代原 `AI4E_VIS_ACCESS_POLICY` 白名单）：

- 任务目录 = `作业根/<project_id>/<task_id>`，与 Compute 的布局 `<project_id>/<task_id>/<version>-r<revision>/<job>` 一致。
- 申请授权时只判断目录是否存在，不遍历。存在就作为只读目录「作业结果」（根身份 `runs`）显示，`target.file_sources_configured=true`。
- 不存在、作业根未配置，或标识不是单段名称（含 `..`、斜杠或以点开头）时，工作台照常打开，目录和作业清单为空，`file_sources_configured=false`。Studio 据此提示「该任务的作业目录不存在」。作业根未配置时 VIS 另记一条警告日志。
- 浏览和打开文件仍限制在任务目录内，不能经 `../` 或符号链接跳出。不继承独立站的 `AI4E_VIS_FILE_ROOT` / `AI4E_VIS_FILE_ROOTS`。
- `GET /api/job-results` 现场遍历任务目录：只收已结束（有 `run_report.json`）的作业，每个节点只取 `outputs/<节点>/attempts/` 下最新一次尝试的可视化文件，忽略符号链接。版本目录 `v1-r2` 映射为 Control 的版本 `v1`，作业目录名即 Control 的作业 ID。进程内按运行报告修改时间缓存。状态和提交时间仅为占位，Studio 以 Control 的版本和作业列表过滤并显示其状态。
- 产物身份为 `jr_` + `sha256("<project>/<task>/<任务内相对路径>")` 前 32 位，与原生成脚本相同，已保存场景的来源切换后仍可恢复。

## staging入口采用条件

平台入口需要独立路由 `/vis-backend/` 到 `http://10.0.1.193:24569/`，剥离外侧前缀；HTTP与WS使用同一上游，转发Cookie、CSRF、Origin和Upgrade，设置足够的WS超时，禁止缓存授权响应。浏览器只连接staging；193不需要额外HTTPS证书。配置公共域名时仍然是外侧入口域名，不把浏览器指到193。

若平台采用Nginx，以下只是维护人审阅候选，不写入Studio受控发布器：

```nginx
# http级别
map $http_upgrade $vis_connection { default upgrade; '' close; }
# staging server级别
location /vis-backend/ {
    proxy_pass http://10.0.1.193:24569/;
    proxy_http_version 1.1;
    proxy_set_header Host $host;
    proxy_set_header Upgrade $http_upgrade;
    proxy_set_header Connection $vis_connection;
    proxy_set_header Origin $http_origin;
    proxy_read_timeout 3600s;
    proxy_send_timeout 3600s;
    proxy_no_cache 1;
}
```

还需允许网关→193:24569、193→Control的网络；Cookie Path/Domain须覆盖外侧 `/vis-backend`。Studio生产Nginx来自受控构建机，改前端仓 `deploy/nginx.conf` 不等于此路由生效。本次不改发布器、GitOps、Control或Compute。

采用后按真实用户验证health JSON、申请context、申请session、事件WS和Local/Remote渲染，再验证另一用户拒绝、登出关闭连接、作业索引与真实文件。未做正式入口验收前，不能报告staging已恢复。

## 193 采用记录（2026-12-03）

- 镜像不变：`dojo-vis:blunt-fin-volume-20261202`；挂载、网络别名（`vis-server`/`dojo-vis`）、资源限制与端口 `10.0.1.193:24569` 均沿用原容器。
- 新增环境：`AI4E_VIS_CONTROL_URL=https://staging.foundry.uniforceai.com/api/v1`、`AI4E_VIS_PUBLIC_ORIGIN=https://staging.foundry.uniforceai.com`、`AI4E_VIS_ACCESS_ROOT=/data/access`（宿主 `/opt/AI4E/dojo-vis/data/access`，属主10001）。模板见 `deploy/staging-webconnect.env.example`。
- 任务目录策略（同日后续变更）：`AI4E_VIS_ACCESS_POLICY=/config/access/access-policy.json`。
  - 宿主侧 `/opt/AI4E/dojo-vis/config/access` 只读挂载到容器。
  - 策略由 `/opt/AI4E/dojo-vis/bin/gen-access-policy.py`（仓库副本已于 2026-12-04 随白名单机制删除）按 Compute `AWF_RUNS_ROOT` 布局 `<project_id>/<task_id>/<version>/<job>` 生成：每个任务一个只读目录 `runs`（显示名「作业结果」），指向 `/mnt/oss/staging/ai4e/workflow/runs/id/<project_id>/<task_id>`。`job_results` 为空。
  - `/etc/cron.d/dojo-vis-access-policy` 每分钟刷新一次；内容不变时不重写，新任务目录约一分钟后出现。
  - 目录挂载：宿主 `/mnt/oss/staging` 的 ossfs2 没有 `allow_other`，容器用户 10001 无法读取。因此改为把同一 bucket 带 `allow_other` 的 `/mnt/oss-airflow/staging/ai4e/workflow/runs/id` 以 `ro,rslave` 挂到容器内的 `/mnt/oss/staging/ai4e/workflow/runs/id`。
  - 首次生成 53 个任务；容器内用 `task_policy` 逐条校验通过。
  - 变更前的容器保留为 `dojo-vis-before-access-policy-20261203`（已停止）。环境文件备份为 `runtime.private.env.before-policy`，容器快照为 `before-policy.private.json`。
- 记录与回退材料：`/opt/AI4E/dojo-vis/releases/20261203-webconnect-staging/`（`before.private.json`、`data-before.tar.gz`、`runtime.private.env`、`deployed.json`）；旧容器保留为 `dojo-vis-before-webconnect-staging-20261203`（已停止）。回退：停止并删除新 `dojo-vis`，恢复数据备份，将旧容器改回原名并启动。
- 现场验证：`/api/health` 200；无Cookie申请 `403 vis_csrf_required`；伪造Cookie申请经Control校验返回 `401 vis_control_access_denied`（193→Control 可达）。真实用户登录的 context/session/WS 验收待 staging 入口接通后进行。

### 2026-12-04：入口跳转与上传上限

- 原问题：`http://10.0.1.193:24569/` 返回 `302 Location: http://10.0.1.193:8080/workspace/`。来源是 `dojo-vis-web` 的 `location = / { return 302 /workspace/; }`：nginx 默认生成绝对跳转，并带上了容器内端口 8080。
- 修正（`deploy/nginx.react.conf`）：
  - server 级 `absolute_redirect off`，根路径改为相对跳转 `return 302 workspace/`。经 Studio 代理访问时会落在 `/vis-backend/workspace/`，直连时为 `/workspace/`。
  - `/api/` 改为 `client_max_body_size 0` 加 `proxy_request_buffering off`，即上传不设上限。
- 193 采用：镜像 `dojo-vis-web:webconnect-20261204-redirect`，在原 `webconnect-20261201-8104ab0b` 的基础上只替换 `default.conf`，端口、网络和别名不变。旧容器保留为 `dojo-vis-web-before-redirect-20261204`（已停止）。记录位于 `/opt/AI4E/dojo-vis/releases/20261204-web-redirect/`。
- 现场验证：根路径 `302 Location: workspace/`；`/api/health` 200；`/workspace/` 200；未登录申请 context 返回 `403 vis_csrf_required`。
- Studio 使用的路径（相对 `https://staging.foundry.uniforceai.com/vis-backend`）：
  - API：`/api/...`
  - 健康检查：`/api/health`
  - 事件 WebSocket：`/api/phys/sessions/{sid}/events?context_id=…`
  - 渲染 WebSocket：`/api/phys/view/{context_id}/{view}/ws`，由会话返回的相对 `ws_url` 给出。
  - 根路径是独立站入口，Studio 不使用。

### 2026-12-04：文件范围门禁（vis_file_scope_not_configured）

- 现象：接入 staging 后，申请 context 返回 `503 vis_file_scope_not_configured`，Studio 显示「可视化服务连接失败」。
- 原因：现网镜像 `dojo-vis:blunt-fin-volume-20261202` 的 `access.py` 要求必须配置 `AI4E_VIS_FILE_ROOT` 或 `AI4E_VIS_FILE_ROOTS`，否则拒绝申请。当前仓库代码（`server/src/ai4e_viz`）已去掉这道门禁，并在响应中增加 `target.file_sources_configured`，即仓库比镜像新。下次用仓库代码重建镜像后，该变量不再是必需项，但保留它也无害。
- 193 采用：在 `runtime.private.env` 中加入
  `AI4E_VIS_FILE_ROOTS={"本地作业结果":"/var/lib/ai4e/runs","OSS 作业结果":"/mnt/oss/staging/ai4e/workflow/runs/id"}`。
  变更前的容器保留为 `dojo-vis-before-file-roots-20261204`（已停止），备份文件为 `runtime.private.env.before-file-roots` 和 `before-file-roots.private.json`。
- 现场验证：真实用户在 staging 打开任务后，context 申请返回 201，事件与渲染 WebSocket 均返回 101，心跳返回 200。
- 容量提醒：193 根盘已用 94%（约剩 18G）。上传不设上限后需关注磁盘水位。

### 2026-12-04：仓库改为按作业根动态确定任务目录（193 尚未采用）

- 仓库删除 `AI4E_VIS_ACCESS_POLICY` 与 `deploy/gen-access-policy.py`，改用 `AI4E_VIS_RUNS_ROOT` / `AI4E_VIS_WORK_ROOT`，规则见「任务目录与作业清单」。
- 193 仍运行旧镜像与白名单，未改动。采用新镜像时：在 `runtime.private.env` 中删除 `AI4E_VIS_ACCESS_POLICY`，加入 `AI4E_VIS_RUNS_ROOT=/mnt/oss/staging/ai4e/workflow/runs/id`（沿用现有只读挂载）；撤掉 `/etc/cron.d/dojo-vis-access-policy` 与 `/config/access` 挂载。新代码不需要 `AI4E_VIS_FILE_ROOTS`，保留也不影响宿主授权。

## iframe 接入（Studio 双模式）

Studio 有两种接入方式，由其公开配置 `vis-config.json` 的 `mode` 选择：`embedded` 直接嵌入工作台包，`iframe` 用 iframe 打开本仓库发布的嵌入页 `<visBaseUrl>/workspace/frame.html`。VIS 自己的独立页面 `/workspace/` 不走 iframe。两种方式用同一份工作台源码（见 `frontend/README.md`「与 Studio 同步」）。

iframe 地址经 Studio 的 `/vis-backend/` 转发，与 Studio 同源：登录 Cookie 与 `X-CSRF-Token` 照常可用，上文的授权、会话与 WS 规则不变。网关对工作台页面返回 `Content-Security-Policy: frame-ancestors 'self'`，只有同源页面能嵌入。嵌入页按自身地址推导服务根（`/vis-backend/workspace/frame.html` → `/vis-backend`）。

分工：Studio 申请与撤销授权、显示作业导入对话框和进入时的导入提示；嵌入页只运行工作台和科学会话。

### 消息协议（`frontend/src/frame/`，版本 1）

1. 嵌入页每 500ms 向父窗口发 `{type:'vis:hello',protocol}`，直到收到授权。
2. 宿主只接受同源、来自目标 iframe 的 hello；版本一致时建 `MessageChannel`，发 `{type:'vis:init',protocol,init:{contextId,visible,csrfCookie?,labels?}}` 并交出端口。此后双方只在该端口通信。版本不一致双方都显示错误，不建会话。
3. 宿主 → 嵌入页：`vis:import{requestId,ids}` 追加作业结果；`vis:receipt{requestId}` 查询已提交导入的回执；`vis:visible{value}`。
4. 嵌入页 → 宿主：`vis:session-ready{sessionId}`、`vis:dirty{value}`、`vis:request-import`（用户点「文件 → 导入作业」）、`vis:result{requestId,ok,value | error{message,status}}`。工作台未就绪时以 409 明确失败；网关超时等未知结果保留原状态，宿主据此转回执查询。
5. 嵌入页重新加载会再次握手，宿主用同一授权重新交接并清除依赖旧会话的状态。

无宿主调试：已登录 Studio 的浏览器直接打开 `…/workspace/frame.html?project=<项目>&task=<任务>`，嵌入页自己调用 `POST /api/access-contexts` 申请授权，不提供作业导入入口。
