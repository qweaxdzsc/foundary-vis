# Report 实施与验证记录

用户授权设计全部阶段、独立分支实施并最终合回本地main；明确先完成代码，正式发布另行确认。Report从193核对基线`e75524b`开始，已在报告分支整合此后新增的VIS main `fe79140`。Studio从真实最新`origin/main 1ca4060f`建立`feat/report-integration`，收尾再次fetch核对main未变。用户明确覆盖UniWork阶段审批；没有修改Studio依赖、锁文件、Control生成合同、CI或发布配置，没有伪造阶段批准。

## 代码交付

- 独立Report包：任务权限、报告中心、修订/幂等、目录/预览/完整快照、运行中截至时间、多作业比较、十二列画布、撤销/自动保存、文字/科学曲线/图片/表格/视频、冻结表面三维消费者、团队模板、Agent证据校验、固定发布、五格式导出、备份恢复和GC。
- Studio提交`521cbcfb59c958ac25d606e8f0913df5dcd97d41`：任务级报告路由/宿主、隐藏保留/导航保护、主题语言、同提交viewer、既有Core/参数/指标/Dag复用、选择运行或固定修订加入报告、确认当前模型后起草及请求终态关联。
- Studio离线viewer使用构建时Ajv静态校验器，保留原Core语义校验，不加入unsafe-eval。安装器和冻结器均校验协议、clean状态、提交与HTML实际摘要。
- 独立镜像、Compose、动态nginx转发配置、只在本地生成的发布审阅包、显式apply/rollback脚本已准备。脚本做语法检查，未在193执行；没有用语法检查冒充发布或回退演练。

## 已执行检查

| 检查 | 结果与边界 |
| --- | --- |
| Report后端 | 59 passed，2项现有FastAPI/Starlette弃用warning；最后导出像素修正另跑导出相关7项通过。真实SQLite/文件/权限/事务；Control/VIS为明确HTTP替身 |
| Report前端 | 12 passed；包括全点/重复步/CSV/安全对数刻度/布局插入、慢网/重试/冲突、多作业迟到结果与Tiptap挂载不产生文档更新 |
| Report构建与契约 | TypeScript、主入口/离线双构建、后端契约重建比较、生成客户端比较、wheel构建通过；Vite现有配置/包体积提示仍存在 |
| VIS整合 | `test_package_architecture.py` 4 passed；整合保留main全部VIS代码，Report不导入VIS、不同盘库、不增加VIS运行依赖 |
| Studio必需检查 | Core check、Core test:ci 802；Studio check、lint 0 error（5 warning、56 info）；test:ci含visualization 228与Studio 1019；build通过 |
| Studio浏览器 | 报告宿主/真实viewer 4项，与Agent Shell/版本比较组合回归25项；路由/身份/通道、模型确认、匹配终态、取消；生成输入和受控HTTP夹具 |

实际命令入口：

```sh
/Users/jinzonghui/T3_working/dojo_vis/.venv/bin/python -P -m pytest -c report/server/pyproject.toml report/server/tests -q
/Users/jinzonghui/T3_working/dojo_vis/.venv/bin/python report/scripts/contracts.py --check
pnpm --dir report/web test
pnpm --dir report/web contracts:check
pnpm --dir report/web build
uv build --wheel --project report/server
# Studio在其独立分支执行AGENTS规定的六项检查，并另外运行：
pnpm exec vitest run --project browser tests/report-integration.browser.test.tsx tests/agent-shell.browser.test.tsx tests/version-compare.browser.test.tsx
```

## 真实隔离浏览器与文件

隔离入口为本机28094，生成项目/任务`p-browser/t-browser`，没有请求真实训练或修改真实用户数据。最初完整曲线场景的截图/摘要保留在`evidence/isolated-20261210`；续作证据在`evidence/code-20261210`。

- 实际UI加载三个作业，含同版本两个run，指标表独立三列。六类比较消费者均已实现；两作业对比模板在真实浏览器加入七元素、一次撤销全部移除、一次重做恢复。复杂真实科学工作流差异仍待正式集成验收。
- 外部素材拖到iframe中央曾失败，补齐原生拖动屏蔽后同路径成功。鼠标缩放标题后保存读回为8列/4行；完整内部移动、插入和所有并排组合不因此记作全通过。
- 明确生成的非对称VTP四面体通过真实vtk.js显示、字段着色、鼠标旋转与相机保存/重开；HTML以file://且浏览器断网打开，六个viewer真实rendered、三维ready，旋转前后像素变化，顶层resource列表为空。它是消费者夹具，不能代替VIS真实固定几何输出验收。
- 复制前端到源码外独立目录，按README新增note元素，真实build、UI修改正文和tone=warning、保存重开、导出HTML并本地打开通过。没有向主产品偷偷加入测试元素。
- 实际镜像内使用完整20001点、27行原生表、生成PNG与ffmpeg H264视频，运行正式Report导出门面。ZIP读回原始CSV 20001点；Office解包读回27行，视频真实探测解码/提取封面。
- 最终含同提交viewer、六类比较和三维的五格式结果、文件大小和摘要见证据JSON。PDF/Word/PPT实际经Chromium/LibreOffice输出并逐页检查；空工作流的空画布和一致参数空态为夹具预期，不代表真实复杂工作流验证。
- 长中文25段、长标题、10列长单元格宽表另作压力样例；Word全段保留，PPT18张所有行列标记读回，并逐页检查。初次PPT行高不足已修正并复验。

