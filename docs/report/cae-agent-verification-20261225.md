# CAE 无浏览器制报和网页接续验收

2026-12-25 · VIS 与 Report 本地工作树。参见[实施计划](vis-report-implementation-20261225.md)、[核验报文](batch2-integration.md)、[报告工具](../../report/agent-tools.md)和[跨服务测试](../../report/tests/integration/test_cae_agent.py)。

## 实际运行边界

真实运行了 VIS 工作进程、VTK、两端 ASGI 应用、SQLite、快照存储、离线 Chromium 和文件生成器。Control 核验与 MLflow 监控响应使用测试替身。工作目录按 Compute 规则临时生成，包含一个 24 × 20 × 10 的温度场网格。两条收敛曲线是验证数据，不代表科学实验结果。执行端是本地测试程序，未启动用户浏览器完成制报。服务端按需使用隔离 Chromium 完成渲染。

网页录制单独使用导出时的真实草稿数据库副本，复用 VIS 返回的表面包并提供可控的监控更新和拒绝响应。网页只连本机隔离 Report。未连接真实 Studio、Control、MLflow 或 staging。两端委托开关默认关闭，未配置服务密钥或 193 网络。

## 任务卡结果

| 项目 | 本地结果 |
| --- | --- |
| AUTH-01 | 统一 service-access 核验报文，区分动作、子动作、受众、审计与稳定操作号。拒绝混合登录、错误主体、跨任务、撤权与核验服务异常。真实报文字段和密钥轮换待对接 |
| VIS-01 | 私有只读会话固定修订，禁止拿锁和其他操作号关闭。按任务、作业、成员和数据版本检查恢复来源。取图单独授权 |
| VIS-02 | V20 单批加载 field.vtk、切片、温度着色和等轴视角。保存后换会话重试返回同一切面。改参返回 409。额外测试覆盖回执索引丢失、内容去重和修订过期。只验证单写入节点 |
| VIS-03 | V27 抓帧，V45 表面进入 scene3d，workspace PNG 导出、状态查询、下载和撤权拒绝。未逐一验证 VIS 视频格式 |
| REP-01 | 创建绑定两个作业，已有草稿追加作业。空画布双作业 discover 完整与 compact 模式的 JSON 采样分别为 5925 和 805 字节。编译子资源 403 时复核任务和作业，单独标明受影响来源 |
| REP-02 | B 作业采集失败原稿不变。预览后另改标题，旧候选拒绝覆盖。新预览一次确认，重发不重复写入。候选的有效期为 15 分钟。断开连接停止后续采集，已启动的单项允许结束，未确认不改稿 |
| REP-03 | 检查布局与三维渲染，按短效预览编号取图，修改切面标题后做局部复检。执行端负责选择修复指令，工具提供问题定位与修复建议 |
| REP-04 | R21 续做校验主体与父操作。导出失败按原冻结内容重试。R17 撤权后拒绝下载。五种格式均实际生成。离线 HTML 切换视角后画面变化，ZIP 内 report.html 字节一致。检查 PDF 首页及 Office 文档媒体，含图表、静态切面和色标。未在桌面 Word 或 PowerPoint 中逐页检查 |
| CMP-01 | 复用 Compute 198fd37c 的独立导出，作业查询契约与来源回归 43 项通过。未提交新算例或更改计算服务 |
| INT-01 | 仍需真实 Control 签发、任务授权、受限数据白名单、可信执行位置和逐段传输保护。未修改 Control、Studio、GitOps、MCP 或部署配置 |

## 验证数据

- Report 后端 200 通过，前端 78 通过。构建及客户端契约检查通过。
- VIS 全量回归当次 514 通过、9 跳过、3 失败。与 db59f2b 既有失败名称逐一相同。最后增加回执丢失用例及加强私有会话检查后，运行相关的 23 项测试全部通过。
- 原有失败为 test_visibility_is_independent_across_ancestry_and_reopen、test_probe_visibility_labels_are_per_view_without_pipeline_rebuild 和 test_probe_layout_and_stable_ids。前者检查源图层显隐，后两者查询探针 temperature。
- 跨服务用例通过。最终录到 283 次 HTTP 请求，含核验、业务、轮询和负例。10 次 403、1 次 409 为主动触发的拒绝。HAR 写入前已脱敏，二进制仅保留大小和摘要，未记录进程内部的管道消息。测试域名不能用于在线重放。
- 网页录制 6 个场景全部通过，24 次页面接口请求、0 条浏览器报错。实际先打开修订 4，整组确认后为修订 5，再切换视角。交付的五个文件固定在修订 4。网页后续视角变化遵循原有自动保存。录制浏览器及服务已关闭。

## 本地复跑

先在 Report 工作树构建 web/dist，Python 环境需包含两服务的依赖、VTK、pytest、Playwright 和可用 Chromium。VIS_WORKTREE 为包含 server/src 的 VIS 工作树目录，必要时指定 REPORT_CHROMIUM_EXECUTABLE。从 report 目录执行以下命令。CAE_OUTPUT 应为专用临时目录。

```sh
export PYTHONPATH="$PWD/server/src:$VIS_WORKTREE/server/src"
export CAE_OUTPUT="$(mktemp -d)"
python3 -m pytest -c /dev/null -p no:cacheprovider -q tests/integration/test_cae_agent.py
```
