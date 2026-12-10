# AI4E_Vis 开发入口

本仓库维护独立可视化包 `ai4e-viz`，Python 导入名为 `ai4e_viz`。本地安装、启动与停止见 [独立运行指南](STANDALONE.md)。

仓库同时维护独立报告包 `ai4e-report`（`report/server`）与报告前端（`report/web`）。报告不属于VIS业务模块，不导入 `ai4e_viz`，只通过Control及临时VIS转接获取科学数据。产品规范见 `docs/PRD/report.md`，运行与扩展见 `report/README.md`，开发规则见 `.cursor/rules/report-development.mdc`。报告目标能力与已验证交付分别记录，不能把设计和任务卡当作已实现功能。

## 总纲
本文件是仓库的开发入口。它只写路径和长期规范：每章说明去哪里看、遵守什么，正文以该章给出的文档为准。
书写本文件时，不写入某一次实施、实施计划或具体业务场景。迁入清单、进度和验收结果放在相应记录中。
路径：`docs/PRD/README.md`、`docs/architecture/architecture.md`
1. VIS 拥有可视化交互、数据读取、场景分析、配置和显式输出；Trame 与 VTK 随独立服务交付。
2. Studio 负责 JS 宿主融合，Control 交接授权和项目、作业、结果上下文。VIS 不通过 Compute 转发，不接管训练和作业调度。
3. 产品约定、架构与当前代码对同一件事说法相反时，报告差异，不自行选一边；目标设计不能当成已实现接口。

## 架构文档
路径：`docs/architecture/architecture.md`
1. 模块怎么分、谁调用谁，以正式架构文档为准。讨论中的候选方案未经确认不改为现行结构。
2. 目录方案中的第一层及职责如下。仓库按 `frontend/` 与 `server/` 分开；Python 使用 `server/src/ai4e_viz/` 标准单包，导入名不变。子目录和实际调用链直接查源码，不用旧模块注册表推断功能。
```text
frontend/             React工作台、双模式视口、类型化客户端和宿主包
report/               独立报告前后端、契约与测试；不共用VIS数据库或VTK运行时
server/
├── src/ai4e_viz/
│   ├── service/      唯一HTTP/WS入口、worker和渲染协议装配
│   ├── modules/      来源、读取、任务与工作区存储、公共会话底座、物理场、输出和纯VTK七模块
│   ├── readers/      底层读取
│   ├── conversion/   转换辅助
│   ├── infrastructure/ 技术原语
│   └── resources/    显式案例与发行资源
└── tests/            后端行为、协议和包边界
contracts/            从后端生成的契约快照与渲染能力描述
tests/browser/       真实跨端界面验收（根tests）
deploy/               独立VIS组合与运维
scripts/              服务管理、契约及测试工具
docs/                 产品、架构、接口与实施证据
```
3. React工作台调用统一后端业务门面，不持有第二份科学场景。Trame/WSLink留在server的渲染适配；VTK是会话进程内库，不另建服务。server不包含完整工作台表单、旧trameUI或第二套长期界面。Studio只做宿主集成。
4. 写入使用显式运行根或授权输出作用域，不写源码、安装目录或原 Dojo 数据。当前源码、安装副本、运行进程和实际部署分别核对。

## 对外接口
路径：`docs/api/README.md`；现行声明为 `server/src/ai4e_viz/service/api.py` 和实际挂载模块的 `api.py`。
1. 只按实际挂载的 HTTP、WebSocket 和 Trame 通信协议调用；内部 Python 方法不等于公开接口。
2. 路由负责协议与错误转换，业务规则由所属模块负责；浏览器、宿主和后续 Agent 适配复用同一业务能力。
3. 改接口时同步输入、输出、错误、兼容边界、调用方和相关测试。Control/Studio 生产接入和 MCP 未落地前，不写成可用能力。
4. 浏览器使用受控来源身份。服务器文件目录由可信调用方的本次清单覆盖环境默认范围；两者未配置时可浏览服务进程可读的全部文件系统。浏览器列举和打开仍只传根身份和相对目录；完整路径定位必须先由后端转换为已有授权根内身份，不能自行填用户名或绝对路径扩权；可信HTTP登记需控制凭据，不透明ID不代替用户认证与权限校验，不向浏览器泄露内部凭据。

