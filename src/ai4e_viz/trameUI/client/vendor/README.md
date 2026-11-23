# 服务器文件浏览组件

JupyterLab `@jupyterlab/filebrowser` 4.6.6，官方只读widget随包交付。Contents适配调用VIS现有授权目录接口，不需要Jupyter服务，也不建立React业务工程。

源码和固定依赖在 `scripts/file-browser/`；运行wheel不需要npm，维护者重建用 `npm ci --ignore-scripts` 后 `node build.cjs`。构建脚本同时隔离CSS、收集传递依赖许可证、生成SHA256SUMS。THIRD_PARTY_LICENSES.json含实际bundle依赖许可。依赖内部使用React，由第三方widget负责，不改变Trame主体UI。

上游： https://github.com/jupyterlab/jupyterlab/tree/v4.6.6/packages/filebrowser
官方选择器支持面包屑、名称过滤、排序和键盘选择；根切换由本次授权清单提供。只读驱动禁用写入、下载、文档编辑和内核功能。
