# AI4E_Vis 前后端架构

## 1. 范围与当前实施边界

VIS 是独立仓库、独立发布与运维单元。React工作台位于 `frontend/`，Python业务与Trame/WSLink渲染适配位于 `server/`。Studio只负责JS宿主集成，Control交接授权、项目/作业和结果上下文，不经Compute转发。生产宿主认证与MCP不是目录拆分自动交付的能力。

同仓库的Report为独立产品与发布单元，位于 `report/`。它通过Control取数，作业产物和已保存可视化在上游改造完成前通过其内部临时转接调用VIS HTTP。Report不导入VIS Python模块、挂载作业目录或直连Compute/MLflow。各目标阶段和已验收能力分开记录于 `docs/report/`。

源码已按已批准计划分离，旧 `trameUI` 和Python静态工作台已移除；原功能的逐函数断言迁移记录保留在实施文档。目录、声明和源码修改不表示正式入口已更新；实现、候选测试和实际安装/进程/浏览器证据分别维护于实施记录。

## 2. 目录与产物

```text
dojo_vis/
├── report/                 独立报告前后端、契约和测试，不复用VIS数据库
├── frontend/
│   ├── src/
│   │   ├── workbench/       文件、管线、分析、显示、时间、提取和输出UI
│   │   ├── session/         快照、草稿、租约、重连和宿主生命周期
│   │   ├── render/          vtk.js本地显示与WSLink远程图像适配
│   │   ├── api/             从后端生成类型及客户端、传输适配
│   │   └── file-browser/    JupyterLab官方widget只读挂载
│   ├── examples/host/       独立站点与隔离宿主例子
│   └── tests/               前端行为与包消费测试
├── server/
│   ├── src/ai4e_viz/
│   │   ├── service/         HTTP/WS、会话worker、渲染协议装配
│   │   ├── modules/         业务七模块（新增独立 visSession 会话底座）
│   │   ├── readers/         底层读取
│   │   ├── conversion/      转换原语
│   │   ├── infrastructure/  存储、进程、网络和日志
│   │   └── resources/       显式案例与随包资源
│   ├── tests/               Python业务、协议与架构回归
│   ├── pyproject.toml       后端唯一依赖/发行声明
│   └── requirements.lock.txt 原环境版本记录
├── contracts/               后端生成的OpenAPI及渲染协议/能力快照
├── tests/browser/           跨端真实浏览器与可解析VTK夹具生成
├── scripts/                 服务与契约工具
├── deploy/                  VIS自身的独立部署与回退
├── docs/                    产品、架构、接口、运行和实施证据
└── .context/                保持空
```

保留Python导入名 `ai4e_viz`，不注入旧Dojo别名。后端wheel与前端npm包/静态站点分别构建；根配置仅提供统一开发入口，不复制第二份Python依赖。React与约定的宿主共享依赖不重复打包；VIS特有依赖独立锁定并验兼容。

## 3. 后端七模块与依赖方向

- `dataAssets` 独占上传、资产身份、受控目录/来源与原文件定位（通过 `infrastructure/storage/oss` 写入 OSS 上传前缀）。
- `visDatasets` 读取完整网格、字段、时间及复合成员。
- `visTaskManage` 管 Studio/独立页统一任务域映射、配置/布局校验，以及基于 `infrastructure/storage/oss` 的 OSS 任务级共享工作区不可变修订存储（不管理训练作业）。
- `visSession` 独立公共会话底座：统一管理 Studio 与独立页会话进程监管、本地 POSIX 任务级单人编辑租约锁（10s 续约 / 30s TTL / 30s 无改动空闲自动刷盘释锁 / 单调 `fencing_token`）、操作三分类混合自动保存编排与同任务多会话协同广播。
- `visPhysField` 管三维场景、分析、显示、预览、播放、提取/图表与批处理业务。
- `visIO` 管手工命名配置资产、固定修订、任务工作区摘要入口、显式输出、取消和成功下载。
- `visEngine` 是纯VTK/数值、采样、几何辅助与有界缓存。

