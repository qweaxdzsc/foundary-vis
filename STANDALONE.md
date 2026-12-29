# 独立三维物理场工作台

## 安装与启动

从本仓库根执行。只更新本包环境，不使用原 Dojo 环境。

```bash
uv venv --python 3.12
uv pip install --python .venv/bin/python -r server/requirements.lock.txt
uv build --wheel --project server
uv pip install --python .venv/bin/python --no-deps server/dist/ai4e_viz-0.2.0-py3-none-any.whl
uv run --no-sync python -P scripts/service.py start
uv run --no-sync python -P scripts/service.py status
uv run --no-sync python -P scripts/service.py stop
```

后端默认监听 http://127.0.0.1:8091，前端独立连接该API。选择本地/远程渲染后新建工作区，或重开保存的配置。新建工作区默认无来源、无对象。完整可视化界面由独立React前端提供，后端负责统一业务与Trame/VTK渲染。以下前端步骤完成前，后端存活不代表新版页面已安装。

端口通过 `DOJO_VIS_PORT` 修改，数据目录通过 `DOJO_VIS_DATA` 修改。默认运行、上传、缓存、日志及输出放到相邻 `dojo_vis_data/`，不写源码或原 Dojo。启动器拒绝冲突端口，只管理本实例记录的 PID。重启后旧会话失效，应从根入口重开。

## React前端开发和独立交付

需要Node 24、pnpm 11.9.0。先构建后端并按以上步骤启动API，再在第二个终端执行；不修改Studio环境：

```bash
pnpm --dir frontend install --frozen-lockfile
VIS_BACKEND_URL=http://127.0.0.1:8091 pnpm --dir frontend exec vite --host 127.0.0.1 --port 5192 --strictPort
```

开发工作台地址为 `http://127.0.0.1:5192/workspace/`。开发服务器只将自己的VIS API/WS转至指定后端，不承担Compute代理。独立发行执行：

```bash
pnpm --dir frontend test
pnpm --dir frontend build
uv build --wheel --project server
```

前端站点为`frontend/dist-site`，库产物为`frontend/dist`，后端wheel在`server/dist`。两个产物分别记录摘要并一起验证；npm包公开出口、宿主共享依赖和示例以`frontend/package.json`及`examples/host`实际内容为准。生产静态网关组合见 [部署说明](deploy/README.md) 的React候选，不用Vite开发服务替代正式部署。获得当次授权再更新正式端口。

## 直接启用 HTTPS

现有 Uvicorn 同时提供 HTTPS 与 WSS，无需增加 Python 依赖或部署 Compute 代理：

```bash
.venv/bin/ai4e-vis --host 0.0.0.0 --port 8091 \
  --runtime-root /数据/runtime --context /配置/context.json \
  --ssl-certfile /证书/fullchain.pem --ssl-keyfile /证书/privkey.pem
```

也可通过 `AI4E_VIS_SSL_CERTFILE` 和 `AI4E_VIS_SSL_KEYFILE` 为 CLI 设置证书；两项必须同时提供。缺失、不可读、格式错误或密钥不匹配时启动失败，不回退 HTTP。本机 `scripts/service.py` 的健康探测使用 HTTP，因此它只管理 HTTP 实例；HTTPS 请直接使用以上 CLI 或 Docker 声明。

该命令仅给后端入口启用TLS；React静态入口也必须有浏览器可信HTTPS并将VIS的HTTP/WS同源转发到后端。不能把后端TLS开启当作新网关证书已采用。浏览器渲染连接根据实际HTTPS使用WSS。服务器内部连接 Trame 工作进程仍使用回环 HTTP/WS，不向浏览器开放工作进程端口。证书需由客户端信任并包含实际域名或 IP 的 SAN，完整证书链、DNS和网络可达性需由部署环境提供；测试自签名证书不能代替正式浏览器信任。

Compute 的 `/api/workflow/v1/vis/` 可以仅通过 iframe 嵌入这个 HTTPS 地址。宿主页不转发 VIS 流量，也不交接 Compute Cookie、服务凭据或任意服务器目录；每次目录授权仍使用原有可信 context。

