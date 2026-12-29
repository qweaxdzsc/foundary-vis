# LIC返回Local的方向轴修复与8091验收

## 结果

已更新 http://127.0.0.1:8091/workspace/ 的独立React静态前端。此次定向验收通过；后端PID41441未重启，原45份配置和24份资源文件及原context哈希不变。没有操作193、Compute、Studio或GitOps，没有提交/推送代码。

## 复现与修复

旧版本在Surface LIC隐藏后回到Local，方向标记相机丢失parallelProjection/parallelScale，变成默认透视相机、位置为[0,0,1]。标记区域有17710/18369个蓝像素（96.4%）。

直接核对vtk.js 34.16.2源码及真实Camera回归：ObjectManager按全局ID缓存一次性相机初始化，同一后端ID在新Local上下文重建后会跳过声明。另有动画同步把观察距离归一为1，且把数组传入只接受三个标量的setPosition，原替身未忠实模拟真实签名。

修复仅位于前端渲染适配：每次完整同步后只对layer2方向标记恢复服务端相机声明，不重置其他窗口的全局缓存，不覆盖主相机；首帧与每次动画共用方向同步，保留独立观察距离（单位轴最小安全距离3）与平行投影，按真实VTK setter签名传递XYZ。科学业务、接口和PRD职责未改变。

## 本轮测试

- synchronization、viewport-camera、viewport-lifecycle：27项通过。包含真实vtk.js同ID新相机跳过初始化的复现、marker定向补偿、不改主相机、焦点平移及观察距离保护；React/WS生命周期部分使用明确替身。
- TypeScript类型检查、站点及库构建通过；既有大chunk体积提示仍存在。
- 隔离候选入口真实浏览器通过，正式8091以构建产物再次通过。圆柱绕流解析三维VTK为原5.2MiB受控样例，不是Navier–Stokes求解结果。
- LIC：顶视原图→LIC纹理→隐藏回Local→恢复表面→真实鼠标旋转→再次LIC隐藏回Local，6份截图与实际相机状态。隐藏后轴投影true、scale1.4，方向与主相机一致。顶视蓝色占比0，旋转后12/18369（0.0653%）；坐标轴保持开启。
- 切片：Local/Remote各三平移轴、三旋转环，总12个持续手势，每个7次成功回执，总84次；正式修订在拖动时不增长，点击应用后切面二维且非空，参数等于最终草稿。另核验应用结果眼睛隐藏至空画面及恢复。两模式成功，237份命令回执；此定向脚本其他22步明确not_run，不计为通过。
- 真实浏览器pageerror/HTTP错误均为0；自有测试会话已删除，临时28191入口已停止，历史自有Preview tab已关闭。

## 采用与证据

当前镜像：`dojo-vis-react-web:axis-repair-20261125-r1`，镜像ID `sha256:4928ef83ce6e1bfd19fe479dc9390896c1daacfe42af2c1ffbcfb15d7cd7e531`。

8091实际返回的JS与构建产物逐字节匹配：`assets/index-CpO5nl6V.js`，SHA256 `5f9f41470fc8d1143927411554a61ee7359fea606387c17e1f46d34a24a51992`。保留原容器 `dojo-vis-formal-8091-20261124-before-axis-repair-20261125` 作为回退；后端及原数据路径未改。

证据目录：`/Users/zonghui/Documents/ChatGPT/AIforEngineer/outputs/dojo-vis-axis-repair-20261125`。

- baseline/report.json：旧版本失败及像素证据。
- candidate/report.json：隔离候选LIC往返。
- formal/report.json：正式构建产物的真实相机、像素与错误记录。
- formal/lic-visible.png：真实LIC绕流纹理。
- formal/rotated-lic-hidden-local.png：隐藏后坐标轴及空模型画面。
- formal-handles/report.json.gz：双模式六手柄回执、参数与结果显隐像素。
- verification-summary.json：定向汇总与源码哈希。
- formal-adoption.json、adopt-frontend.py：采用回执和仅替换前端的操作。

本轮未重新执行此前全部科学功能或193/Linux/Studio验收，不能由本报告宣称这些范围通过。

清理注记（2026-11-25）：大型原始JSON回执已无损压缩为`.json.gz`，压缩前后SHA256一致；停用的静态构建副本已删除，正式镜像与最终截图保留。完整映射见outputs/CLEANUP-20261125.json。
