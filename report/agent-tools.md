# Report 数据分析和 MCP 工具

在报告搭建页的“数据分析”中选择作业指标、已导入表格或已有快照。点击图表缩略图添加到画布，或拖至指定网格。选中图表后，右侧可以改名、更换快照、筛选指标、设置步号范围和显示样式。更换上游指标会发起新的取数操作。多作业换源在全部取数成功后一起生效，失败或取消时保留原图。工作流参数、网格场值、图片和视频目前没有通用的数值列映射。

编辑器与 Agent 共用 [图表目录](server/src/ai4e_report/modules/analysis/charts.json)、快照引用、十二列布局、草稿修订和导出阅读器。新增预设时同时检查缩略图、数据映射、校验与 SVG 渲染。仅修改目录不会自动实现新的绘图算法。构建前端时需要保留该 JSON 的相对路径。

## 实验分析

在「数据分析」选中历史指标，点击「实验分析 · 预览与对比」。如果当前作业恰好有一组工况相同的 train/loss 和 val/loss，可直接使用快速分析入口。选择 1–5 个作业并点击「取数并预览」。每个作业一次采集本组指标，已有画布快照可直接复用。关闭预览不会添图，已完成的采集仍由快照服务管理。同组加入只产生一条撤销记录。各图之后可以独立筛选或刷新。

- 趋势图和箱线图在所有有效值为正且最大值与最小值之比至少为 100 时默认使用对数轴。统计使用原始数值。箱线图每条系列至少需要 4 个有效点。
- 末段取所有系列有效步号的并集，按不同步号数量向上取四分之一，至少 2 步。若覆盖全程或任一系列在末段无有效点，则省略末段图。重复采样保留，缺失不补零。末值按快照顺序取最后一条有效记录。
- 三图且不超过三个系列时，趋势图全宽，末段与分布并排。更多系列使用全宽。多作业图例按顺序标为 A、B 等，来源行对照完整作业名称。切换对比作业前请检查步骤和工况一致。
- 右侧提供最后 10%、25%、50% 的快捷范围，按完整快照的所选指标计算。表格仅开放可数值化的列，文本和 JSON 文档不作为 CSV 表格使用。

## 接入范围

使用已存在报告的 Streamable HTTP 地址，保留部署网关前缀。

```text
POST /report/api/projects/{project}/tasks/{task}/reports/{report_id}/mcp
```

支持无状态 JSON 响应的 initialize、notifications/initialized、ping、tools/list 和 tools/call。默认每次请求使用现有登录态及匹配的 CSRF 请求头，通过 Control 核验任务权限。宿主从当前用户会话给可信 HTTP 客户端注入凭据，不把凭据传入模型上下文或工具参数。端点没有匿名模式或独立 OAuth 登录流程。编辑器中的“Agent 工具”直接调用同一端点，不调用语言模型。面板可选择快照、图表、标题与查询范围，批量指令通过高级 JSON 参数提交。修改参数后需要重新校验。与原来的“Agent 起草”相互独立。

| 工具 | 用法 |
| --- | --- |
| report.discover | 空对象返回修订、已加载作业、当前元素、可引用数据集以及预设要求。传 job 和 catalog 可列出作业目录中的可分析条目。offset 和 limit 同时用于画布和目录，默认每页 40 项。 |
| report.query | 传 data_ref，按作业和字段返回有效点数、缺失数、极值及位置、均值、末次有效值和有限样本。历史可选 metrics、step_range，按实际 Step 两端包含，保留重复点。默认 scope 为 view，沿用元素的 metrics、step_range、columnX、columnsY，查询原始快照请传 scope 为 snapshot。显式传入的筛选优先，实际条件见返回值 view。临时缩放和图例开关不影响统计。 |
| report.apply | 用 expected_revision、request_id 和 operations 编辑草稿。支持 chart.add、chart.update、element.add、element.update、element.clone、element.move、element.resize、element.remove。引用元素新建图或换源会继承上述数据筛选，传 null 重置 metrics、step_range 或 columnsY。单次最多 50 项，整批提交或全部失败。dry_run 为 true 时仅做结构与数据演算。 |
| report.inspect | 默认检查布局交叠、缺失的图表绑定以及字段、步号、单位和图表类型兼容性。传 render 为 true 时冻结当前修订并用离线 Chromium 返回首屏 JPEG、元素框和溢出检查。传 segment 或 element_id 启用分段与局部预览。此检查不能判定科学结论或文字是否美观。 |
| report.export | 传 expected_revision、request_id 和 format 创建任务。用 export_id 回查，成功后通过同源鉴权 GET 返回的 download 路径。支持 html、zip、pdf、docx、pptx。导出不会发布。 |

## Agent 生成排版建议