## 自己提供来源和保存作用域

已有 CLI 接口保持不变：

```bash
.venv/bin/ai4e-vis --context /绝对路径/context.json --runtime-root /源码外/runtime --port 8092
```

可信配置文件示例：

```json
{
  "scope": {
    "scope_id": "project:task", "project_id": "project", "task_id": "task",
    "root": "/共享目录/visualizations", "writable": true
  },
  "sources": [{"id": "mesh", "ref": {"asset_id": "mesh-id", "revision": "源文件SHA256"}}],
  "bindings": [{"ref": {"asset_id": "mesh-id", "revision": "源文件SHA256"}, "path": "/共享目录/mesh.vtu"}]
}
```

### 打开服务器文件、上传与案例

- 文件 → 打开服务器文件 → 选择服务器目录 → 浏览作业目录 → 选择VTK → 确认。只读引用原路径，不复制、不移动；明确打开时计算内容摘要并加载。目录浏览只读元数据。复合网格可填写块编号。
- 文件 → 上传文件并打开 → 选择电脑文件并打开。此入口才保存上传字节，也可选择已有上传资源后确认。
- 文件 → 导入案例 → 选择案例 → 确认。案例不会在新工作区自动加载。

本机启动器默认用户名为当前操作系统用户，可用 `AI4E_VIS_USERNAME` 显式指定。没有目录配置时，从服务器文件系统根目录开始浏览，Linux/macOS为 `/`；只能读取服务进程有权限、容器实际可见的目录，不再限定于测试目录。

用 `AI4E_VIS_FILE_ROOT=/var/lib/ai4e/runs` 将默认范围限制在该目录，不能越出。变量未设置或为空表示不限制目录。该配置由后端CLI/Runtime统一读取，既适用于本机也适用于Docker；模板见根 `.env.example`，本机须通过shell导出，Docker通过 `env_file` 注入，不会自动加载仓库 `.env`。

优先级：本次可信 `context.file_roots`（或CLI `--file-root`）→ `AI4E_VIS_FILE_ROOT` → 兼容的多目录变量 `AI4E_VIS_FILE_ROOTS` → 全部文件系统。清单覆盖而非合并，故调用方之后可按用户重新指定可打开范围。显式 `file_roots: {}` 表示禁止浏览；省略该字段才继承默认。已有显式清单在升级后仍保持限制。

旧多目录配置 `AI4E_VIS_FILE_ROOTS='{"作业结果":"/var/lib/runs","共享数据":"/var/lib/ai4e/datasets"}'` 继续可用；其空对象仍表示不授权任何目录。路径必须是已有绝对目录，错误配置会明确失败，不回落到全盘。环境默认在进程启动时读取，修改后重启本实例；每次可信HTTP登记的新清单不需要重启，也不改动已经发出的上下文。

已有CLI新增可重复参数：

```bash
.venv/bin/ai4e-vis --context /绝对路径/context.json --runtime-root /数据/runtime --port 8091 \
  --username zhangsan --file-root 作业结果=/var/lib/runs --file-root 共享数据=/var/lib/ai4e/datasets
```

也可在可信context中添加 `"username":"zhangsan","file_roots":{"runs":{"name":"作业结果","path":"/var/lib/runs"}}`。没有预绑定来源时，sources/bindings使用空数组；scope仍需提供保存目标。CLI的目录在启动时注入，调整后重启本实例；可信HTTP登记可在进程内为每次工作台提供不同用户及目录，无需重启。

Docker部署需只读挂载实际宿主目录，例如 `-v /var/lib/runs:/var/lib/runs:ro`，并通过上述CLI参数授权该容器内路径。挂载NAS/OSS同普通文件目录；当前不直接读取oss://或下载链接。目录越界、软链接越界、缺失或无权限会报错。

来源身份和指纹必须匹配。CLI/可信服务侧注入实际路径，浏览器只使用不透明 context 和资产身份；浏览器导入选择文件上传，再显式追加。此文件不是公网鉴权接口。输出作用域必须在源码与安装目录外。

