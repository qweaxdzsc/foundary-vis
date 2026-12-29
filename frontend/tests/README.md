# 前端行为与旧UI测试映射

这些用例执行实际React组件与事件，网络、会话/VTK边界可以使用替身；它们不证明科学数值、真实首帧或生产环境。根 `tests/browser/` 保存真实跨端验收。

- 旧 `test_file_actions.py` 的非法JSON保留、旧列表迟到、服务器选择锁/失败保留/旧成功不能关闭新表单，对应 `workbench-behavior.test.tsx`。动画stride/反向作用于真实物理时间及非法范围，对应 `presentation.test.ts`；透明PNG/序列等实际文件读回归根浏览器测试。
- 旧 `test_phys_display_settings.py` 的范围草稿不提前提交、快捷field/legend/opacity隔离、多窗草稿及应用A保留B、自定义范围预填/换场/记忆、色标跟随对象身份、glyph同计算矢量缩放转换与cone声明，对应 `workbench-behavior.test.tsx`。实际色标、光照、透明、LIC像素与VTK验证仍由后端及浏览器负责。
- 旧 `test_phys_interaction.py` 的Probe点选可见开关及应用后不持久化、超范围等值文本保留与换场只刷新滑条，对应 `workbench-behavior.test.tsx`。六手柄射线命中/几何投影对应 `state-interaction.test.ts`；实际typedArray射线出参/卸载释放对应 `viewport-lifecycle.test.tsx`。真实拖动成功、参数变化、相机/hover及未命中行为必须继续由浏览器验证，不能用这些单元替代。
- 旧 `test_phys_plot_over_line.py` 的图窗树过滤、旧fields只读/重新应用清空，对应 `workbench-behavior.test.tsx`。9点解析值、XY/表格/CSV一致性归真实science/files浏览器测试与后端科学回归。
- LIC从Local的同一显示命令、精确原始revision回执、首帧失败补偿、后续修订冲突只发一次及成功首帧后不再补偿，对应 `workbench-behavior.test.tsx` 和 `session.test.tsx`。单元中的后端是请求边界替身；真实自动Remote、事务首帧预检、退出还原和WS故障仍需集成验收。
- `recording.test.ts` 覆盖Remote不用空canvas视频首帧、Local请求真实重绘、初始化取消/迟到、构造与启动失败释放、停止/取消/媒体错误。真实WebM容器和解码必须由浏览器输出下载再读回验证。
- `client.test.ts` 对照真实v2错误顶层request_id、部署前缀、失效context不回落、固定输出身份和未知网络结果不重放；`connection.test.ts` 专门覆盖握手/远程图像订阅取消、鉴权拒绝及不发送application.exit。
- `workbench-behavior.test.tsx` 还覆盖未保存/保存后变更拒绝导出，A保存身份在B打开失败后保留，同输入重复begin复用单草稿，不可用工具reason，画布pointerdown激活窗；种子预览显式开关/换形状/隐藏后编辑与应用不复活，Slice/Clip“辅助平面”单个复选框的显示、隐藏、隐藏后编辑与取消，以及Probe隐藏及取消，缺失iso字段0–1占位解释，历史Contour再次应用转换成唯一automatic levels，三项默认色标25及不同标量的Glyph缩放身份。预览测试只确认React协议声明和控件，不替代实际VTK附件验收。
- `viewport-camera.test.tsx` 覆盖真实React输入门槛、Local/Remote无输入动画不写相机、Remote晚GET不能覆盖新工具栏/权威camera/新手势、非相机revision不误吞合法手势、首帧handoff不发鼠标RPC、两viewport手柄事件隔离、每个动画帧方向轴position/focalPoint/viewUp逐值同步。VTK/网络使用边界替身，真实像素、轨道/平移/缩放与手柄命中仍须根浏览器复验。
- `directory.test.ts` 补中文子目录分页、多根相同文件名的独立身份，以及后端错误原文/错目录/错offset拒绝。
- Isosurface切字段/分量的草稿值由统一 `field_info.default_value` 给出：新范围内保留当前值，越界采用后端默认，常量/None明确处理；初次打开不改历史值，同字段手填仍可越界。React回归还覆盖迟到字段回执不能盖随后输入/后续字段/新对象，以及立即Apply等待回执、等待中再编辑则旧Apply不提交。前端不计算物理范围或默认中点。

`tests/browser/react-boundaries.cjs` 使用独立真实会话验证Local WebM下载解码、实际运行中的长PNG序列取消且没有成功文件、精确中断LIC渲染握手后按原提交revision补偿、独立三帧PVD缺失成员的UI报错和场景原子性。只有LIC负向连接由精确中断注入；不伪造任何成功响应，不修改原夹具，会删除自己创建的会话和缺帧子目录。

新增用例保留旧断言要求，不以删除旧UI测试代替迁移。旧源码字符串、Vuetify DOM标签与像素同等验证分别处理；真正可见业务行为须有上述React或真实界面证据。