在 report.query 中对历史快照设置 suggest 为 true。可用 compare_refs 追加其他作业的引用，总计不超过五个作业。每个来源的指标、步骤、工况及顺序必须相同。以 data_ref 的视图为基准，对所有作业使用相同筛选。每条引用都在当前报告范围内解析。已重名的指标请使用 discover 的 fields.metrics.key 区分工况，早期未限定工况的同名 key 会命中同名组。

```json
{"data_ref":"element:baseline","compare_refs":["element:experiment"],"suggest":true,"sample":2}
```

取 suggestion.apply 作为 report.apply 的完整参数。先保留 dry_run 为 true 试算，再复核后改为 false 确认写入。建议不包含采样数组或任意代码。不可推荐时读取 suggestion.reason。建议采用确定性规则生成，未接入 Studio 模型。若加入的图过多，请在提交前调整 operations 和位置，重新试算。修改后不要复用已提交的 request_id。

## 示例

先查 report.discover，从 datasets 选择包含所需字段的 ref。报告只有作业时，可以用 job 指定已加载作业的 key，catalog 指定 metrics、artifacts 或 visualizations。将目录返回的 items 中 1–8 个指标 ID 或一项表格 ID 传给 report.query 的 items，带相同的 job、catalog 和唯一 request_id，随后用 operation_id 回查，成功后取得 data_ref。固化需要编辑权限。不可把图片和原始网格直接绑定为图表。表格使用从 0 起算的 columnX 和 columnsY 指定分类和数值列，文件必须能解析为列和行。

在已初始化的 MCP 客户端中，下面的示例以选定的双指标快照绘制后 50 步。请替换示例引用、请求 ID 和修订号。

```json
{
  "jsonrpc": "2.0",
  "id": 3,
  "method": "tools/call",
  "params": {
    "name": "report.apply",
    "arguments": {
      "request_id": "add-loss-001",
      "expected_revision": 11,
      "dry_run": true,
      "operations": [{
        "op": "chart.add",
        "data_ref": "element:el_example",
        "title": "训练与验证损失",
        "preset": "area",
        "metrics": ["train/loss", "val/loss"],
        "step_range": [151, 200],
        "y": "log",
        "layout": {"place": "append", "w": 12, "h": 10}
      }]
    }
  }
}
```

确认变更后将 dry_run 改为 false。成功后从 added 读取元素 ID，下一次编辑使用新的 request_id 和返回的 revision。移动到指定位置时使用 place 为 at，并给出 x、y、w、h。局部修改只传需要改变的字段，例如以下单项操作恢复全程并仅显示验证损失。

```json
{"op":"chart.update","id":"el_example","set":{"step_range":null,"metrics":["val/loss"]}}
```

网络重试请重放完全相同的参数。同一请求 ID 改变写入意图会返回 request_id_reused。其他人已保存时返回 revision_conflict，重新发现并审阅最新状态后再提交。外部客户端写入后，已打开的编辑器需重新载入，保留未保存的本地修改。输入契约错误使用 JSON-RPC -32602，业务错误在 result.isError 和 content 文本中返回，缺失登录或 CSRF 在 HTTP 层返回 401 或 403。

## 第一批增量操作

调用入口、任务范围和登录方式保持不变。下列为 `tools/call` 的 arguments。默认仍需网页会话。[第二批委托入口](../docs/report/batch2-integration.md)仅完成本地适配，需 Control 交付核验能力后再启用。

### 全篇检查

在右上角点击“报告检查”，切换桌面与窄屏、按段查看、点击对象查看局部，或选择“定位到画布”后调整。请在重新保存后再检查。调用 `report.inspect` 时可传以下参数。

```json
{"render":true,"segment":1,"width":1200,"expected_revision":12}
```

- 不指定新参数时沿用原结构检查或首屏预览。新模式的 width 为 480–1600 CSS 像素，默认 1200。segment 从 1 开始，每段最多 900 像素。传 element_id 时分段相对于该元素。单次一张 JPEG。整篇都会测量，切换分段需要重新请求。截图来自隔离阅读器，与打印分页、用户实际屏幕分开。
- text 结果含 revision、issues、boxes 及 capture。boxes 返回坐标、宽高、所在起始段、溢出和状态。capture 返回本次裁剪区域、段号、段数和视口宽度。状态包括 ready、render_pending、render_failed、empty_element。结构问题超过 100 条会设置 issues_truncated。局部图与错误均以元素 ID 关联。就绪与 DOM 边界检查不能发现所有像素级问题。
- 遇到 revision_conflict 需重新读取。invalid_segment 说明该段不存在。单个场景失败时保留其他元素状态。阅读器缺失、版本无法冻结或整体超时返回错误，不生成检查成功的假象。

### 原生元素

`report.discover` 的 element_types 来自[元素清单](server/src/ai4e_report/modules/analysis/elements.json)。前端测试逐项核对类型、尺寸与作业数。ECharts 新增仍用 chart.add，其余 27 类走 element.add。

