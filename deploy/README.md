# 独立 VIS 运维

本仓库提供 Python wheel、本地服务管理工具及193的Docker部署声明。安装和本机回退见 [运行指南](../STANDALONE.md)。不通过Compute或GitOps转发VIS。193现网容器自2026-12-03起已启用Studio同域宿主认证（Control登录），私有环境模板见`staging-webconnect.env.example`，采用记录见[WEB_CONNECT](../docs/api/WEB_CONNECT.md)。

服务使用一个HTTP/WS入口，内部每会话启动同机Trame/VTK进程。部署需提供VTK可用的渲染环境、明确运行根、可信来源和输出作用域。反向代理需允许WebSocket并保持资源与会话路径；不通过Compute转发。

## 193 Docker更新

`Dockerfile.runtime`复用已经验证的Python 3.12、VTK/EGL运行镜像，使用`--no-deps`只替换当前wheel。构建目录放入Dockerfile和`ai4e_viz-0.2.0-py3-none-any.whl`，必须指定`BASE_IMAGE`（现场已有tag，先核对实际镜像ID）与`SOURCE_REVISION`。BuildKit的FROM不能用裸本地image ID代替镜像名；不自动拉取或更新基础依赖。构建上下文只包含Dockerfile和wheel，证书、私钥与控制文件排除在外。

`compose.193.yaml`通过环境变量选择镜像、监听地址、端口、容器名和运行路径；默认正式入口为`http://10.0.1.193:24569/workspace/`。`VIS_CONTEXT_FILE`使用`context.193.example.json`格式；每次用户授权也可通过现有`POST /api/contexts`登记，不需重启。启动context是本机独立模式，不作为公网多用户身份系统。

服务器上准备`VIS_CONTROL_ENV`指定的私有文件（权限0600），内容为`AI4E_VIS_CONTROL_TOKEN=<随机控制凭据>`。可在同一文件加入 `AI4E_VIS_FILE_ROOT=/var/lib/ai4e/runs` 作为默认浏览限制；未设置或为空时可浏览容器内全部进程可读目录。若启动context显式声明 `file_roots`，则优先采用该清单，需省略该字段才使用环境默认。不要提交该私有文件、把它发给浏览器，或输出完整`docker inspect`/`compose config`中的凭据。

典型参数如下；候选验证时使用独立数据副本、容器名和回环端口，正式替换前保留旧容器、镜像及停机一致的数据备份：

```bash
export VIS_IMAGE=dojo-vis:<本次唯一版本>
export VIS_DATA_DIR=/opt/AI4E/dojo-vis/data
export VIS_CONTEXT_FILE=/opt/AI4E/dojo-vis/releases/<本次版本>/context.json
export VIS_CONTROL_ENV=/opt/AI4E/dojo-vis/releases/<本次版本>/control.env
docker compose -p dojo-vis-<本次版本> -f compose.193.yaml up -d
```

`/var/lib/ai4e/runs`只读挂入容器，默认用户从该授权根浏览。193 NAS目录归属24001组，容器通过`VIS_RUNS_GID`（默认24001）补充该组，不改变NAS权限、不改为root服务。原文件不复制、不移动；容器路径和宿主路径一致。已有示例保存配置需要的旧绑定可保留在可信context的`bindings`中，`sources`仍为空，避免默认加载案例。回退停止新容器，恢复停机数据备份，再启动保留的旧容器；未确认前不清理旧材料。

## NAS与OSSFS2边界

- 结果来源仅使用列目录、元数据、顺序读取和VTK读取；可读挂载目录复用同一授权接口。列表不计算内容摘要，打开及固定修订核验仍可能多次完整读取文件，大文件和OSS请求延迟需单独评估。
- `/data`必须放本地POSIX盘；SQLite/WAL、任务单人编辑租约锁表（`vis_workspace_locks`）、`flock`、临时文件、`fsync`和`os.replace`用于运行状态、锁、保存与导出，不能据只读成功就认定在OSSFS2上写入安全。授权scope也应指向本地`/data`。
- 任务级共享工作区写入OSS前缀 `AI4E_VIS_WORKSPACE_ROOT`（默认 `OSS_MOUNT_PATH/ai4e/vis/workspaces`，193 宿主需将 `/mnt/oss-airflow/staging/ai4e/vis/workspaces` 可写挂入容器 `/mnt/oss/staging/ai4e/vis/workspaces`）：只使用单次顺序创建写入不可变修订 JSON（`revisions/<rev:06d>-<hash12>.json`），绝不在 OSS 目录建锁文件、SQLite 或执行 `os.replace`。可通过 `AI4E_VIS_LOCK_TTL_SECONDS`（默认 30）与 `AI4E_VIS_LOCK_IDLE_SECONDS`（默认 30）调整单人锁租约与空闲自动刷盘释锁时长。
- runs挂载使用`rslave`以接收宿主后续子挂载；宿主祖先需共享传播，容器子挂载的实际只读属性仍须现场回读。若替换的是整个runs挂载而不是子挂载，应重建容器并核验新挂载。新增OSS根必须先完成宿主挂载、容器可见性及授权，不自动开放其他机器路径。
- 选择已完成且不再改写的结果文件；OSS目录缓存、同路径覆盖和复合VTK依赖可见性不能当成本地原子发布。未实际挂载OSSFS2时，明确报告未实测，不以NAS验证替代。