界面内用「文件」导入、保存、重开和编辑场景 JSON；用「导出」选择图片、数据、时序动画或实际操作录制。输出使用已保存修订，未保存修改须先保存。PNG/序列支持透明背景。显式上传保存上传字节，保存配置不复制来源网格。

## 更新与回退

源码改动不会自动替换非 editable 的安装副本。先构建和验证 wheel，保存旧 wheel、启动 context 和服务状态；获得本次运行实例更新授权后，停止本实例、安装新 wheel、重新启动并在实际入口验收。回退时按相同方式装回旧 wheel 与原 context。不要覆盖其他活动服务使用的环境，不接管原 Dojo 端口。

若有多个活动实例共享`.venv`，不要覆盖共同安装副本。可将新wheel安装到源码外的版本目录，再只更新获授权的实例：

```bash
uv pip install --python .venv/bin/python --no-deps --target /源码外/releases/候选版本 server/dist/ai4e_viz-0.2.0-py3-none-any.whl
# 以下stop/start仅在目标实例已获本次授权后执行；DOJO_VIS_DATA选择其现有状态目录。
PYTHONPATH=/源码外/releases/候选版本 DOJO_VIS_DATA=/目标实例现有数据 .venv/bin/python -P scripts/service.py stop
PYTHONPATH=/源码外/releases/候选版本 DOJO_VIS_DATA=/目标实例现有数据 .venv/bin/python -P scripts/service.py start
```

子进程继承PYTHONPATH，标准包从候选目录加载；其他进程及共享`.venv`保持原样。回退时停止目标实例，不设置该PYTHONPATH，以原安装副本和保留的context重新启动。正式操作前保存当前context/service.json并核对端口与PID。

`server/requirements.lock.txt` 是本机 macOS/Python 3.12 版本记录，跨平台需核对；历史依赖清单在 `docs/migration/legacy-backend-requirements.txt`。普通 VTK 网格无需 PyTorch/Zarr；张量读取使用可选 `tensors` extra。

## 测试与边界

```bash
uv run --no-sync python -P -m pytest server/tests -q
pnpm --dir frontend test
pnpm --dir frontend check
```

测试覆盖来源、固定修订、真实 VTK、进程隔离、草稿、过滤、布局及输出。浏览器验收和发行包安装需另跑，见 [测试说明](docs/testing/BASELINE.md)。本机 macOS不代表 Linux渲染、Surface LIC、跨域、生产 Control/Studio 或 MCP 已验收。

本包保留六模块。Studio负责后续宿主封装；Control交接授权及项目/作业/结果上下文。VIS不通过Compute转发，也不接管训练或作业调度。

## 每次按用户授权目录

可信宿主先完成登录/权限决策，在VIS启动环境设置 `AI4E_VIS_CONTROL_TOKEN`，再调用 `POST /api/contexts`。控制凭据只由可信服务使用，不发给浏览器：

```http
POST /api/contexts
Authorization: Bearer <服务端控制凭据>
Content-Type: application/json

{"username":"zhangsan","file_roots":{"jobs":{"name":"我的作业","path":"/var/lib/runs/zhangsan"}},"scope":{"scope_id":"project:zhangsan","project_id":"project","task_id":"zhangsan","root":"/var/lib/vis/zhangsan","writable":true}}
```

将返回的 `workspace_url` 定向交给该用户。文件 → 打开服务器文件，默认从第一个允许目录开始，只能在其子目录中浏览；多个根可切换。每次换用户或允许目录重新登记。`context_id` 是持有者能力，只在当前服务进程有效，不能公开给其他人；仅知道用户名不能获取目录。该入口不是完整登录系统，生产Control接入仍需宿主完成。

公网多用户部署用CLI不传 `--context`，不建立公共默认工作台；由可信宿主分别登记，不用 `/api/bootstrap` 分发权限。本机 `scripts/service.py` 的默认工作台是本机独立模式。未授权路径、父路径和越界软链接在服务端拒绝，服务器进程本身也须有目录读取权限。上传记录仍保持既有实例语义，本次目录权限不冒充完整资产多租户隔离。
