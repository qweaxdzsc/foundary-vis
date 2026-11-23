# 按用户授权目录与科研文件浏览组件

## 业务描述总结

- **做什么**：每次工作台按可信调用方给出的用户名和允许目录，只浏览、打开这些目录内的结果；默认进入第一个授权目录。
- **怎么做**：可信宿主登记用户与目录，取得独立工作台身份；JupyterLab 官方文件浏览组件负责界面，现有来源门面在列目录和打开文件时再次验证范围。上传、案例仍在各自菜单，新工作区保持空。

## 实施评审

### 功能点

**主功能 A：按用户限定本次会话目录**

BDD：Given 可信宿主为甲乙分别登记不同目录；When 甲浏览或打开服务器文件；Then 仅能使用甲的授权根，不能用姓名、乙的根身份、父路径或软链接获取其他目录。

子功能：A1 控制令牌保护登记、拒绝缺失用户或非法目录；A2 独立上下文与会话绑定、原路径和复合依赖检查；A3 CLI和启动器支持显式用户名和目录，不扩到整个机器。

**主功能 B：使用 JupyterLab 官方文件浏览器选择结果**

BDD：Given 本次用户有已授权目录；When 从文件菜单打开服务器文件；Then 默认进入首个根，可切换授权根、面包屑导航、过滤、名称排序和键盘选择，确认后原位读取。

子功能：B1 只读目录协议与连续分页；B2 组件销毁取消请求、错误可见；B3 保持空工作区、上传、案例、保存重开和输出。

### 接口

新增 `POST /api/contexts`（可信上下文登记）：服务启动时设置 `AI4E_VIS_CONTROL_TOKEN`（控制凭据），调用方以 `Authorization: Bearer ...`（请求认证）提交 `username`（用户标识）、`file_roots`（允许目录）以及现有 `scope`（保存作用域）；返回 `context_id`（本次能力身份）和工作台相对地址。前端只持本次能力，不提供自行填用户名切权限的入口。该身份为短期持有者能力，须通过可信宿主定向交付；不声称已接入生产登录系统。

典型可信请求（拟新增；路径须为部署进程可读的实际共享目录）：

```json
{
  "username": "zhangsan",
  "file_roots": {"jobs": {"name": "我的作业", "path": "/var/lib/runs/zhangsan"}},
  "scope": {"scope_id": "project:zhangsan", "project_id": "project", "task_id": "zhangsan", "root": "/var/lib/vis/zhangsan", "writable": true}
}
```

调用时先登记，再打开返回地址。每次换用户或目录重新登记；不能在浏览器查询参数里增加用户名或机器路径取得权限。CLI（拟扩展）可 `ai4e-vis --context context.json --username zhangsan --file-root 作业=/var/lib/runs/zhangsan`。`scripts/service.py`（本机启动器）通过 `AI4E_VIS_USERNAME`（用户）及 `AI4E_VIS_FILE_ROOTS`（名称到路径的JSON）注入；未指定时只授权本机用户和原安全工作文件目录。公网多用户部署不配置公开默认context，各用户由可信宿主登记后定向访问。

### 架构改动

- 上下文装配校验用户和根，服务入口保护可信登记；来源和物理场沿现有公开门面继续校验，不新增模块或数据库。
- Trame中嵌入官方JupyterLab FileBrowser/Lumino widget，使用只读 Contents 适配，不部署Jupyter后端、不迁移Vue、不另建frontend工程。移除elFinder/jQuery；构建工具在scripts内，已构建资源随wheel交付。

### 文件改动

```text
src/ai4e_viz/
  service/runtime.py, api.py       修改：用户目录校验与受控登记
  cli.py                          修改：用户名和目录输入
  trameUI/client/server-files.js   修改：授权目录适配与组件生命周期
  trameUI/client/vendor/           替换：Jupyter官方构建及许可证
  trameUI/layout.py                修改：随包组件加载
scripts/
  service.py                      修改：本机用户和明确目录配置
  file-browser/                   新增：固定依赖、锁文件和可复现构建
tests/
  modules/test_server_files.py     修改：用户隔离、鉴权与越界
  client/server-files.test.cjs     修改：只读协议、分页与错误
  browser/workspace.cjs            修改：正式组件操作断言
docs/, STANDALONE.md, AGENTS.md    核对并同步当前约定
```

### 实施步骤

1. 保存源码、配置、PID和release恢复点，核对用户→目录→场景→VTK链路。
2. 实现A1–A3，验证两用户隔离和不可自助提权，原文件与成功场景保持。
3. 实现B1–B3，清理旧组件，记录固定版本/许可，相关Python和Node测试通过。
4. 核对AGENTS、规则、架构、PRD及测试，保持.context为空。
5. **发布硬验收**：独立wheel/release仅更新已授权8091，保留旧release、28091和共享安装；失败以原release/原配置回退。
6. **正式Web硬验收**：在 http://127.0.0.1:8091/workspace/ 实际浏览、切根、过滤、键盘选择、原位打开，验证默认空/案例/上传/保存重开/PNG与录制。证据放源码外 outputs/dojo-vis-user-files-20261120；未完成不称验收完成。

### 测试用例

- A1：无令牌/错令牌/缺用户/非法根拒绝；合法登记不回传绝对路径；modules/test_server_files.py（HTTP与装配）。
- A2：不同用户同名根不能串用，错误会话、父路径、外逃软链接拒绝；原路径与复合依赖保持；同上及现有真实会话用例。
- A3：启动配置显式根替代默认根、默认安全目录；CLI与脚本契约测试。
- B1：多页中文目录完整、只读操作拒绝；client/server-files.test.cjs（适配）与正式浏览器。
- B2：关闭取消请求、失败不冒充空列表；同上及既有file_actions用例。
- B3：正式浏览器原业务断言保留，保存重开/下载回读。

当前范围为本机8091；193容器与Linux/Windows实机未验。目录能力不是操作系统用户切换；服务进程本身也须有读取权限。上传资产列表仍是既有独立实例语义，本次不声称完整资产多租户改造。

### 最终验收结果

已完成用户目录授权及JupyterLab官方FileBrowser只读接入，并应用本机8091独立release。Python相关28项、Node18项、正式HTTP7组通过；正式浏览器19步、0脚本错误，覆盖两用户目录隔离、切根、过滤、键盘选择、真实VTK打开、保存重开、上传、案例、PNG导出及录制下载读回。最后强化权限断言后，权限相关18项再次通过。

源码与安装125文件一致，共享安装134个非缓存文件及28091进程、原VTK均保持；`.context`为空。证据位于 `/Users/zonghui/Documents/ChatGPT/AIforEngineer/outputs/dojo-vis-user-files-20261120/REPORT.md` 及同目录 `verification.json`。193部署、Linux/Windows实机、本轮远程渲染及Playwright harness未运行。未commit/push。
