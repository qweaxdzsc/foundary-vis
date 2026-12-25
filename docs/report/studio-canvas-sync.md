# Studio 和 Report 共用工作流画布

2026-12-15 · 工作台共用和分批部署

## 目标和边界

2026-12-15 在 Studio 现有工作流目录增加 `canvas-workbench.tsx`。主编辑器和报告分别以 `editor` 和 `viewer` 模式挂载 `CanvasWorkbench`。选中状态、工具栏、搜索、小地图开关、定位和详情面板使用同一份实现。后续阅读功能直接添加到共享层。目录、变更历史、提交、校验和写操作通过编辑器参数与子组件注入。版本比较继续使用专门的比较视图。

报告入口仅创建只读会话、适配固定编译数据和监听容器尺寸。画布与单独的 YAML 元素沿用同一套原文摘要核验与脱敏逻辑。缺失、摘要不符或解析失败时不向阅读器提供原文，不影响节点读取。历史快照不自动补写。单文件构建检查共享工作台、画布、原生属性、浮动面板和小地图模块，并检查未引入完整编辑器、目录、运行监控及作业历史。

画布样式、卡片、端口、连线及共享交互随 Studio 构建更新。Report 保存的是当时的科学快照。升级画布不会重算、补齐或替换历史作业数据。

## 更新时序

| 时机 | 由谁执行 | 可观察的结果 |
| --- | --- | --- |
| Studio 正常构建 | Studio | 从同一个 `embed/viewer.html` 入口生成在线页和自包含单文件，标记同一提交。若单文件缺少编辑器 Canvas 模块或构建跨越提交，构建失败 |
| 打开或刷新在线草稿 | 浏览器 | 从当前 Studio 加载 `/embed/viewer.html`，在只读会话中渲染快照。已打开页面不强制刷新 |
| 新发布或从草稿导出 | Report | 通过任务权限、修订、快照检查后，按需 GET `/studio-viewer.json`，版本变化或无缓存时 GET `/studio-viewer.html` |
| 固定导出输入 | Report | 核对协议、干净提交、文件 SHA-256 和 HTML 页头提交。将阅读器和版本写入 `studioPage`、`studioBuild`，沿用离线沙箱和禁网策略 |
| 重新下载发布版或打开已下载的文件 | Report 或浏览器 | 使用发布时的字节。对同一请求的重试沿用原任务。需要新版时从草稿重新导出或新建发布版本 |

只在需要 Studio 的画布、参数或比较元素上执行版本检查。每个 Report 进程只缓存最近一个已验证版本。滚动升级遇到页面与清单不一致时重新读清单一次。持续不匹配或 Studio 不可用时返回 503，不使用旧缓存或旧安装包。纯文字报告和已发布文件不依赖 Studio 取包。

## 分批上线

在线页面通过相对路径 `./api/studio-viewer.html` 保留代理前缀，默认跳转到 Studio 的 `/embed/viewer.html`。Report 先上线时，可将同一份干净构建的 `studio-viewer.html` 和 `studio-viewer.json` 放入报告 Web 根目录，并将 `REPORT_STUDIO_VIEWER_REPLACES_REVISION` 设为待替换的 Studio 旧提交（40 位小写十六进制）。这时在线和新导出共用版本检查。只有上游有效清单精确匹配该提交时才读取并校验随包阅读器。上游切到其他提交时自动使用上游自包含页。确认主站已包含共享工作台后可移除该变量。上游不可用时仍会报错。

## 改动范围与任务卡

| 任务 | 仓库和原分支 | 功能与验收 | 状态 |
| --- | --- | --- | --- |
| C1 | foundry-studio · feat/report-latest | 复用主画布，两个构建入口标识一致，开发服拒绝过期构建 | 通过 |
| C2 | dojo_vis · feat/cae-report-evidence | 实现固定来源、校验、按版本复用和并发请求去重，发布与导出共用 | 通过 |
| C3 | dojo_vis · 同上 | 默认发布准备无需手工拷贝，兼容显式隔离安装 | 通过 |
| C4 | 两仓本地联调 | 同一个 Report 进程跨两次 Studio 构建，比较旧发布和新导出，再断网操作 | 通过 |

Control、Compute 和 VIS 服务无改动。没有新增数据库迁移、依赖或定时任务。

```text
foundry-studio/
├── src/features/workflow/{editor,canvas-workbench,read-only-canvas}.tsx   共享工作台与两种装配
├── src/features/report/viewer.tsx                      原有报告入口
├── plugins/report-viewer.ts                            同提交打包和构建检查
└── vite.config.ts                                      开发服固定路径
dojo_vis/
├── report/server/src/ai4e_report/
│   ├── adapters/studio.py                              新增取包、校验和单版本缓存
│   ├── infrastructure/config.py                        来源配置
│   └── modules/exports/{application,freeze}.py          发布和导出
├── report/server/tests/{test_exports,test_studio_viewer}.py
├── report/tests/{browser/harness,integration/export_roundtrip}.py
├── report/scripts/install-studio-viewer.py             隔离安装校验
├── scripts/release-report-193.sh                       两种审阅包
├── deploy/report.env.example
├── report/README.md
└── docs/report/{studio-canvas-sync,verification}.md
```

## 首次部署和回退

1. 先发布通过检查的 Studio 构建，确认网关直接提供两个静态文件，避免登录跳转或 SPA 回退。保持协议 1 兼容。若将来变更协议，需要另行协调 Report 支持。
2. 一次部署支持同步的 Report。默认从 `REPORT_PUBLIC_ORIGIN` 的 HTTPS 源读取。可通过 `REPORT_STUDIO_VIEWER_ORIGIN` 指定同一 Studio 部署的可信 HTTPS 源，同机开发可用回环 HTTP。请求没有用户 Cookie、CSRF、作业内容或浏览器指定的 URL，不跟随重定向。
3. 后续仅更新 Studio。开发机在干净提交上执行常规 Studio 构建，Report 无需重启、重装或复制文件。回滚 Studio 后下一次新导出跟随回滚版本。历史发布仍能按原文件读取。
4. 无法访问 Studio 的隔离网络可显式设为 `installed` 并安装校验通过的包。此模式不会自动升级。部署前按目标环境验证静态资源可达性和新导出的提交号。

## 验收记录

- 保留 Report 目录内旧包 `2e4ad5a0`。在隔离 CAE 样例上以该版发布，切换到本机 Studio `a98b3340`，同一 Report 进程从同一草稿导出。新文件的版本与 Studio 一致，旧发布 5,901,011 字节逐字节一致。
- 使用多几何 CAE 模板和模拟上游测试。Chromium 断网打开新 HTML，宽窄两种窗口均有 5 个节点和 4 条边，可缩放、适配、点击节点查看参数。外部请求和页面错误均为 0。
- 局域网重新登录，历史 CAE 报告和默认稿分别显示 9、5 个元素。通过真实局域网入口重新导出历史报告，读回版本为 `a98b3340`。断网显示 9 个元素，原有三项缺失提示保留，没有将模板写入历史作业。
- Studio 构建、20 项单元和 4 项阅读器浏览器测试通过。Report 后端 92 项、契约检查和两种本地审阅包校验通过。检查范围限于本次相关功能，未作正式环境验收。