## 查询代码仓库的索引
路径：`.context/`
1. `.context` 保持为空，不自动生成索引、占位文件或恢复旧内容。
2. 当前直接使用 `rg --files`、`rg` 和源码调用链定位文件，同时查看相关文档与测试。
3. 若以后需要恢复索引，先确认范围和格式；本文件不抄逐文件清单。

## 运行环境与技术栈
路径：`server/pyproject.toml`、`server/requirements.lock.txt`、`frontend/package.json`及锁文件、根 `.venv`、`STANDALONE.md`
1. 项目要求 Python >=3.12，现有本机环境为 Python 3.12；后端使用 FastAPI、Trame、VTK、NumPy，持久化按现有模块使用 SQLite。
2. 只用本仓库 `.venv`。`server/requirements.lock.txt` 是现有本机运行和测试版本记录；`docs/migration/legacy-backend-requirements.txt` 是来源材料，不作为新的安装入口。
3. 默认不运行 `uv sync`，不为测试或文档改动重装环境。React/Vite前端有独立构建与锁文件；后端依赖不重复写在根目录，宿主共享React不重复打包。
   报告依赖单独声明在 `report/server/pyproject.toml`、`report/web/package.json` 及各自锁文件；VIS不因报告引入Chromium或Office导出依赖。工作目录为worktree时使用本仓库原有 `.venv` 的绝对路径，不重装共享环境。
4. 命令从仓库根执行：
```bash
uv run --no-sync python -P -m pytest <相关 server/tests/ 路径> -q
# 前端脚本以frontend/package.json中实际声明为准
uv build --wheel --project server
```
5. 安装与启动条件不满足时报告事实，不编造命令或默默改变依赖。源码修改、wheel 安装更新和运行进程更新分别记录。

### 从零启动服务

安装、依赖准备和更新步骤以 `STANDALONE.md` 为准；不复用或修改原 Dojo 环境。

1. 按独立运行指南准备本仓库 `.venv`、依赖和当前发行包。分别构建React前端与后端wheel；静态产物与API/渲染服务按独立VIS部署组合交付。
2. 确认 `DOJO_VIS_PORT` 和 `DOJO_VIS_DATA`，运行数据放在源码树外；端口冲突不接管其他进程。
3. 已具备运行条件时使用：
```bash
uv run --no-sync python scripts/service.py start
uv run --no-sync python scripts/service.py status
uv run --no-sync python scripts/service.py stop
```
4. 默认入口为 `http://127.0.0.1:8091/workspace/`。服务管理只操作本实例API，React静态入口按独立运行指南单独部署；正式入口和跨平台渲染另行验收，不能以 HTTP 存活代替。

## 代码书写规范
路径：`.cursor/rules/ai4e-vis-backend.mdc`、`.cursor/rules/ai4e-vis-frontend.mdc`、`.cursor/rules/ai4e-algorithm-architecture.mdc`
1. 每个 Python 文件有中文模块 Docstring，每个函数、方法和类有中文 Docstring；JS/JSX 有中文文件头，函数、Hook 和组件有中文说明。
2. 业务上需要分开看的代码块，每块有中文注释。复杂坐标、单位、拓扑、事务、异常补偿、交互和性能取舍说明原因，不逐行翻译语法。
3. 改代码、目录或职责之前，沿源码核对谁提供输入、谁消费输出、交接什么、失败时谁感知。
4. 每次改动核对源码导航、测试、本文件、`docs/PRD/`。有变化才更新；`.context` 保持为空，导航核对以源码为准。改 PRD 功能正文须先确认；当前对已明确范围的授权不重复询问。
5. 业务模块先按职责组织，再按复杂度分层；跨模块使用公开门面，不读取其他模块的私有 Repository、SQL 或状态。不为纯函数和小模块制造空壳层。

