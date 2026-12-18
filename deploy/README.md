# VIS 与 Report 单容器部署

正式运行只使用一个 VIS_IMAGE 和一个 Compose 服务 vis。容器内 Nginx 监听 8080，提供 /workspace/ 并代理 /api/（含 WebSocket）和 /report/。VIS 和 Report 后端分别监听容器回环 8091、8092。主进程监控三个子进程，任一退出会停止其余进程，交由 Docker 按策略整体重启。VIS 与报告共用容器的资源与故障范围，数据分别持久化。

## 发行方构建

在该仓库 deploy 目录下使用 Linux x86_64 Docker 和 Python 3。现有 VIS、Web、Report 三个发行镜像仅在构建机使用。默认版本写在 Dockerfile.combined，需匹配 Debian 12、Python 3.12、Alpine Nginx 及对应图形库。更换输入时通过 --build-arg 指定 VIS_BASE、WEB_BASE、REPORT_BASE，复查兼容性。镜像包含启动代码和 Nginx 配置。更新代码后重建镜像并更新发布清单。

```bash
export VIS_IMAGE=dojo-vis-report:db59f2b-d508e49-v1
bash build-combined.sh
docker image inspect --format '{{.Id}}' "$VIS_IMAGE"
docker image save -o vis-report.tar "$VIS_IMAGE"
sha256sum vis-report.tar
```

## 使用交付镜像


整套部署请从交付包根目录执行 `bash deploy.sh --init`、填写站点配置、`bash deploy.sh`、`bash start.sh`、`bash verify.sh`。总入口自动生成本目录的 .env，修改站点配置后重新部署。下文仅供单独部署本模块时使用。

在本目录使用 Bash、Python 3、Docker 和 Compose v2（193 验证为 2.26.1）。先准备私有 `.env`，使用目标机的绝对路径。模板不带真实口令，已有文件不要覆盖。宿主环境同名变量的优先级高于 `.env`，操作前清除冲突变量。使用 root 或具备目标目录属主设置权限的部署身份。

```bash
umask 077
test -e .env || cp .env.example .env
# 编辑 .env，指定独立 RUNTIME_NETWORK，按下文准备挂载和外部依赖
bash deploy.sh
bash start.sh
```

`deploy.sh` 准备镜像和目录，创建或复用共享桥接网络，不启动服务。默认复用本地镜像。用 `PULL_IMAGES=1 bash deploy.sh` 拉取固定仓库摘要，或 `IMAGE_ARCHIVE=/path/to/images.tar IMAGE_SHA256=可信归档摘要 bash deploy.sh` 离线导入，镜像名须匹配归档内标签。对照输出的镜像 ID 和受信清单。多镜像模块可由一次 docker save 打成单包。设置 `EXPECTED_DOCKER_ROOT` 可阻止脚本误用其他引擎。

已有部署条件下可直接启动，命令与 `start.sh` 使用同一份 Compose。修改部署变量后重新 up，更新镜像后按需使用 --force-recreate。在工作负载空闲时操作。勿使用 down -v 清除数据。

```bash
docker compose --env-file .env -f compose.yaml config --quiet
docker compose --env-file .env -f compose.yaml up -d --wait --wait-timeout 300
```

同机的三个项目必须使用不同的 COMPOSE_PROJECT_NAME 和同一个专属外部桥接网络。独立入口会按名称复用或创建网络。如需固定子网可预建，整套交付时由总入口按 NETWORK_SUBNET 创建并核对目录归属。不同部署环境使用不同网络，避免服务别名冲突。绑定默认仅回环，远端浏览器使用受控转发或经授权网关。

VIS_IMAGE 指定预构建合并镜像。VIS_DATA_DIR 与 REPORT_DATA_DIR 必须为两个独立 UID 10001 私有目录。HOST_WORK_ROOT/runs/id 需已存在且对 VIS 可读，AWF_WORK_ROOT 与 Compute 一致。REPORT_CONTROL_URL 需为实际 Control API 根（含 /api/v1）。AI4E_VIS_PUBLIC_ORIGIN 指向浏览器的 VIS 来源，VIS_FRAME_PARENT 是唯一允许嵌入的可信宿主来源。AI4E_VIS_CONTROL_URL 为空时只适用于私有单用户测试，指向 Control 时使用授权上下文。保持 VIS_ADMIN_TOKEN 和 AI4E_VIS_CONTROL_TOKEN 独立、随机且至少 32 字符。

管理路由使用 Authorization Bearer，禁止把管理令牌交给浏览器。管理路由由唯一 VIS API 进程处理。GET /api/admin/config 返回 revision、active、saved、restart_required 及 pending_source。POST /api/admin/config/modify 接收如 `{"revision":0,"changes":{"AI4E_VIS_LOCK_TTL_SECONDS":"47"}}`，POST /api/admin/config/reset 接收当前 revision 的对象。修订冲突返回 409，非法参数 422，鉴权失败 401。锁 TTL 和鉴权缓存时间可在线更新。目录仅允许现有挂载根内子目录，Control URL 与公开来源仅允许部署给定的基值和对应逗号分隔白名单。目录和 URL 修改在重启后采用。

VIS_CONFIG_SOURCE=managed 将 /data/managed.json 覆盖到启动基值，env 仅使用启动注入，file 从私有 /data/settings.json 读取白名单键到字符串的映射。任何来源的 HTTP 更新都单独保存到 managed，env/file 需显式切换来源。下方单镜像和旧前后端部署示例仅作历史参考。

---

# 独立 VIS 运维

本仓库提供 Python wheel、本地服务管理工具及193的Docker部署声明。安装和本机回退见 [运行指南](../STANDALONE.md)。不通过Compute或GitOps转发VIS，也未接入Control/Studio生产登录。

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
- `/data`必须放本地POSIX盘；SQLite/WAL、`flock`、临时文件、`fsync`和`os.replace`用于运行状态、保存与导出，不能据只读成功就认定在OSSFS2上写入安全。授权scope也应指向本地`/data`。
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
