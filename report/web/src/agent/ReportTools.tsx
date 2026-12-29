/** 在已登录的 Report 中查看真实 MCP 工具、试算变更并确认写回。 */
import { useState } from 'react'
import { Alert, Button, Input, Modal, Select, Spin } from 'antd'
import { Blocks } from 'lucide-react'
import type { ExportOperation, ReportApi } from '../api/client'
import { identity, type Element } from '../api/types'
import { Thumbnail } from '../elements/echarts/Thumbnail'
import { charts, type Preset } from '../elements/echarts/options'

type Proposal = { operations: { title: string; preset: Preset; layout: { w: number } }[] }
type Args = Record<string, unknown>
type ChartFields = { data_ref?: string; title?: string; preset?: string }
type FormArgs = ChartFields & {
  job?: string
  scope?: string
  format?: string
  operation_id?: string
  export_id?: string
  operations?: (ChartFields & { op: string; set?: ChartFields })[]
}
type Result = { content: { type: string; text?: string; data?: string }[]; isError: boolean }
type Info = {
  revision: number
  element_count: number
  elements: { id: string; title: string; type: string }[]
  datasets: { ref: string; view: { step_range?: number[]; metrics?: string[] } }[]
  charts: typeof charts
}
const pretty = (o: unknown) => JSON.stringify(o, null, 2)
const labels: Record<string, string> = {
  'report.discover': '发现',
  'report.query': '查询',
  'report.apply': '编辑',
  'report.inspect': '检查',
  'report.export': '导出',
}

