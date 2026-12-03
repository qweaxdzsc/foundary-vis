# 实时相机联动修复

## 范围与实现

原Local视口只在`onEndAnimation`回写相机，因此共享相机的其他窗口等到松手才更新。改为启用联动时在`onAnimation`直接同步同页Local副本，并经已有授权WS连接交付后端共享VTK相机；Remote标准鼠标/滚轮过程中推送轻量相机与相关图像。旋转、平移、缩放和双向操作均适用。完整位姿含位置、焦点、上方向、投影、尺度、裁剪范围和视角，不创建第二套科学场景、不重复读取网格、不执行科学过滤。

每连接只有一个在途包及一个最新待发姿态；源标识抑制本页网络回音，已显示姿态记录防止晚HTTP快照中断当前手势；其他窗口/工具栏新意图仍使旧手势失效，并先结清在途帧。相机身份包含会话、窗口和渲染模式。结束沿用原统一camera命令，关闭联动恢复独立。卸载撤订阅、清队列和释放显示资源。

新增WS RPC和topic同步至渲染契约；HTTP和依赖不变。不涉及193、Compute、Studio、GitOps或其他端口，不执行commit/push。

## 验证状态

2026-11-25：前端全量173项通过；追加在途相机屏障回归后，客户端定向9项通过（总用例174项，新增后未重复全量）。后端相关58项通过，含真实WS姿态/远程图像推送；HTTP及渲染契约检查、类型和站点/宿主包构建通过。

隔离候选真实浏览器17项通过：Local/Local、Local/Remote、Remote/Local、Remote/Remote四组合各验证旋转、平移、缩放及从右窗口反向旋转，另验关闭联动后独立。每次鼠标仍按住，回读至少两个不同中间姿态、两窗完整相机一致、目标模型真实像素变化及科学revision不变；松手后继续一致。无pageerror或HTTP错误。

正式8091已采用最新源码构建，并再次完成17项真实浏览器验收，全部通过。后端PID88761，独立安装`dojo_vis_data/releases/0.2.0-live-camera-20261125-r1`；前端镜像`dojo-vis-react-web:live-camera-20261125-r1`，镜像ID`sha256:2af43ab3e7c78264fc32716b75d7a0087b61e2e863dcbdcd588c93f9a2b3ed40`，正式JS为`assets/index-C7QpOYkp.js`。102份Python源码与安装副本一致，正式站点与官方文件组件字节一致。自有授权context及临时作用域验收，未保存测试配置；原45份配置和24份资源逐文件SHA256不变，8093/28091监听PID保持不变。

旧安装、旧容器及采用前SQLite保留回退。候选进程、容器、镜像和临时目录清理，只保留4张正式精选截图、精简报告及回退材料。证据：`/Users/zonghui/Documents/ChatGPT/AIforEngineer/outputs/dojo-vis-live-camera-20261125/summary.json`及`formal/report.json`。入口：http://127.0.0.1:8091/workspace/ 。
