# 193 与报告开发基线核对

核对日期：2026-12-10。只读核查，没有发布、安装、重启或回收会话。

## 结论

- 193 的 VIS 前后端均标记为 `e75524b`，对应本地完整提交 `e75524b05f0d29d2289d515c75e1eefb627325ad`。
- 本地 `fix/transient-timeline-and-plane-widget` 正在该提交。原 `main` 为 `9cfb6a634c0eafa4cc8dd8280a887dc37d9f3458`，是其祖先，落后 32 个提交。
- 32 个提交覆盖已经部署的 React 工作台、Studio 嵌入、任务产物、授权刷新、张量、时序、上传、渲染修复与 CAD/点云/媒体支持。它们是未汇入 main 的连续开发历史。
- 用户确认后，本地 main 已快进到 `e75524b`；从 main 创建 `feat/report-module`，工作目录 `/Users/jinzonghui/T3_working/dojo_vis-report`。
- 原工作目录后续出现 VIS 存储改造的未提交文件；未把这些文件带入报告分支，也未改动它们。设计文档及图片复制到报告工作目录，原文件保留。
- `origin` 的 SSH 读取返回 `Permission denied (publickey)`，因此本次没有证明远端分支的最新状态，也没有推送。上述“最新”指本机与 193 已核对的部署基线。

## 运行容器

| 容器 | 镜像 | 容器身份 | 镜像身份 |
|---|---|---|---|
| `dojo-vis` | `dojo-vis:release-20261209230218-e75524b` | `0b70a9be5e15` | `sha256:6223db0c66bf5f9ec72e0798b159b2fcd96771d9d77e2ca8e458a65cfe14f2f2` |
| `dojo-vis-web` | `dojo-vis-web:frame-20261209230837-e75524b` | `ea7b07834b22` | `sha256:b31aa11279d2c36efc73b164a1740b77b0a156736101cd1099285152fb07b15a` |

后端 OCI `org.opencontainers.image.revision=e75524b`。前端继承的 OCI revision 来自 nginx 基础镜像，不能当作 VIS 提交号；以前端镜像标签和文件摘要交叉核对。

实际入口的服务器侧映射仍为 `10.0.1.193:24569 → dojo-vis-web:8080`。后端安装位置为 `/usr/local/lib/python3.12/site-packages/ai4e_viz`。

## 文件核对

以下摘要在 193 运行容器与本地对应文件中相同；这是抽查，没有声称逐文件验证整个镜像。

| 本地文件 | SHA-256 |
|---|---|
| `server/src/ai4e_viz/service/api.py` | `20b6d083855aca5975d4b84f4cb109fff85f2d26bdfcb29784b1a88dbaef3dd7` |
| `server/src/ai4e_viz/modules/dataAssets/api.py` | `9f5c206861aed27b6d1c8b1f91b155b88034a5c364112cbd3670e8f3e7c17633` |
| `server/src/ai4e_viz/modules/dataAssets/access.py` | `aa0c6019aec96dde6d961986dd6aff4f1213a12226c280af6e998d63e8d6eb2e` |
| `server/src/ai4e_viz/modules/visIO/api.py` | `f9564eecd72485e89b51c925ce2eb8f04e056d191084eae7fba5efea99ff9f2c` |
| `deploy/nginx.react.conf` | `85f4799e160a9f299f8f8e695665f3f40bda51753f30d98e07c5de9ebd7beb6b` |
| `frontend/dist-site/frame.html` | `fe20f2ba943f4e6480e4ddea5cfc41b92db5343686b97a9e83701eb0c25bd41b` |

`docker ps` 查询正常结束。部分后续 Workbench 命令已返回完整的容器信息或摘要，但 CLI 最终等到 90 秒超时；没有将这些命令记作退出成功。额外发布记录文件读取未成功取得内容，没有用它作为结论依据。

## 后续 Git 处理

1. 报告提交相对于 `e75524b` 审查，避免把历史 32 个提交误列为报告改动。
2. 仅提交报告、本次契约与必要集成修改；不收录原 VIS 工作目录正在进行的存储改造。
3. 代码完成后，检查 main 是否继续前进，处理冲突、重跑受影响检查，再合入 main。
4. 本次代码授权不包含正式发布；正式发布与正式网页验收分别记录，未做不能写为通过。
