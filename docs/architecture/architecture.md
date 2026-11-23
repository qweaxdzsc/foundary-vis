# AI4E_Vis 模块化架构

## 1. 目标与核心原则

独立 `ai4e-viz` 发行包，Python导入名 `ai4e_viz`。完整可视化功能归Trame，Studio后续只做JS宿主融合，Control交接授权和项目/作业/结果上下文。VIS独立运维，不经Compute转发。生产Control协议和MCP仍属后续能力。

按实际职责保留六模块，再按复杂度分层。小模块不制造空壳。VTK是进程内计算库；Trame以Python描述UI并通过浏览器Vue/JS显示和同步，不是Python转译React，也不另建VTK服务。

## 2. 六个一级模块

- `dataAssets`：上传、授权目录浏览、原位文件/案例来源身份、依赖及文件定位。
- `visDatasets`：完整网格、字段、时间和复合成员读取。
- `visTaskManage`：声明配置、兼容、布局和参数校验；不负责训练任务调度。
- `visPhysField`：场景、对象、分析、显示及会话监督。
- `visIO`：配置资产、固定修订、显式输出和下载。
- `visEngine`：纯VTK/数值、采样、缓存及几何辅助，不依赖Trame或业务存储。

## 3. 仓库结构

```text
dojo_vis/
├── AGENTS.md
├── .context/                       保持空
├── .cursor/rules/
├── src/ai4e_viz/
│   ├── __init__.py __main__.py cli.py
│   ├── service/                    HTTP/WS、上下文与进程/UI装配
│   ├── trameUI/                    完整界面与事件适配
│   │   ├── dialogs/                导入、保存、重开、配置和输出
│   │   └── client/                 浏览器JS/CSS及轻量启动页
│   ├── modules/                    六个业务/内核模块
│   ├── readers/                    网格和张量读取辅助
│   ├── conversion/                 转换辅助
│   ├── infrastructure/             进程、存储、网络和日志原语
│   └── resources/                  随包样例
├── tests/                          Python、浏览器脚本及界面验收
├── deploy/                         独立VIS部署边界说明
├── scripts/service.py
├── docs/
├── pyproject.toml
└── requirements.lock.txt
```

使用标准src布局，不再有backend/frontend工程；原inspect改为readers，避免遮蔽标准库。wheel直接包含包及资源，不注入sys.path、不创建旧顶层模块别名。

## 4. 后端 DDD 设计

模块公开 `__init__.py` 提供跨模块门面。API只处理协议/错误，Application编排用例/事务/补偿，Domain保存纯规则，Repository独占模块持久化并复用Infrastructure原语。小模块按需合并简单规则，不建立空层。

方向为 `service → module.api → application → domain/repository/adapters → infrastructure`。业务模块不导入service或trameUI；会话监督接受服务注入的可序列化worker入口。

## 5. 物理场二级业务与同进程界面

`fieldVisualization`、`dataExtraction`、`dataOverview`共享一级命令、场景、上下文、存储和Trame会话，不建立二级端口/Router/Repository。

`service/session_worker.py`创建物理场公开门面的 `Scene` 并装配 `trameUI/layout.py`。IPC与Trame事件共用该进程主事件循环，只有一份业务场景。物理场门面显式公开界面必需的场景/渲染能力；UI不导入私有Repository或SQL。场景持有网格、渲染窗口、对象与临时几何，UI持有选中、表单和草稿。UI访问渲染句柄用于Trame视口、相机与手柄适配，不新增后台计算服务。

## 6. VTK内核、读取与转换

`visEngine`只放纯VTK和数值能力，不包含HTTP、Trame、任务、权限、资产或报告语义。`readers`负责实际底层文件读取，`conversion`负责张量/点等转换。原Dojo的完整算法平台不因目录迁移恢复。

## 7. Trame界面与浏览器边界

完整界面在平级 `trameUI/`：布局、工具栏、树、属性、分析、导入、JSON配置、保存/重开、导出及录制。`client/index.html`和`bootstrap.js`只创建会话iframe、心跳、关闭与显隐交接，无独立React工程。

