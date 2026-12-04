# 8091 三维科学功能修复与验收

已更新本机 http://127.0.0.1:8091/workspace/ 。本次不是沿用旧的“87项通过”结论；修复前的真实失败和测试脚本自身的选择器/异步等待问题均保留在独立目录。

## 已定位与修复

- 新分析结果被仍显示的实体输入遮住。用户已确认：新建 Slice、Clip、Isosurface、Glyph、Streamline 成功时，统一后端事务隐藏当前窗输入；失败不撤旧图，其他窗口不受影响，之后眼睛仍独立。
- 隐藏当前切面只隐藏本体，辅助平面和六手柄仍在。现在同时撤下当前对象预览，迟到回执不能撤别的对象预览。
- 持续拖动第一帧后，更新草稿会清空预览并取消手势。现在保留同一草稿的手柄，串行后续帧从上一回执的新坐标继续，切对象/窗口/失焦仍取消旧手势。
- 皱折 Clip 使用 ExtractGeometry 的 inside 定义，与普通 Clip 保留半空间相反。现在两个模式的反侧开关一致，皱折只影响完整保留边界单元。
- Probe 已采样，但应用/重开后侧栏没有自动表。现在直接显示后端权威采样行。
- 新等值面没有默认用计算场着色。现在补齐原约定，显式纯色和显示草稿优先。

## 实测结果

- 后端受影响回归：77项通过，包含13项新增三维圆柱几何/数值检查；最终补充的等值面默认着色断言也已重跑通过。
- 前端：157项通过。类型、HTTP/渲染契约检查与前后端发行构建通过。
- 正式8091真实浏览器：Local 12项、Remote 12项，共24项通过。原始记录 `formal-final/report.json`，无HTTP错误、无未处理浏览器异常，446份场景命令回执。
- 覆盖眼睛、云图及线框、普通Slice、皱折Slice、皱折Clip、Isosurface、Contour、Glyph、Streamline、Probe、线采样/图窗/表格、六手柄持续拖动及Apply。
- 每种模式的基础显示及8种结果逐一隐藏/恢复；隐藏后模型检查区残留像素均为0。六手柄每个都有7次连续成功回执；拖动不增长正式修订，Apply后才生成新切面。
- 数值：Probe (2,0,0) 的 Velocity=(0.9375,约0,0)、Pressure=0.12109375、LinearTruth=2；线段 (1,1,0)→(3,1,0) 的20个样本全部有效，LinearTruth=3→5。
- 后端逐点验证切面方程、等值方程 x+2y+3z=2、剖切半空间、皱折边界带、流线绕开圆柱与真实积分时间。

## 测试文件与复现

`cylinder-flow-3d.vtk`：40,800点、36,864六面体，Velocity/Pressure/LinearTruth，5.4MB。这是圆柱势流加轴向变化的解析功能验证场，不是Navier–Stokes仿真求解结果。SHA256见 cylinder-manifest.json。

在8091选择“文件 → 打开服务器文件”，默认可浏览整个进程可读文件系统；浏览到`outputs/dojo-vis-cfd-repair-20261125`目录，选择该VTK文件打开。也可以使用“文件 → 上传文件并打开”。新建Slice应用后会隐藏输入；需要叠加时再打开输入眼睛。选择Probe时输入 (2,0,0) 可核对上述真值；圆柱内 (0,0,0) 属域外，应显示无效。

可重复脚本：仓库 tests/browser/make-cfd.py、react-cfd.cjs；后端 server/tests/modules/test_cfd_acceptance.py。完整命令和证据边界见 docs/testing/BASELINE.md。

## 实际采用与回退

后端独立安装 dojo_vis_data/releases/0.2.0-cfd-repair-20261125-r1，PID41441，未改共享venv。前端镜像 dojo-vis-react-web:cfd-repair-20261125-r1；精确镜像、旧容器及context见 formal-adoption.json。旧安装和旧容器保留；恢复旧service记录中的安装/context启动8094、恢复旧前端容器即可回退。

原45份配置和24份资源逐文件摘要不变；默认服务器目录仍未限制，环境/调用方清单覆盖规则保留。没有操作193、Compute、Studio、GitOps，也未提交/推送混合工作区。本次不是193/Linux/OSSFS2验收；截图、数字与测试通过仅对应本机8091当前产物。
