# XYZ、流线种子与采样控件

本轮用户授权的修改及本机8091更新已完成，未提交或推送。

前端调整 `ParameterEditor` / `Workbench` 的预览及唯一应用入口，后端 `WorkbenchSession` / `Scene` 统一生成候选几何、管理正式种子暂时让位和采样字段子集；XYZ随相机朝向的显示补偿分别覆盖服务端和本地显示副本，不引入第二份科学场景。契约新增线段预览kind和流线预览可选目标id。

定向后端104项、前端93项、正式Local/Remote页面16项与LIC方向轴6个检查点通过；类型、构建及契约一致。数据为40800点/36864六面体解析圆柱绕流场，未重跑全部历史功能，未验证193/Linux/Studio。

完整精简报告及最终截图：`/Users/zonghui/Documents/ChatGPT/AIforEngineer/outputs/dojo-vis-preview-controls-20261125/REPORT.md`。最终进程44707，独立安装`0.2.0-preview-controls-20261125-r2`，前端镜像`dojo-vis-react-web:preview-controls-20261125-r2`，实际8091脚本`index-B4CA763T.js`。原45份配置及24份资源逐文件哈希不变；候选服务、测试保存及冗余截图已清理，回退材料保留。