/** 复用现有同源会话，不把任何鉴权头拼进可复制的工具调用。 */
export function ReportTools({
  api,
  id,
  selected,
  revision,
  ready,
  onApply,
}: {
  api: ReportApi
  id: string
  selected?: Element
  revision: number
  ready: boolean
  onApply: (rev: number, element: string) => Promise<void>
}) {
  const [visible, open] = useState(false),
    [busy, loading] = useState(false),
    [err, error] = useState('')
  const [info, setInfo] = useState<Info>(),
    [names, setNames] = useState<string[]>([]),
    [tool, setTool] = useState('report.discover')
  const [draft, setDraft] = useState(''),
    [response, setResponse] = useState(''),
    [validated, setValidated] = useState(''),
    [suggestion, setSuggestion] = useState<Proposal>(),
    [file, setFile] = useState<ExportOperation>(),
    [img, setImg] = useState('')
  /** 表单与高级参数共用一份草稿。手工输入多操作时保留原始 JSON。 */
  let args: FormArgs | null
  try {
    const value = JSON.parse(draft)
    args = value && typeof value === 'object' && !Array.isArray(value) ? value : null
  } catch {
    args = null
  }
  const op = tool === 'report.apply' && args?.operations?.length === 1 ? args.operations[0] : undefined
  const query = tool === 'report.query' && args && !args.job && !args.operation_id
  const needsSource = query || op?.op === 'chart.add'
  const ref = query ? args?.data_ref : op?.data_ref
  const sourceView = info?.datasets.find((d) => d.ref === ref)?.view
  const valid = !!draft && validated === draft
  /** 每次改动均清除上一次试算与推荐。 */
  function edit(text: string) {
    setDraft(text)
    setValidated('')
    setResponse('')
    setImg('')
    setFile(undefined)
    setSuggestion(undefined)
    error('')
  }
  /** 表单与手动输入使用同一份工具参数。 */
  function adjust(patch: Args) {
    if (!op) return edit(pretty({ ...args, ...patch }))
    const next = op.op === 'chart.add' ? { ...op, ...patch } : { ...op, set: { ...op.set, ...patch } }
    edit(pretty({ ...args, request_id: identity(), operations: [next] }))
  }
  const path = 'reports/' + encodeURIComponent(id) + '/mcp'
  /** 传输错误、协议错误和业务错误都显示给用户。 */
  async function rpc<T>(method: string, params: Args = {}) {
    const v = await api.request<{ result: T; error?: { message: string } }>(path, 'POST', {
      jsonrpc: '2.0',
      id: identity(),
      method,
      params,
    })
    if (v.error) throw Error(v.error.message)
    return v.result
  }
  /** 读取第一段结构化文本及可选的浏览器检查图。 */
  async function call(name: string, args: Args) {
    const v = await rpc<Result>('tools/call', { name, arguments: args })
    const result = JSON.parse(v.content[0].text || '{}')
    if (v.isError) throw Error(result.message)
    setImg(v.content.find((c) => c.type === 'image')?.data ?? '')
    return result
  }
  /** 当前选中的图表优先，示例中使用本报告真实的数据引用。 */
  function choose(name: string, model = info, action = 'add') {
    if (!model) return
    const source = model.datasets.find((d) => d.ref === 'element:' + selected?.id)
    const preset = selected?.type === 'echarts' && selected.settings?.preset === 'area' ? 'line' : 'area'
    const cmd =
      action === 'update'
        ? { op: 'chart.update', id: selected?.id, set: { preset } }
        : { op: 'chart.add', preset, data_ref: source?.ref, layout: { place: 'append', w: 12, h: 10 } }
    const examples: Record<string, Args> = {
      'report.discover': {},
      'report.query': source ? { data_ref: source.ref, sample: 2, suggest: true } : { suggest: true },
      'report.apply': { expected_revision: model.revision, request_id: identity(), operations: [cmd] },
      'report.inspect': { render: true },
      'report.export': { expected_revision: model.revision, format: 'html', request_id: identity() },
    }
    setTool(name)
    edit(pretty(examples[name]))
    setResponse(
      name === 'report.discover'
        ? pretty({
            revision: model.revision,
            datasets: model.datasets,
            charts: model.charts,
            ...Object.fromEntries(Object.entries(model).filter(([k]) => !['revision', 'datasets', 'charts'].includes(k))),
          })
        : '',
    )
  }
  /** 首次打开即进行工具发现，失败时不显示旧报告的数据。 */
  async function start() {
    open(true)
    loading(true)
    error('')
    setInfo(undefined)
    setNames([])
    setResponse('')
    setImg('')
    setValidated('')
    try {
      const list = await rpc<{ tools: { name: string }[] }>('tools/list')
      const model = (await call('report.discover', { limit: 100 })) as Info
      for (let offset = 100; offset < model.element_count; offset += 100) {
        const page = (await call('report.discover', { offset, limit: 100 })) as Info
        if (page.revision !== model.revision) throw Error('报告已变化，请重新打开工具')
        model.datasets.push(...page.datasets)
        model.elements.push(...page.elements)
      }
      if (model.revision !== revision) throw Error('服务器修订已变化，请刷新报告后再操作')
      setInfo(model)
      setNames(list.tools.map((t) => t.name))
      choose('report.discover', model)
    } catch (e) {
      error((e as Error).message)
    } finally {
      loading(false)
    }
  }
  /** 修改必须先试算，在同一修订上确认后才写入。 */
  async function run(commit = false, exportId?: string) {
    if (busy || (commit && !valid)) return
    loading(true)
    error('')
    setValidated('')
    setResponse('')
    setImg('')
    setSuggestion(undefined)
    try {
      const args = exportId ? { export_id: exportId } : JSON.parse(draft)
      if (tool === 'report.apply') {
        if (!ready || args.expected_revision !== revision) throw Error('请先保存并检查报告修订')
        args.dry_run = !commit
      }
      const result = await call(tool, args)
      if (tool === 'report.query' && result.suggestion?.apply) setSuggestion(result.suggestion.apply)
      if (tool === 'report.export') setFile(result)
      setResponse(pretty(result))
      if (tool === 'report.apply') {
        if (commit) {
          setValidated('')
          await onApply(result.revision, result.added[0] ?? result.changed[0])
          open(false)
        } else setValidated(draft)
      }
    } catch (e) {
      error((e as Error).message)
    } finally {
      loading(false)
    }
  }
  return (
    <>
      <Button
        title="查看和调用当前报告的 MCP 工具"
        icon={<Blocks size={15} />}
        disabled={!ready}
        onClick={() => void start()}
      >
        Agent 工具
      </Button>
      <Modal
        open={visible}
        onCancel={() => open(false)}
        mask={{ closable: !busy }}
        closable={!busy}
        keyboard={!busy}
        width={870}
        title={'Agent 工具调试 · MCP　/　修订 ' + revision}
        footer={null}
      >
        <Spin spinning={busy}>
          <div className="report-agent-tools" inert={busy}>
            <div className="row">
              {names.map((n) => (
                <Button key={n} type={tool === n ? 'primary' : 'default'} onClick={() => choose(n)}>
                  {labels[n]}
                </Button>
              ))}
            </div>
            {info && (
              <div className="row">
                <strong>{tool}</strong>
                <span>
                  {Object.keys(info.charts).length} 种图表 · {info.datasets.length} 个可引用元素
                </span>
                {tool === 'report.apply' && (
                  <>
                    <Button size="small" onClick={() => choose(tool)}>
                      新增图表
                    </Button>
                    <Button
                      size="small"
                      disabled={selected?.type !== 'echarts'}
                      onClick={() => choose(tool, info, 'update')}
                    >
                      修改选中图表
                    </Button>
                  </>
                )}
              </div>
            )}
            {err && <Alert type="error" message={err} />}
            {info && (
              <div className="tool-columns">
                <div className="tool-form">
                  {needsSource && (
                    <>
                      <strong>数据来源</strong>
                      <Select
                        aria-label="工具数据来源"
                        value={typeof ref === 'string' ? ref : undefined}
                        placeholder="请选择快照"
                        options={info.datasets.map((d, index) => {
                          const el = info.elements.find((e) => 'element:' + e.id === d.ref)
                          return {
                            value: d.ref,
                            label:
                              index +
                              1 +
                              '. ' +
                              (el?.title || el?.type) +
                              (Array.isArray(d.view.step_range) ? ' · ' + d.view.step_range.join('–') + ' 步' : ''),
                          }
                        })}
                        onChange={(data_ref) => adjust({ data_ref })}
                      />
                      {!ref && (
                        <small>
                          {info.datasets.length
                            ? '请明确选择要引用的图表或表格。'
                            : '请先在「数据分析」添加图表，或用高级参数固化作业数据。'}
                        </small>
                      )}
                      {sourceView && (
                        <small>
                          来源筛选 · {Array.isArray(sourceView.metrics) ? sourceView.metrics.join('、') : '全部指标'} ·{' '}
                          {Array.isArray(sourceView.step_range) ? sourceView.step_range.join('–') : '全部步数'}
                        </small>
                      )}
                    </>
                  )}
                  {query && (
                    <Select
                      aria-label="查询范围"
                      value={args?.scope ?? 'view'}
                      options={[
                        { value: 'view', label: '沿用图表筛选' },
                        { value: 'snapshot', label: '查询完整快照' },
                      ]}
                      onChange={(scope) => adjust({ scope })}
                    />
                  )}
                  {(op?.op === 'chart.add' || op?.op === 'chart.update') && (
                    <>
                      <strong>图表类型与标题</strong>
                      <Select
                        aria-label="工具图表类型"
                        value={op.preset ?? op.set?.preset}
                        options={Object.entries(info.charts).map(([value, spec]) => ({ value, label: spec.label }))}
                        onChange={(preset) => adjust({ preset })}
                      />
                      <Input
                        aria-label="工具图表标题"
                        value={op.title ?? op.set?.title ?? ''}
                        placeholder={op.op === 'chart.add' ? '默认使用图表类型名称' : '保留原标题'}
                        onChange={(e) => adjust({ title: e.target.value || undefined })}
                      />
                    </>
                  )}
                  {tool === 'report.export' && args && !args.export_id && (
                    <Select
                      aria-label="导出类型"
                      value={args.format}
                      options={['html', 'pdf', 'docx', 'pptx', 'zip'].map((value) => ({
                        value,
                        label: value.toUpperCase(),
                      }))}
                      onChange={(format) => adjust({ format, request_id: identity() })}
                    />
                  )}
                  {suggestion && (
                    <div className="tool-suggestion">
                      <strong>实验分析排版建议</strong>
                      <div className="tool-layout">
                        {suggestion.operations.map((o) => (
                          <div key={o.preset} style={{ gridColumn: 'span ' + o.layout.w }}>
                            <Thumbnail kind={o.preset} />
                            {o.title}
                          </div>
                        ))}
                      </div>
                      <Button
                        block
                        onClick={() => {
                          setTool('report.apply')
                          edit(pretty(suggestion))
                        }}
                      >
                        采用方案并查看变更
                      </Button>
                    </div>
                  )}
                  {tool === 'report.apply' && Array.isArray(args?.operations) && args.operations.length > 1 && (
                    <div>
                      <strong>批量变更 · {args.operations.length} 项</strong>
                      <ol>
                        {args.operations.map((item, i) => (
                          <li key={i}>{String(item?.title || item?.op || '未知操作')}</li>
                        ))}
                      </ol>
                    </div>
                  )}
                  <details key={tool}>
                    <summary>高级参数 · JSON</summary>
                    <Input.TextArea
                      aria-label="工具调用参数"
                      spellCheck={false}
                      rows={14}
                      value={draft}
                      disabled={busy}
                      onChange={(e) => edit(e.target.value)}
                    />
                  </details>
                  <div className="row">
                    <Button onClick={() => void run()} disabled={busy || !args || (needsSource && !ref)}>
                      {tool === 'report.apply' ? '校验变更' : tool === 'report.export' ? '执行导出请求' : '运行工具'}
                    </Button>
                    {tool === 'report.export' &&
                      file &&
                      (file.status === 'succeeded' ? (
                        <Button type="primary" href={api.downloadUrl(id, file.id)}>
                          下载 {file.format.toUpperCase()}
                        </Button>
                      ) : (
                        <Button onClick={() => void run(false, file.id)}>查询进度</Button>
                      ))}
                    {tool === 'report.apply' && (
                      <Button disabled={!valid || busy} type="primary" onClick={() => void run(true)}>
                        应用到草稿
                      </Button>
                    )}
                  </div>
                </div>
                <div>
                  <strong>服务响应</strong>
                  <div className="tool-reply">
                    {img && <img alt="离线报告渲染检查" src={'data:image/jpeg;base64,' + img} />}
                    <pre>{response || '等待调用'}</pre>
                  </div>
                </div>
              </div>
            )}
            <small>使用当前任务权限。编辑先校验再写入，导出会创建实际文件。此面板直接调用工具，不调用模型。</small>
          </div>
        </Spin>
      </Modal>
    </>
  )
}
