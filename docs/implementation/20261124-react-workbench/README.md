# React工作台迁移实施记录

## 后续更新：服务器文件默认范围（2026-11-25）

正式8091现采用 `file-roots-formal-20261125`：未配置时全盘可读浏览，环境默认和可信接口可限制/覆盖。相关后端55项、前端154项、目录页面9组及文件输出12步复测通过，见[后续变更与当前采用](../20261125-server-file-defaults.md)。下文r10采用及87项报告保留为当次历史结果。

## 正式8091最终采用与逐项验收（2026-11-25）

用户已明确授权替换本机8091并要求所有功能一一验收。本节记录r10当次交付状态；其后目录默认规则更新见上节。下面候选阶段的测试数、端口、待授权和未采用说明均为历史记录。

正式入口为 http://127.0.0.1:8091/workspace/ 。前端采用 `dojo-vis-react-web:formal-8091-r10-20261124`，后端使用独立安装 `0.2.0-react-formal-r3-20261124`，内部端口8094。源码、最终wheel、103份安装文件，以及站点7份静态文件与实际运行容器逐字节核对一致；共享 `.venv` 未覆盖。

87项原完整条件经逐条审阅和补验，在本次授权的8091范围全部通过。最终冻结确认的15组全部成功，25份报告共122个真实浏览器步骤通过；原生命周期脚本1条联合 `not_run` 保留且不计通过，其宿主visible和原生后台条件分别由独立测试闭合。前端154项及类型/构建通过；后端macOS284项通过、9项Linux专属跳过，Linux15项通过、0跳过；额外真实VTK9项通过。Linux UI另完成6组、8个阴影开关周期。

本轮修复了迟到渲染清理、跨相机拾取、删除/模式切换后的迟到拖动、长目录遮挡打开按钮、同步context复用与排队busy状态。云图、Isosurface、Contour、矢量、Slice/Clip、线框、多窗、流线、线上采样、折线图和表格，以及文件导入/导出/服务器打开均保留逐项证据。

原context、45份配置、10份原资源和10条登记保持一致。历史失败回执保留：r9首次LIC Apply与r10首次PVD对话框超时的单次精确请求时序未捕获，不能声称已证明各次超时根因；后续同一r10产物的带网络诊断和完整冻结确认通过。

完整逐项原条件、实际断言、截图和下载证据见 [正式验收报告](/Users/zonghui/Documents/ChatGPT/AIforEngineer/outputs/dojo-vis-formal-8091-20261124/ACCEPTANCE.md)、[机器可读结果](/Users/zonghui/Documents/ChatGPT/AIforEngineer/outputs/dojo-vis-formal-8091-20261124/feature-acceptance.json) 和 [本仓库功能状态](feature-status.json)。193部署、NAS/OSSFS2实际挂载、生产Studio/Control/MCP和专用GPU显存不在本轮实测范围。原H04的193条文保持不变，仅按本次8091授权报告有效范围。未提交、未推送。

## 以下为候选阶段历史记录

## 授权与基线

用户已授权按三agent计划并行实施、主agent统筹及逐项测试。PRD两处职责同步另获明确确认。当前分支 `feat/20261124-react-workbench`；起点 `9cfb6a634c0eafa4cc8dd8280a887dc37d9f3458`，既有193未提交部署差异已备份，不擅自提交或采用。

根src/后端依赖/相关tests已机械移动server，根pyproject只保留统一测试入口。使用既有根.venv，不重装共享环境。frontend及server为各自agent独占，根工程/契约快照/规范/部署与浏览器测试由主agent维护。

## 计划与状态

计划和原始盘点位于本次会话outputs，87项逐项状态见 [feature-status.json](feature-status.json)。尚未运行项不计为通过。候选阶段完成后删除旧UI再测，正式发布与Agent正式Web为两个独立门槛；本轮实施授权不自动触发正式193/8091重启。

## 初始验证

机械搬迁后，物理场views/objects/filters及server-files四组真实VTK回归66 passed。这是迁移基线，不代表新增统一接口、React渲染或87项已验收。

真实解析夹具由根tests/browser/make-fixtures.py在显式隔离目录生成：2197点、1728单元，Temperature=x+2y+3z+t，Velocity=(-y,x,.25)，另有cell Pressure、三帧pvd和双block vtm。可验证Probe、线采样、云图、切面和等值几何；该本机夹具不冒充NAS/OSSFS2实际挂载。

## 证据位置

源码外证据根 `/Users/zonghui/Documents/ChatGPT/AIforEngineer/outputs/dojo-vis-react-implementation-20261124` 保存初始状态、私有diff/未跟踪备份、夹具和测试日志。凭据和真实用户数据不进入本目录或Git。最终结果更新本记录，不沿用旧版测试数或截图。

## 当前实现与验证

独立React站点和`@foundry/vis`宿主包接入同一Python业务门面；后端32个v2命令、查询、修订/防重与逐视图Trame/WSLink渲染。Local显示几何、Remote显示图像，共享VTK科学场景。旧完整trameUI已退役，API直连workspace明确503，React静态站点负责完整界面。

云图、Isosurface与Contour分别实现和测试；计算字段与显示字段独立。还包含Slice/Clip六手柄、矢量Glyph、四类种子流线、Surface LIC、Probe拾取/时间曲线、线采样/折线图/表格、多窗/相机/时序、受控服务器文件、上传与显式案例、保存/JSON、PNG/CSV/时序动画/真实WebM。

当前后端237项通过（40.93秒），前端117项通过，严格类型/构建/契约通过。纯VTK、Scene、真实TLS/WSS与安装边界保留。旧UI专用测试退役及逐函数映射见legacy-test-map.md，不能用条数减少代替功能完成。源码外wheel安装逐文件核验，非root生产静态候选与实际npm tarball宿主另验。

真实验收已经发现并修复：几何首帧/二进制数组、Remote遮挡、色标与方向轴、相机迟到、草稿归属、LIC法线、mouseup后继续拖动、关闭view迟到清理、输出GET瞬断后停止轮询，以及共用物理目录的跨项目输出越权。失败回执保留。API成功或ready不代替中央科学模型像素，输出必须下载读回。

最终候选六组浏览器46个步骤、故障边界6步与实际npm宿主7步均通过，共59个真实步骤；源码/构建/部署声明指纹稳定，0浏览器未处理异常。证据为outputs/acceptance-final-delivery、boundary-delivery及host-delivery。87项已回填分层证据，86项有候选主流程/包边界证据；strict状态保留组合/环境边界，H04正式采用仍未验收，不批量87项全部passed。

正式8091仍为原PID34808，193未更新，本轮没有正式安装/重启授权，未提交、未推送。NAS/OSSFS2现场、Linux阴影、生产Control/Studio与MCP均不能由本机候选结果替代。采用与回退准备见outputs/candidate-release-checklist.md；完整候选通过后再申请精确采用授权。

最终发行摘要和候选采用回退记录位于证据根REPORT.md、delivery-artifact-evidence.json及candidate-release-checklist.md；当前仅本机隔离候选生效。

## 原界面布局返工

用户指出React候选与原工作台界面不一致后，按实际原图恢复左侧资产/属性双面板、顶部蓝色图标分析带、右侧双层工具带及浮动视窗标签；详见[界面对齐记录](ui-refinement.md)。本次重新测试117项前端与58个真实浏览器步骤通过，结果独立保存在`outputs/dojo-vis-ui-refinement-20261124`，不沿用上一版截图。正式8091/193仍未采用，本次隔离入口为5194。