## 测试规范
路径：`docs/testing/BASELINE.md`；后端用例在 `server/tests/`，前端在 `frontend/tests/`，跨端真实界面在根 `tests/browser/`。
1. 只选受影响用例；真实行为变化缺少覆盖时补相关测试，不跑无关全量代替，也不为纯文档改动制造业务测试。
2. Python 使用现有指定路径命令；React和渲染适配变更核对事件到统一业务命令及真实浏览器。本地几何和远程图像分别验收，不能用组件替身代替真实像素。不改断言或基线来掩盖失败。
3. 测试只使用临时运行根、SQLite 和受控样例；不写真实用户数据或原 Dojo 数据。
4. 单元、替身、HTTP、安装、真实网格、浏览器、本地/远程渲染和宿主集成分别报告。未运行、跳过、失败不能计作通过。
5. 有 Web 消费链的变更核验源码/构建、安装副本、进程/会话和实际入口；保存后重开，导出后下载读回。未授权的正式服务操作先完成可审阅准备，再说明具体所需授权；已有授权不重复询问。

## 其他规范
1. `.cursor/rules/ai4e-vis-backend.mdc`：Python、模块门面、轻量分层与持久化边界。
2. `.cursor/rules/ai4e-vis-frontend.mdc`：独立React工作台、渲染显示副本与Studio宿主边界。
3. `.cursor/rules/ai4e-algorithm-architecture.mdc`：纯 VTK、网格读取、数据转换与数值语义。
4. `.cursor/rules/project-context-entry.mdc`：阅读顺序、源码导航与当前空索引约定。
5. `.cursor/rules/clarify-before-execute.mdc`：有实质歧义时澄清，至多追问三个致命问题；已明确的任务直接执行。
6. `.cursor/rules/error-log.mdc`：核实过的纠正和返工事实追加 `error.log`，不写敏感信息、不提炼。
7. `.cursor/rules/lessons.mdc`：正式编码方针由既定提炼流程确认后维护。
8. `.cursor/rules/plan-business-alignment.mdc`：已决定落地的实施计划骨架；架构讨论和范围澄清不套用。
9. `.cursor/rules/prd-writing.mdc`：PRD 六节式、功能点编号和书写边界，完整写法见 `docs/PRD/README.md`。
10. `.cursor/rules/report-development.mdc`：独立报告的来源、快照、权限、导出与测试边界。

## 先问再做
1. 实施未确认的架构候选方案，或新增正式架构未声明的模块、目录和服务入口。
2. 修改 PRD 功能正文、对外字段契约或模块间调用方向。
3. 新增依赖，变更持久化结构，或者执行未在当次授权范围内的发布、重装、服务重启和数据迁移。
4. 恢复 `.context` 索引、修改其他仓库或扩大宿主集成范围。

以上事项已有明确授权时按授权执行，不重复确认；讨论和只读核查本身不等于实施授权。

## 禁止
路径：`docs/architecture/architecture.md` 及适用开发规则。
1. 不把目录、占位、旧注册表、历史报告和候选方案当作已交付功能。
2. 不把 VIS 移回 Compute 或新增 Compute 转发依赖；不由 Studio 维护第二套 VTK 场景。
3. 不在路由中执行 SQL 和数值算法，不跨模块访问私有状态，不让纯 VTK 内核反向依赖 Trame、HTTP、权限或业务存储。
4. 不在保存配置时复制原始网格，不删除引用的原始资源，不原地改写固定修订或已有成功产物。
5. 不提交凭据、运行环境、依赖目录、缓存和真实用户数据，不把任意服务端路径开放给浏览器。
6. 不修改其他模块或检查器来绕过本模块问题，不用替身、HTTP 200 或构建成功冒充真实可视化验收。
7. 不修改、重装或重启原 Dojo；提交、推送与发布遵循当次用户授权。

## 历史任务维护例外

不继承原 Dojo、Compute 或其他会话的维护例外。已有授权按具体任务范围生效；历史测试、发布和人工覆盖记录不能代替当前版本验收。
