# 成熟服务器文件浏览器实施

## 业务描述总结

- **做什么**：用成熟的服务器文件浏览组件替换自制目录列表，浏览作业目录、选择网格后原位打开。
- **怎么做**：组件负责目录树、导航、列表/图标、排序和键盘选择；现有来源服务提供授权目录元数据，打开接口负责原路径校验和网格加载。

## 实施评审

用户已明确要求采用成熟组件；选用 elFinder 2.1.70，只使用只读浏览功能。jQuery 3.7.1、jQuery UI 1.13.3 和 elFinder 官方资源随本包交付并保留许可证/摘要，不新增 Python 依赖、服务或前端工程。本轮继续此前授权的同一8091功能交付，保留28091和共享环境。

### 功能点

**主功能 A：在成熟浏览器中选择服务器文件**

BDD：Given 部署者配置共享目录；When 使用者浏览目录并选择 VTK 后确认；Then 原文件出现于场景且不被上传、复制或移动。

子功能：A1 目录树/路径/前后导航、列表与图标、排序、键盘选择；A2 分页目录适配与中文路径；A3 根身份和只读操作限制、关闭后取消迟到请求、失败保留场景。

**辅助 B：保持上传、案例、空工作区及保存导出行为。**

### 接口

`client/server-files.js`（组件适配）通过 `workspace.js`（同源请求）调用原有分页目录接口，只交接受控根身份和相对路径；返回选择给 `FileActions`（表单）后经原文件打开接口进入唯一场景。错误由组件或原文件表单显示，不新增后端协议。

### 架构改动

- Trame 界面内嵌成熟组件及只读适配，取代自制列表/翻页/切根代码；业务模块和 VTK 职责不变。
- 浏览器依赖随 wheel 固定交付：离线可用，不触及共享安装环境。

### 文件改动

```text
src/ai4e_viz/trameUI/
  dialogs/__init__.py            修改：用组件替换自制目录列表
  layout.py                     修改：注册随包组件资源
  file_actions.py               修改：接收文件选择并复用原打开接口
  client/
    server-files.js             新增：成熟组件和只读协议适配
    vendor/                     新增：官方资源、许可和摘要
    workspace.js                修改：复用同源目录请求
    workbench.css               修改：容器和忙状态样式
tests/
  modules/test_file_actions.py   修改：选择/忙状态/迟到事件
  client/server-files.test.cjs   新增：分页、中文目录、只读命令
  client/workspace.test.cjs      修改：目录请求入口
  browser/workspace.cjs          修改：成熟组件真实导航与选择
docs/
  architecture/architecture.md   修改：记录组件所在界面边界
  PRD/dataAssets.md              修改：浏览器用户操作
  testing/BASELINE.md            修改：对应测试入口
```

### 实施步骤

1. 核对入口和现有进程、保存源码及启动恢复点；圈定目录到原位打开的消费链。
2. 接入成熟组件，移除被替代的自制目录事件；授权目录、分页、只读、取消和失败语义均可验证。
3. 核对 AGENTS、源码导航、架构、PRD、测试；不改变模块层次，.context 保持空。
4. 运行定向 Python/Node 测试并构建独立 wheel；许可和资源摘要完整。
5. **发布硬验收**：独立 release 安装，只重启 http://127.0.0.1:8091/workspace/；保留旧 release 可回退，28091与共享 .venv 不改。
6. **正式 Web 硬验收**：在8091真实操作成熟浏览器、原位打开、空场景、上传/案例、保存重开及PNG/录制下载回读，证据放源码外 outputs/dojo-vis-elfinder-20261120。未完成此项不称交付完成。

### 测试用例

- A1：已授权根中操作目录树/前后路径、视图切换/排序及键盘选择，正确选中实际 VTK；`tests/browser/workspace.cjs`（正式界面）。
- A2：超过100条/中文子目录，完整列举且只访问当前目录元数据；`tests/client/server-files.test.cjs`（协议适配）。
- A3：未授权身份、写命令、接口失败/迟到事件均不越权或误开；`tests/client/server-files.test.cjs`、`tests/modules/test_file_actions.py`、既有服务器文件权限用例。
- B：新建空、显式案例和上传、非法配置保留、保存重开、透明PNG和WebM读回；原正式浏览器用例保持业务断言。

Linux/Windows 实机与193容器部署本轮未授权，不以macOS验收代替。部署挂载和可读权限仍按现有说明配置。

## 实施与验收结果

2026-11-20已完成并应用8091，wheel `fae50365c920ec5017d6ac92db9be2a3bba9d406ac20d6a74db1f09f2dd0474b`，PID65198。20项Python、18项Node；正式入口本地/远程各10项浏览器全部通过，原位引用未调用上传、原VTK摘要未变，PNG透明与录制首帧已回读。28091和共享安装不变；未提交推送。完整回执位于源码外 `outputs/dojo-vis-elfinder-20261120/REPORT.md`。兼容性和传输适配返工已追加error.log；早期失败证据保留，最终浏览器目录为browser-mature-final与browser-mature-remote。
