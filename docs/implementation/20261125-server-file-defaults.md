# 服务器文件浏览默认范围更新

已按用户确认更新本机正式入口 http://127.0.0.1:8091/workspace/ 。未修改193、Compute、Studio或GitOps。

## 实际行为

- 未传目录清单、也未设置环境默认：从服务器文件系统根浏览；本机为 `/`，仍受系统读权限及容器挂载约束。
- `AI4E_VIS_FILE_ROOT=/var/lib/ai4e/runs`：限制默认范围到该目录。根 `.env.example` 提供空值模板；shell需export，Docker需通过env_file注入。
- 可信 `POST /api/contexts` 的 `file_roots` 覆盖环境默认范围；创建新context，不改变已有context。省略该键继承默认，显式 `{}` 禁止浏览，null无效。控制凭据仍只在可信调用方，不交给浏览器。
- CLI `--file-root` 同样完整替代context清单。旧多目录 `AI4E_VIS_FILE_ROOTS` 继续有效，优先级低于单目录变量；其 `{}` 仍保留禁止浏览语义。
- 隐藏目录可以浏览；`/tmp`等合法软链接保持导航身份，限制范围内的越界链接仍会拒绝。原位打开不复制、不移动文件。

## 验证

55项相关后端测试、154项前端测试、类型/构建/契约检查通过。OpenAPI仅新增file_roots字段说明，渲染协议不变；现有请求和响应结构未增加必填字段。

[隔离页面5组](/Users/zonghui/Documents/ChatGPT/AIforEngineer/outputs/dojo-vis-file-roots-20261125/browser/report.json)覆盖未配置全盘、软链接、环境限制下的隐藏目录、可信覆盖及显式禁止。[正式8091页面4组](/Users/zonghui/Documents/ChatGPT/AIforEngineer/outputs/dojo-vis-file-roots-20261125/formal-browser/report.json)覆盖全盘实际导航/打开、隐藏目录/软链接、受限上下文和禁止访问。[文件及输出12步](/Users/zonghui/Documents/ChatGPT/AIforEngineer/outputs/dojo-vis-file-roots-20261125/file-suite/report.json)再次验证PVD、时间、Probe、PNG/CSV/动画/WebM、保存重开、上传及案例/复合块。均为真实UI操作，失败和异常不计通过；列表只读元数据另有后端断言。

## 采用与保留

后端独立安装 `/Users/zonghui/work/new_code_project/dojo_vis_data/releases/0.2.0-file-roots-20261125`，当前PID19445；前端镜像 `dojo-vis-react-web:file-roots-formal-20261125`。源码、wheel及独立安装103份文件一致，正式容器7份静态文件与当前构建字节一致，见[最终核验](/Users/zonghui/Documents/ChatGPT/AIforEngineer/outputs/dojo-vis-file-roots-20261125/final-verification.json)。共享.venv未重装。

原 `dojo_vis_data/context.json` 完整保留；新启动context只撤去旧的显式目录清单，其余内容保持，用于采用默认规则。45份已有配置及24份运行资源保持不变。旧安装、旧容器、私有启动材料与停机SQLite备份保留可回退。未提交、未推送。

上一轮r10的87项逐项验收报告原样保留。本轮是目录默认规则的后续变更，以上为本轮复测范围，不将旧r10的源码指纹冒充当前指纹。193、真实NAS/OSSFS2和生产宿主本轮未操作、未外推。