服务器文件选择使用随包交付的 JupyterLab 官方 FileBrowser（4.6.6）只读 widget，在现有 Vue 2/Trame 中挂载；面包屑、名称过滤、排序和键盘选择使用官方组件，多根选择仅来自本次用户的授权清单。只读 Contents 驱动调用现有目录 API，不部署 Jupyter 服务，不启用编辑器、内核或写文件能力，不新增前端工程。维护构建位于 scripts/file-browser，固定依赖与传递许可证随交付保存。

文件操作由Python表单发出异步浏览器意图，`client/workspace.js`调用现有同源API；API经所属业务和IPC操作同一场景。worker不在Trame回调里同步等待自己的IPC。请求代次防止迟到列表或轮询覆盖新操作；保存使用固定请求身份、乐观修订；导出核对当前场景等于已保存修订，CSV使用场景提取事实。实际录制使用浏览器媒体流，固定开始时的配置修订，并在停止/卸载时释放媒体资源。

Studio只维护入口、iframe、授权上下文、Tab生命周期和宿主事件。当前同源校验不能冒充任意跨域集成。旧Dojo专属宿主控制通道属于来源材料，不作为新VIS的生产协议。

## 8. 持久化、文件和可观测性

运行根由 `AI4E_VIS_RUNTIME_DIR` 解析，数据库可由 `AI4E_VIS_DB_PATH`指定，兼容已有QODER变量。默认演示运行根在源码外相邻dojo_vis_data；配置/输出写可信scope。显式上传保存上传字节；可信共享来源绑定原路径，保存配置只记录引用和参数。身份和本机路径分开，不给浏览器任意路径入口。可信调用方通过受控制令牌保护的POST /api/contexts，或CLI的--username/--file-root、context的username/file_roots，按用户为每次工作台注入可浏览根；默认进入首个根。浏览器只持随机context能力，不能自行给用户名换权限。登记不会成为公开bootstrap；本机CLI默认context仅供本机独立入口，不用于公网多用户分发。来源模块返回根身份和相对目录，物理场应用门面复用先加载后发布的原位追加。目录列表只查元数据，明确打开时固定内容摘要和依赖；案例清单独立，新工作区始终为空。

失败保留原可用场景、源文件和已有成功输出。输出先暂存，成功清单提交后才能下载。缓存和临时几何不自动成为正式结果。测试用临时根与SQLite。

## 9. 注释与架构检查

Python中文模块/函数Docstring，JS中文文件头与函数说明；补偿、坐标、单位、拓扑、并发与性能取舍解释原因。`tests/test_package_architecture.py`检查布局、装配、依赖与打包边界，不能代替行为和真实浏览器测试。

## 10. 修改流程与验收

沿来源→界面→API→场景→VTK→存储/输出核对完整链路。同步AGENTS、相关规则/架构、PRD与测试，有变化才改；.context保持空。旧文档或测试数不能当当前证据。

先相关Python和浏览器脚本测试，再发行包隔离安装、真实网格与浏览器操作；保存后重开、输出下载读回。源码、wheel、安装副本、实际进程和正式入口分别报告。正式实例安装/重启需当次授权，不能以隔离验收代替正式生效。

## 11. 文档职责与独立运维

AGENTS是长期入口，本文是现行设计；PRD是用户行为，API文档是实际协议，规则约束执行，实施与迁移记录保存来源和验收。.context不生成索引。原Dojo历史材料不作为本包运行命令。

VIS自行安装、启动、升级及回退。FastAPI管理上下文/会话；每个会话有独立Trame/VTK进程，导出使用独立进程。心跳和租约回收按现行协议；服务重启后旧会话失效。MCP以后复用同一业务能力，不另建场景。

## 三维对象工作台规则

具名管线、计算与着色分离、草稿候选提交、对象/视图显示实例及既有算法保持。显隐只作用于目标和附件，不传播父子；样式修改不重跑过滤器。支持多视口、线图、时间与相机联动；本地渲染与Surface LIC远程交接保持。Linux、真实像素、透明输出、跨域和生产宿主分别验收。