```json
{
  "request_id":"example-edit-01",
  "expected_revision":12,
  "dry_run":true,
  "operations":[
    {"op":"element.add","type":"heading","text":"监控"},
    {"op":"element.add","type":"metric-curve","title":"训练损失","snapshots":{"jobA":"snp_example"}},
    {"op":"element.update","id":"existing_text","set":{"text":"重新核对后的结论"}},
    {"op":"element.clone","id":"existing_chart"},
    {"op":"element.move","id":"existing_heading","layout":{"place":"at","x":0,"y":12}},
    {"op":"element.resize","id":"existing_scene","w":6,"h":12}
  ]
}
```

以上标识需替换为实际报告的标识。元素移动省略宽高时保留原尺寸，缩放时保留左上角。正文 text 替换当前文本内容，按换行形成段落，不解析 HTML。未指定的设置保留。改标题使用 title，另支持 showTitle、showSource。科学内容使用同报告已完成的快照，绑定键为报告中的作业 key，引用值为 snapshot_id。上传媒体使用 upload 键。类型、版本、作业和多作业的来源条件必须匹配。已移除作业需重新加载才能建立新绑定。数据图表换源使用 chart.update。仍在固化的元素不能修改。

### 成组刷新

在编辑器“导出”菜单选择“成组刷新”，勾选资产后先检查更新。各作业单独采集，已有 VIS 节点按稳定 ID 解析。若采集失败、权限失效或候选数据不完整则保留原引用。确认后一次调用已有条件保存接口，更新成功后按修订重新读取，整组可以一次撤销。未确认的候选使用已有临时快照过期策略。原“刷新全部数据”仍允许各元素独立成功。成组刷新与 Agent 共用后台候选和条件提交。

编辑器回归脚本为 [batch1.py](tests/browser/batch1.py)。使用已构建 web/dist、原有 Python 环境和 Chromium，指定 PYTHONPATH 为报告 server/src 或隔离安装目录，可用 REPORT_CHROMIUM_EXECUTABLE 指定浏览器。脚本只在回环地址运行，使用临时数据库与受控的上游响应。


## 12 月 25 日增量接口

- `report.discover` 可传 `compact: true`，返回图表与元素编号列表。传 preset 可只取一个图表的要求。
- `report.apply` 可传 bind_jobs 数组追加至多五个作业。禁止用同一 key 改绑另一来源。首次新建报告可直接在 R06 传 document.jobs。
- `report.query` 单独传 refresh 对象，含 request_id、expected_revision、elements。最多选择 50 个元素。该操作申请新素材，要求编辑权限。返回 candidate、expires_at 和 changes。来源不全时保留整份草稿。
- `report.apply` 用 candidate、expected_revision 和新 request_id 确认。不得附带其他编辑。候选有效期 15 分钟，限定原主体、任务、报告与修订。可先 dry_run。过期或并发冲突后重新预览；响应丢失原样重试。
- `report.inspect` 开启 render 后可用 image_mode=none 只取结构结果，或 reference 获取短效 preview_id。使用 preview_id 和 expected_revision 再调 inspect 按权取 JPEG。进程内最多缓存 12 张，最长 120 秒，重启失效。默认 inline 兼容旧端。
- `report.export` 失败或中断后可用 retry_of 指向旧导出 ID，附原 expected_revision、原 format 和新的 request_id。读取原冻结内容，每个失败任务最多派生一次。导出和快照续做分开。


## Control 开发版委托适配

浏览器继续使用网页会话。工具端由 Control 发放短期报告委托，独立调用单份报告的 R18 tools/call。核验使用真实报告编号。新建用 R06 和 report=new，创建后换成目标报告委托。服务端拒绝混合凭据、跨报告和未登记动作。

| 请求 | 动作 | 返回或后续 |
| --- | --- | --- |
| report.discover、report.inspect | view | 分段总数同时出现在 segments 与 capture.segments |
| report.query 统计或查进度 | view | 返回数据引用或当前状态 |
| report.query 带 job 或 refresh | edit | 素材操作同时返回 id 与 operation_id，刷新成功返回 status=succeeded 和候选 |
| report.apply | edit | 提交时复核。返回 revision、added 和 changed，同号同意图重放 |
| report.export | export | 返回 id 与 export_id。状态可经 R16 按 view 查询，R17 下载要求 download |

普通固化和图表固化都可由 R19 查进度、R21 续做。路径使用 Report 快照操作号。新委托须与原操作号、工作区和用户一致。已成功的素材不重复生成。禁止将委托操作号、审计号和快照编号互换。

删除报告、正式发布、清空或整体替换原有元素等操作在可信人工确认就绪前拒绝。整稿提交与增量提交均检查，客户端自报确认无效。委托入口不提供未登记的初始化和工具列表方法。VIS 取材须使用独立受众凭据，禁止透传原始授权。
