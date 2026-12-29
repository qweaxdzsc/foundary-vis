# 功能点逐项测试矩阵

## 判定口径

沿用implemented、partial、demo_only、unverified、not_implemented的证据区分；原Excel的80项覆盖原完整应用，不是本包当前范围。历史原表只作来源，见 [历史材料说明](../migration/history/README.md)。当前六模块只列现存能力与测试入口，不复制旧测试数为本次通过。

## 逐功能结论

| 范围 | 当前源码位置 | 测试入口 | 本次业务复验 |
| --- | --- | --- | --- |
| 上传与来源追加 | dataAssets、visPhysField/application | test_standalone_api、test_phys_sources | 未运行；纯文档修改 |
| 配置与来源修订 | visTaskManage、visIO | test_vis_asset_storage | 未运行；纯文档修改 |
| 对象、显示与交互 | visPhysField/scene、rendering、trameUI | test_phys_objects、test_phys_display_*、test_phys_interaction | 未运行；纯文档修改 |
| 过滤与沿线提取 | visEngine、visPhysField | test_phys_filters、test_phys_plot_over_line | 未运行；纯文档修改 |
| 会话、时间与视图 | visPhysField | test_phys_session、test_phys_timeline、test_phys_views | 未运行；纯文档修改 |
| 输出与读回 | visIO、visPhysField/producer | test_vis_exports | 未运行；纯文档修改 |
| React边界与Trame脚本 | frontend/src、trameUI/client | 现有架构脚本与Vitest | 分别记录，不代替画面验收 |
| 独立Control/Studio接入、表单迁回Trame、MCP | 已确认目标，尚未实施 | 实施时补契约和真实端到端 | not_implemented |

## 本轮运行结果

文档迁移检查及已实际执行脚本的结果见 [validation.json](../migration/validation.json)。此表不增加功能、不放宽原断言或门禁；当前文件导航见 `.context/`（已清空，当前直接查源码）。