依赖方向为 `service → visPhysField/visIO → visSession → visTaskManage/dataAssets → infrastructure/storage/oss`；纯内核按实际职责复用，不套空壳DDD。API只处理协议与错误，Repository独占模块表/SQL。跨模块从公开门面调用，不访问别人的私有存储。`visTaskManage` 不反向导入 `visSession`/`visPhysField`，`visSession` 不反向导入 `visPhysField`/`service`，业务不反向导入React、旧UI或service，内核不依赖HTTP、Trame、权限和SQLite。

## 4. 唯一业务事实与契约

场景及VTK数据只属于会话worker，前端保存草稿、选中和显示副本。PythonUI原先持有的业务默认值、临时几何、播放、图表和提交事务迁回所属业务用例；无完整UI也能执行打开→分析→保存→输出。

后端类型模型与操作定义是唯一业务契约源。OpenAPI生成根快照与前端类型；WS事件、RPC版本和能力另有明确描述及运行验证。既有命令接口保持兼容；新版壳显式选择，包含请求身份、修订、结果/操作状态与可识别错误。场景、资产及呈现修订不混用，IPC关联号不等于业务防重。

事件只做通知/可丢失增量；序号缺口和重连后以授权快照恢复。超时未知结果先查询，不能盲重放有副作用请求。临时拖动和高频预览不每帧增长正式场景修订，取消不破坏已提交场景，失败保留可修正草稿。

## 5. 同会话Local/Remote渲染

VTK是进程内库，不另建一套VTK服务。Trame/WSLink留在后端装配层，负责几何、图像、相机和交互协议，不再维护完整工作台表单。

每个业务view由ViewRuntime映射到协议window/renderer。不同视口可混用本地几何和远程图像，复用同一科学datasets及过滤结果；切模式保持相机、字段、时间和显示语义，不通过重新导入或新建业务会话实现。

所有VTK读写共享同一会话执行边界，包括HTTP业务、RPC交互、预览和输出快照。只给HTTP加锁不足以保证安全，不允许worker同步等待自身IPC。视图关闭、连接断线、会话回收均释放对应窗口、订阅和GPU/媒体资源。

本地vtk.js不是完整C++VTK。Surface LIC等远程专属能力由能力声明约束，不能静默换算法。第三方RPC首renderer假设、轴开关、窗口viewport和布局/导出一致性须运行验证，不凭库里声明判定支持。

相机联动是渲染显示副本通道：同页Local窗口按权威`link_groups`在同一动画帧复制完整相机，后台仍只有原VTK共享相机。Local通过原授权WS连接的`viewport.camera.pose`交付最新位姿，Remote通过标准鼠标/滚轮协议更新同一相机；轻量`viewport.camera.subscription`通知关联Local显示副本，并持续出相关Remote图像。无须每帧HTTP、几何全量广播或科学过滤。单在途加最新待发帧限制慢网积压；同页回音及旧HTTP快照不能覆盖新手势，工具栏先结清在途相机帧。联动结束使用原业务命令保存最终位姿；关闭联动仍各窗独立。

## 6. 完整工作台与来源链

React提供文件、管线、属性、分析、云图/显示、视图、时间、Probe/线采样、曲线/表格、保存和输出。云图是字段→颜色映射，不生成等值几何；等值面和等高线分别是曲面/线的科学过滤，三者独立测试。

链路为可信宿主授权→目录/资产/案例选择→来源解析→会话业务→VTK→几何/图像→工作台或固定输出。每个失败都返回发起方，不撤下既有有效场景或成功产物。服务器打开与上传是独立入口，新工作区默认空，案例只在显式选择后导入。

文件浏览沿用JupyterLab官方只读widget，保留许可，不部署Jupyter服务。可信调用方登记用户名和允许根，显式清单覆盖环境默认范围；省略时由后端装配读取 `AI4E_VIS_FILE_ROOT`（兼容多根配置），未配置即从全部文件系统根浏览，仍受进程读权限和容器挂载限制。环境默认和每次清单在context登记时冻结，浏览器只拿根ID和相对路径；列目录只读元数据，真正打开时再次校验授权/软链接。控制令牌与worker私有端口不向浏览器开放，受控连接能力不等于完整生产登录。上传资产仍需按实际实例/用户边界报告，不靠前端隐藏实现隔离。

## 7. 显示、分析与时间语义

