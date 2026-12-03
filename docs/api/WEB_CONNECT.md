# Studio 同域接入

本文对应 `feat/vis_webconnect` 应用候选，不表示 staging 路由或193容器已经更新。Compute 不转发。

## 调用步骤

1. Studio 读取 `/vis-config.json`，默认 `{"visBaseUrl":"/vis-backend"}`。它是公开运行时配置，可由部署静态文件覆盖，不包含账号、令牌或内部地址；仅允许同源路径。`VITE_VIS_CONTEXT_ID` 不再是生产初始化条件。
2. 浏览器使用当前Control登录Cookie及 `X-CSRF-Token` 调用 `POST /vis-backend/api/access-contexts`，body仅传 `project_id`、`task_id`。VIS从Control既有 `/account/profile`、项目详情、任务详情验证真实身份和访问权限，生成context。不会信任浏览器提交的用户名、角色、目录。
3. 以返回的context创建 `/api/phys/sessions`。Context是授权范围，Session是独立科学场景；多个会话可属于同一context。Cookie不是这两个ID，不写入VIS数据库。
4. 所有HTTP业务带原有body/query context或 `X-VIS-Context`（URI编码）。多处身份不一致拒绝；缺省Content-Type、大小写和application/*+json与普通JSON采用相同校验。上传用该header。同一context的HTTP操作与任务切换串行，不能把旧任务的写权限带到新任务。启用宿主模式后列表和资产加载均按当前用户隔离，旧无拥有者资产不自动公开。
5. 事件与Trame渲染WS保持同一context/session及公开路径前缀。浏览器自动带Cookie，VIS核对精确Origin并用Cookie中的CSRF配对值向Control验证。连接默认每10秒复核，失效/撤权后关闭。Cookie过期后需现有宿主登录恢复，不长期保存旧Cookie维持连接。
6. `DELETE /api/access-contexts/{context_id}` 撤销自己的授权并回收worker；Studio登出或工作空间身份变更时调用。可信服务器登记 `/api/contexts` 的内部控制令牌不进入浏览器，生产模式不能回退独立站 `/api/bootstrap`。维护方可通过仅服务器持有的 `X-Control-Token` 调用 `DELETE /api/contexts/{context_id}` 收回指定授权（例如目录策略改变后）；不得把控制令牌交给Studio。后台也会回收已到期/撤销授权的worker。

切项目/任务仍先提示，取消不动场景；确认打开作业导入时，申请接口额外传自己的context_id，在原context和原worker中切换目标任务，不清空已导入数据。版本/Job切换不重建授权。VIS保留已导入任务集合，并持续检查这些任务的访问权。保存作用域跟随明确选中的当前任务；已有固定配置身份不能跨作用域读取或覆盖。

成功加载的来源绑定保存在VIS自己的授权记录中，不复制网格。刷新或重新登录后新context仍创建空场景，但会恢复同用户、同保存作用域的历史来源映射，以便实际应用保存配置或导出。历史记录只提供固定引用：每个原任务重新核对当前Control权限，每个原路径重新核对当前目录策略；本人上传和显式包案例使用对应来源门面。已撤销的任务或目录不因历史记录恢复权限，实际加载仍严格复核内容身份。登出后即使卸载时的DELETE因Cookie已失效而失败，已接受的WS监督也会在下一次复核发现登录失效时撤销授权并停止worker；Control暂时不可用只关闭连接，不永久撤销有效授权。

## VIS 后端运行配置

- `AI4E_VIS_CONTROL_URL`：193可访问的Control API根，包含 `/api/v1`。开启后启用宿主认证；未配置时申请接口返回503，原独立站模式兼容保留。
- `AI4E_VIS_PUBLIC_ORIGIN`：外侧精确来源，例如 `https://staging.foundry.uniforceai.com`，不能用通配符。193内侧仍可为HTTP。
- `AI4E_VIS_ACCESS_POLICY`：可信任务目录和作业索引JSON文件。没有配置该文件、没有匹配项目/任务，或任务没有目录时，已通过 Control 授权的工作台仍可打开。服务器目录为空，不继承 `AI4E_VIS_FILE_ROOT` / `AI4E_VIS_FILE_ROOTS` 等独立站默认范围。申请响应的 `target.file_sources_configured` 为 `false`，供 Studio 提示。上传、内置案例和会话仍按原权限使用。
- `AI4E_VIS_ACCESS_ROOT`：本地POSIX输出根，服务端按用户、项目、任务的摘要隔离保存配置与导出。不是原网格目录；SQLite、临时文件不放OSSFS2。
- `AI4E_VIS_CONTEXT_TTL`：授权有效秒数，默认28800，至少60。`AI4E_VIS_AUTH_RECHECK_SECONDS` 默认10，用于长连接复核。CSRF Cookie改名时配置 `AI4E_VIS_CSRF_COOKIE`，与Studio/Control保持一致。

策略示例（路径和索引由部署者用真实数据填写；目录必须在容器中已挂载）：

```json
{
  "tasks": [{
    "project_id": "prj_example", "task_id": "tsk_example",
    "file_roots": {"results": {"name": "当前任务结果", "path": "/mnt/results/authorized-task"}},
    "job_results": [{
      "artifact_id": "job-1-result", "project_id": "prj_example", "task_id": "tsk_example",
      "version_id": "v1", "job_id": "job-1", "submitted_at": "2026-12-01T00:00:00Z",
      "status": "succeeded", "name": "volume.vtu", "root_id": "results", "relative_path": "v1/job-1/volume.vtu"
    }]
  }]
}
```

`job_results: []`表示真实无索引，作业树可以显示Control的版本/Job但不会猜磁盘地址。当前不包含生产Control→VIS自动结果索引同步；维护人需采用真实任务映射，不能用样例冒充。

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
