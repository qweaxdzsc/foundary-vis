# 架构说明

唯一设计正文为 [architecture.md](architecture.md)，保留原VIS的模块优先、轻量DDD、纯内核和微领域原则，范围仅为独立六模块工作台。

直接从源码搜索定位文件，`.context/`保持为空。独立React工作台在frontend，Python六模块、统一业务接口和Trame/VTK渲染在server；迁移中的旧trameUI仅作行为对照。Studio宿主适配、Control生产交接与MCP尚未实施，Compute不是转发依赖。实施状态与正式入口验收分别记录。

根AGENTS是唯一开发入口，代码子目录不散放AGENTS。产品正文、接口清单、执行证据分别由PRD、API说明和测试/迁移记录维护。
