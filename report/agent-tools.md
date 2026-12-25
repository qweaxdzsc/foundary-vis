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

支持无状态 JSON 响应的 initialize、notifications/initialized、ping、tools/list 和 tools/call。每次请求使用现有登录态及匹配的 CSRF 请求头，通过 Control 核验任务权限。宿主从当前用户会话给可信 HTTP 客户端注入凭据，不把凭据传入模型上下文或工具参数。端点没有匿名模式或独立 OAuth 登录流程。编辑器中的“Agent 工具”直接调用同一端点，不调用语言模型。面板可选择快照、图表、标题与查询范围，批量指令通过高级 JSON 参数提交。修改参数后需要重新校验。与原来的“Agent 起草”相互独立。

| 工具 | 用法 |
| --- | --- |
| report.discover | 空对象返回修订、已加载作业、当前元素、可引用数据集以及预设要求。传 job 和 catalog 可列出作业目录中的可分析条目。offset 和 limit 同时用于画布和目录，默认每页 40 项。 |
| report.query | 传 data_ref，按作业和字段返回有效点数、缺失数、极值及位置、均值、末次有效值和有限样本。历史可选 metrics、step_range，按实际 Step 两端包含，保留重复点。默认 scope 为 view，沿用元素的 metrics、step_range、columnX、columnsY，查询原始快照请传 scope 为 snapshot。显式传入的筛选优先，实际条件见返回值 view。临时缩放和图例开关不影响统计。 |
| report.apply | 用 expected_revision、request_id 和 operations 编辑草稿。支持 chart.add、chart.update、element.move、element.remove。引用元素新建图或换源会继承上述数据筛选，传 null 重置 metrics、step_range 或 columnsY。单次最多 50 项，整批提交或全部失败。dry_run 为 true 时仅做结构与数据演算。 |
| report.inspect | 默认检查布局交叠、缺失的图表绑定以及字段、步号、单位和图表类型兼容性。传 render 为 true 时冻结当前修订并用离线 Chromium 返回首屏 JPEG、元素框和溢出检查。此检查不能判定科学结论或文字是否美观。 |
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
