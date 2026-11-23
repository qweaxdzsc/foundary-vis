# AI4E_Vis 独立服务：来源、安装、接入与交付边界

## 迁移来源和目录

dojo_vis由原Dojo的packages/ai4e-viz提取，来源提交与裁剪清单保留在 [EXTRACTION.json](../../EXTRACTION.json)。本次迁入开发规范和文档，原Dojo保留不动；具体来源、摘要与范围见 [迁移记录](dojo-docs-migration.md)。

## 当前实现分层

当前FastAPI装配dataAssets、visPhysField和visIO公开路由，并托管包内轻量启动页；每个物理会话启动Trame/VTK工作进程。完整Trame界面、文件表单及浏览器JS/CSS同包，目录位于src/ai4e_viz/trameUI。其他模块是读取、声明或纯内核，不是额外部署服务。

## 项目—任务保存契约

当前scope、sources与bindings由可信CLI/Runtime提供；保存只记录来源与参数并写入scope指定目录。公开来源追加使用本实例已登记资产。原Dojo宿主的内部控制HTTP接口不是当前独立包的已开放接口；不能因历史描述存在就直接调用。

## 安装和运行

使用本仓库独立环境与 [STANDALONE.md](../../STANDALONE.md) 的既有步骤。运行数据默认放相邻dojo_vis_data，启动器只管理自己记录的进程。修改源码后要按授权范围更新构建/安装/进程，不能只凭源码改变宣称正式生效。原Dojo环境、8000/5173与既有会话不动。

## 宿主交接

目标为独立VIS仓库、部署与运维，Studio只放JS适配、Control交接授权和上下文，不经过Compute。完整可视化功能（包括导入/保存/导出）已迁回Trame；Control/Studio生产接口与MCP尚未实施。

原Dojo由ai4e-server按需拉起本机VIS子进程，并代理HTTP/WS；这是历史宿主集成，不作为独立VIS新运维模型。浏览器适配保留受控路径前缀解析，不依赖Compute；同源前缀单元测试不代表生产代理或跨域接入已通过。本轮实施不部署其他仓库。

## 物理场默认行为和已知限制

来源修订、point/cell、拓扑和时间必须显式；不自动插值、对齐或重跑训练。配置兼容只在内存读取，不回写历史。服务重启后旧会话失效。Linux远程/阴影、Surface LIC、跨域与大文件网络条件须分别真实验证；本机历史结果不能外推生产。