生产认证、Control授权交接、跨域/WSS与Linux渲染尚需独立设计及实测，不能用本地隔离入口代替。

## VIS 自身提供 HTTPS

`compose.https.yaml` 是 `compose.193.yaml` 的可选叠加：复用同一个 VIS 容器、路由和端口，由已有 Uvicorn 直接加载证书，浏览器通过 HTTPS/WSS 连接，不经 Compute 或额外代理。

先设置上述部署参数，并准备 `VIS_TLS_DIR` 中的 `fullchain.pem`、`privkey.pem`。证书必须包含访问域名（IP访问则需IP SAN）、提供完整链并受客户端信任；容器用户10001需能读取证书和私钥。目录及私钥由服务器维护，不放进镜像、Git或浏览器。续期替换证书后需重启获授权的 VIS 实例。

```bash
export VIS_TLS_DIR=/opt/AI4E/dojo-vis/tls
# 执行前记录当前容器、镜像、端口和数据备份；这会将所选VIS端口改为TLS。
docker compose -p dojo-vis-<本次版本> \
  -f compose.193.yaml -f compose.https.yaml up -d
```

入口为 `https://<证书匹配的地址>:<VIS_PORT，默认24569>/workspace/`。验证证书链与域名、页面、真实Trame WSS及文件打开；不能只测HTTPS首页。Compute只配置浏览器可达的 `AWF_VIS_URL`，通过iframe嵌入，不安装Trame/VTK或WebSocket代理依赖。

193内网/VPN部署使用 `vis-staging.foundry.uniforceai.com`，其内网A记录应指向 `10.0.1.193`，端口沿用24569；预期入口为 `https://vis-staging.foundry.uniforceai.com:24569/workspace/`。仅在内部DNS与VPN客户端可达路径上采用，不创建公网A记录或公网监听。域名确定不代表DNS和证书已采用；私钥在193生成，签发方接收CSR后提供匹配的完整证书链，私钥不离开服务器。客户端也需将该域名交给内网DNS解析，不能依赖公共DNS查到私有记录。

新证书或网络未就绪时保留原HTTP服务。候选验证必须使用独立运行根及回环监听，不与正式实例同时写同一数据目录。回退停新容器，恢复保留的HTTP容器及原端口；TLS文件保留在服务器，不清理既有数据。

## React前后端组合候选

新工程将后端wheel与前端`frontend/dist-site`分别构建。`compose.react.yaml`为独立候选声明：`vis-web`只提供静态站点和VIS自身HTTP/WS转发，`vis-server`保持私有8091，不经Compute。`Dockerfile.frontend`使用已构建静态资源；从仓库根作为构建上下文。后端运行镜像按`Dockerfile.runtime`交付，不能把只改源码当成镜像已更新。

分别指定`VIS_SERVER_IMAGE`与`VIS_FRONTEND_IMAGE`，原`VIS_DATA_DIR`/可信context/控制文件继续由部署者注入。先在独立回环端口、数据副本验证；不要直接运行候选compose覆盖现有193端口。正式替换需当次授权，记录两个镜像digest、旧容器/静态资源和停机一致性状态备份；回退恢复两端及匹配状态，不只降后端镜像。

新网关样例默认HTTP，仅为组合候选；已有后端直连TLS声明不等于网关已经采用证书。正式入口若当前为HTTPS，应在获授权更新时明确保留TLS终止、可信证书与WSS，不能退回HTTP或把内网证书候选当已生效。NAS/OSSFS2边界继续适用。

## Studio 嵌入页与 193 开发路径

站点构建同时产出 `frame.html`（Studio iframe 模式的嵌入页，协议见 [WEB_CONNECT](../docs/api/WEB_CONNECT.md)「iframe 接入」）。网关对 `/workspace/` 与 `/workspace-dev/` 都返回 `frame-ancestors 'self'`。

- 正式发布：`scripts/release-web-193.sh`。前端与网关改动须已提交；在 193 构建 `dojo-vis-web:frame-<时间>-<提交>`，旧容器改名保留，验证 `/workspace/`、`frame.html`、`/api/health` 与嵌入限制头，失败自动回退；手动回退 `scripts/release-web-193.sh rollback <旧容器名>`。只替换网关，后端容器不动。
- 开发迭代：`scripts/dev-push-193.sh`。本机构建后拷入运行中网关容器的 `/workspace-dev/`，约半分钟生效，不影响正式路径；容器重建后需重推。Studio 侧在浏览器执行 `localStorage.setItem('foundry.vis.frameUrl','/vis-backend/workspace-dev/frame.html')` 后刷新即用开发版，删除该项恢复正式版。

## 作业结果索引

2026-12-04 起不再生成访问策略文件。VIS 按 `AI4E_VIS_RUNS_ROOT`（或 `AI4E_VIS_WORK_ROOT/runs/id`）
直接确定任务目录 `<项目>/<任务>`，打开作业导入时现场遍历 `<版本>-r<修订>/<作业>`；规则见
[Studio同域接入](../docs/api/WEB_CONNECT.md)「任务目录与作业清单」。部署时只需把 Compute 作业根
只读挂载进容器，并设置上述变量；无需定时任务。

定向验证：`uv run --no-sync python -P -m pytest server/tests/test_job_imports.py server/tests/test_webconnect_access.py -q`。
