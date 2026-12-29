# Dojo规范迁入独立VIS

> 2026-11-20更新：用户要求清空.context并重写AGENTS。当前以AGENTS和源码为导航，本文原有索引维护要求暂停适用；此前validation.json是清空前历史检查，不代表当前目录。新架构方案待确认，尚未迁移代码。

## 授权与范围

2026-11-20用户明确要求在dojo_vis迁入原AI4E_Dojo的Context、rules、AGENTS与VIS文档，保留格式和规范，将范围从整个Dojo收敛为VIS单包，并初始化Git。原Dojo保留不动；本次不实施业务拆分，不移动/复制数据，不改接口、依赖、服务、Compute、Control、Studio或GitOps。

## 来源与改写

- 根AGENTS继承阅读顺序、索引、四项修改验收、技术/依赖、结构与分层、正式Web冒烟章节，去掉模型、训练、recipe、Task和Dojo平台进度。
- MDC保留YAML头、适用范围和条目格式；通用澄清/错误/lessons原文保留，VIS前后端规则继承包内规范；根PRD、计划与内核规则按单包调整。发布纪律保持，但具体命令/目标换为独立VIS，不再绑定8000/5173或Dojo依赖组。
- Context保留模块与逐文件表格式，补齐公共基座、二级模块、实际API、测试与根目录索引；只为真实存在文件建立链接，不将旧注册表当现行模块数。
- 六模块PRD沿用原VIS的扁平模块文件例外、目录、Mermaid和1.1—1.6，保留科学交互与兼容约定；去掉已裁剪产品，区分当前React表单与未来Trame/Studio/Control目标。
- 原VIS相关架构、API、存储、测试及角色指南迁入并适配；不适用模块文稿和历史报告原文归档，避免丢失来源或伪装现行能力。
- 原Dojo其他包、训练/模型规范与无关资料不进入现行VIS；来源清单逐项记录保留、改写、合并和排除原因。

## 当前与目标

现有完整Trame/VTK服务和React外壳保持运行代码原样。用户已确认独立VIS仓库/运维、Studio JS适配与Control授权交接，不经过Compute；功能迁移、生产接入及MCP尚未实施。当前已有的历史代理兼容只作兼容记录。

现存 `.circleci/config.yml` 仍是原Dojo工作流，含已不存在的workspace路径与报告任务。本次不修改CI配置，也未将它验证为独立VIS可用；本地Git初始化不表示远端CI/CD已经接通。

## 验证

本次检查当前Markdown本地链接、PRD六节、MDC头/范围、索引覆盖、API与源码路由一致、运行源码未变、来源Dojo未变及Git忽略规则；按记录执行现有前端架构脚本。实际结果见 [validation.json](validation.json)。纯文档无Web消费行为变化，不发布、不重装、不启停服务，不借用历史业务测试数。

## Git与恢复

在dojo_vis初始化独立main仓库，排除环境、依赖、构建、缓存、运行与敏感配置。没有创建远端、push或发布；尚未创建提交。源码原有文件保持，文档改写前副本及摘要在本机 `/tmp/dojo-vis-docs-migration-20261120/`，原Dojo继续保留全部来源。该临时副本不进入仓库。

## 来源导航

- [逐项来源与摘要](source-manifest.json)
- [当前文件清单](file-inventory.md)
- [历史材料边界](history/README.md)
- [开发入口](../../AGENTS.md)
