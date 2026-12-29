# 独立VIS文件导航

现行源码已迁移到标准包；旧逐文件来源与摘要留在source-manifest.json及history中，不改写历史来源。.context保持为空，本页只列稳定入口。

```text
src/ai4e_viz/
  cli.py __main__.py             安装后的CLI及模块入口
  service/api.py runtime.py     公开HTTP/WS装配及可信上下文
  service/session_worker.py     同进程Trame/VTK装配与IPC
  trameUI/layout.py             完整布局
  trameUI/controller.py         既有对象/视图交互
  trameUI/file_actions.py       文件表单与异步结果
  trameUI/dialogs/              导入、配置、保存、打开、输出表单
  trameUI/client/               启动页、文件适配、交互脚本及样式
  modules/dataAssets/           来源与上传
  modules/visDatasets/          网格读取
  modules/visTaskManage/        配置、布局和参数声明
  modules/visPhysField/         公开场景、业务分析与会话监督
  modules/visIO/                固定修订和输出任务
  modules/visEngine/            纯VTK内核
  readers/ conversion/         底层读取与转换
  infrastructure/              进程/存储/网络技术原语
  resources/                   随包样例
tests/                         Python、Node与真实浏览器用例
deploy/README.md               独立部署边界
scripts/service.py             本实例启动/状态/停止
```

构建与测试配置见根pyproject.toml；安装见STANDALONE.md；职责见正式架构。逐文件定位使用rg，不生成索引。