## 真实发现与修正

libatomic运行依赖、PPT宽表溢出、Ajv离线CSP、外部iframe拖放、Tiptap额外历史、屏幕外viewer渲染节流、WebGL打印像素丢失、Office的YAML空白截图和多来源页脚裁切均如实记录于`error.log`。不把先前“构建/ready/结构通过”算作这些场景通过。具体修复后重新运行相关检查与实际文件渲染。

`93d8bcc`修正Office逐项滚动后的真实绘制等待，并为多作业来源换行预留版面。新增集成断言读回Word/PPT嵌入图片的正文像素，旧空白文件被拒绝，修复后通过。最终实际检查PDF8页、Word6页、PPT15张，YAML第一行、三维固定图和三作业完整来源均可见；压力样例的18张PPT保留独立证据。完整下载文件在本机`/tmp/foundry-report-export-validation/final-code`，轻量结果在 [证据清单](evidence/code-20261210/summary.json)、[五格式摘要](evidence/code-20261210/exports.json)。

最终镜像为`foundry-report@sha256:b582881fcc45021e6b34d5473c4d4c5633fa703d9e101a7fbe920cee0689fd30`，OCI代码修订为`93d8bcc20244d4d8f21ed604de09f3f127445c5d`；后续仅证据/文档与本地合并记录变更。内含clean Studio `521cbcfb` viewer，HTML SHA256为`d51e76aa1959b067c398c4e4c995372df0e0ed5ebcf3e75a99524a4419f314f2`。最终wheel已在修复后重建，摘要随证据保存。隔离浏览器space已结束，28094/28095测试服务已停止。

## 尚未正式验收

1. R07–R10、R14、R19–R20：真实Control/VIS全任务资产、运行中与多成员、复杂工作流和三个版本组合，以及两仓真实端到端交接。
2. R22：真实VIS固定表面几何尚未交付；报告消费契约/存储/校验/在线离线交互已实现，整卡不能关闭。
3. R28：真实Control内容读取、覆盖范围、相对路径、多成员固定可视化四项切换条件尚未满足。对照工具已实现并测篡改/科学值，保留bridge，不自动切换。
4. R15、R17、R23–R25：完整拖放/对数轴范围/视频播放seek/跨任务模板UI/真实模型服务起草场景仍需正式逐项验收。已有单元与隔离覆盖按实际范围记录。
5. R29发布/回退组合未正式演练。R30正式发布与R31 Agent正式网页冒烟未获本次授权，不执行。
6. Studio受保护main需要Maintainer按后续流程合并，合并可能触发发布；本次保留代码任务分支，没有自动合并Studio main或推送发布。

## 本地合并与发布边界

Report本地main已通过合并提交`af177d3`纳入`feat/report-module 2bb7bba`。报告分支可达main，合并时整树与报告分支一致；相对`fe79140`的VIS `frontend/`、`server/`、`contracts/`均无差异。该次合并的报告运行代码与导出候选镜像的`93d8bcc`一致；后续局域网兼容修正另见下节。没有推送远端。

原工作区11个未跟踪设计文件已逐文件核对，与报告分支副本完全一致；合并前保留源码外完整备份并移动原目录，合并后再次逐摘要核对，未删除原稿。备份位于`/Users/jinzonghui/T3_working/.report-backups/design-before-main-20261210T181042Z`，其中`verified-copy`和`moved-original`均保留。Git祖先、父提交及文件核对事实见 [本地合并证据](evidence/code-20261210/local-merge.json)。

本地发布审阅包由`scripts/release-report-193.sh`在源码外生成，包含不可变镜像标识、同提交viewer、Compose/env/nginx候选及显式apply/rollback；不连接193。正式环境采用仍需要后续确认。

193、正式nginx、Studio和VIS容器、正式报告服务均未发布/重启。代码合并、真实上游集成、正式发布与正式网页验收是不同状态，不能把本记录解释为设计全部阶段正式验收通过。

## 局域网交互预览（2026-12-11）

按用户要求启动本机局域网预览：`http://172.16.20.203:28094/`，监听`0.0.0.0:28094`。运行当前Report源码与此前同提交viewer构建，Control/VIS边界沿已标注的受控样例；预览数据从原隔离数据复制到源码外独立目录，含三个作业、20001点曲线、指标比较与生成VTP。它不是正式数据接入或193发布。

HTTP局域网实测发现浏览器不发送Fetch Metadata，导致文件GET被拒绝。`fix/report-lan-preview`仅为GET/HEAD在缺该头时增加精确同源Referer校验，写入仍须CSRF头，现有跨站/权限检查继续执行。`test_access.py`共16项通过；实际LAN浏览器固定VTP读取200、scene ready且无错误提示。原有导出镜像与发布审阅包仍对应`93d8bcc`候选，不含本次鉴权兼容修正，正式采用前须重建。

预览运行记录及日志在`/Users/jinzonghui/T3_working/.report-preview/20261210/`，页面使用演示身份且数据明确标注样例；服务按用户要求保留运行。未修改正式服务，未动现有未跟踪的`server/uv.lock`。