计算字段和着色字段独立；对象/视图显隐不向来源或父子传播。科学过滤与显示修改分开，改线宽/颜色不重读网格或重跑不变过滤。六个平面手柄只影响当前草稿；正式Apply才计算；临时最大化不覆盖固定布局。

按已声明point/cell、分量、坐标、单位和时间交接，不自动插值/配准。缺帧/缺字段明确提示，不显示旧结果冒充新帧。播放、预览、拾取和输出协调；Probe/线采样、图表与CSV来自同一真实数据事实，不能信任任意客户端表格为科学结果。

## 8. 保存、输出与文件系统

保存来源身份、参数和布局，不保存网格副本；历史固定修订不改写。任务级共享工作区以不可变顺序写修订落盘 OSS（`ai4e/vis/workspaces/<project_id>/<task_id>/revisions/<rev:06d>-<hash12>.json`，与 `ai4e/vis/uploads` 并列），严禁在 OSSFS2 上放置 SQLite、`flock` 或执行 `os.replace`；显式上传保存字节，共享NAS/挂载OSS来源原位只读；重开按当前用户实时权限复核并支持断链降级。PNG/CSV/动画与浏览器WebM录制分别验收，浏览器录制不冒充后端自动录屏。

输出基于固定修订，后台任务不依赖屏幕会话；成功清单提交后才能授权下载。取消和失败终态不能被迟到响应覆盖。状态、任务编辑租约锁表、SQLite/WAL、本地进程锁、临时文件及原子重命名必须放本地POSIX运行盘，不向只读NAS/OSSFS2来源写中间文件。

## 9. 构建、运行与正式采用

前端静态资源与后端由VIS自身部署组合交付，网关转发VIS自己的HTTP/WS；不增加Compute依赖。保留外部入口和路径前缀，内部worker不公开。开始更新前核对实际HTTP/HTTPS、安装、进程、挂载及用户权限，正式状态盘只允许一个实例写入。

源码、构建、安装副本、进程/会话和浏览器资源逐层核验。正式安装/重启/会话回收需当次授权，先准备可审阅候选和回退；实际发布与Agent正式Web冒烟是独立门槛。不得碰原Dojo8000/5173。

## 10. 维护和验收

按实际影响运行后端、前端、契约、科学数值、Local/Remote真实像素、隔离安装及正式入口测试。保存后新会话重开，输出下载读回；未运行/跳过/阻塞不能算通过。NAS、OSSFS2、Linux、生产宿主和MCP各有独立验收边界。

AGENTS只放长期入口，PRD是产品行为，本文是唯一架构正文，API文档写已落地协议，实施记录保存87项映射及证据。目录/职责变化同步规则、导航与相关测试；PRD正文先确认，.context保持空。

## 11. 独立报告

Report包含独立React前端 `report/web` 和FastAPI包 `report/server/src/ai4e_report`。service负责装配和HTTP；reports、catalog、snapshots、exports分别负责报告、目录、固化和导出，通过公开门面交接。只有adapters访问外部服务，infrastructure提供配置、SQLite、不可变文件与可恢复操作。不能跨业务模块访问私有SQL或Repository。

报告属于项目下的任务。每次访问都以当前用户Cookie与CSRF向Control核验，不信任浏览器角色声明。布局保存逻辑素材身份与快照引用；科学数据在拖入或明确刷新时固化，已提交快照不可改写。所有写入先屏蔽凭据和内部地址，凭据只在内存中使用。复制、撤销宽限、发布与导出都保留资源引用。

报告使用独立SQLite和POSIX数据目录，单实例写入。文件先原子提交再登记成功，下载只允许任务内已授权引用。后台操作不把半成品当成功，清理不把Control不可用或权限拒绝当作任务删除。Report的依赖、迁移、备份和运行状态均独立于VIS。

Studio提供同源只读工作流与差异表展示入口；Report不复制Studio计算代码。编辑、阅读和导出使用同一元素登记；离线导出固定数据与当时展示资源，不再取数。几何输出等尚未交付的上游协议以显式能力边界处理，不能把设计当接口。

Report内部监听8092，与现有VIS网关共用24569，由nginx `/report/`转发，不新增宿主端口。Report可单独构建和发布，Chromium只在Report镜像。正式发布及Agent正式网页冒烟仍为两个独立验收门槛，须具体环境授权。
