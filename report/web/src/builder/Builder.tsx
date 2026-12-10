/** 报告搭建页编排作业、逻辑素材、固化操作、网格及修订保存。 */
import { useEffect, useMemo, useRef, useState, type DragEvent } from 'react'
import { Alert, Button, Dropdown, Empty, Input, InputNumber, Modal, Select, Space, Spin, Switch, Tabs, Tooltip, message } from 'antd'
import { ArrowLeft, Undo2, Redo2, Eye, Download, Plus, MoreHorizontal } from 'lucide-react'
import type { Layout as GridItems } from 'react-grid-layout'
import { ReportApi, type Catalog, type CatalogItem, type Operation } from '../api/client'
import { sendHost, type ComparisonHandoff } from '../host/protocol'
import { identity, type Document, type Element, type Job, type SourceRef, type Tile } from '../api/types'
import { elementDefinition, elementDefinitions } from '../elements/registry'
import { onlineSource, type ReaderSource } from '../reader/ElementView'
import { DraftingPanel } from '../agent/DraftingPanel'
import { TemplatesPanel } from '../templates/TemplatesPanel'
import { ExportPanel } from '../reader/ExportPanel'
import { MetricDirections } from './inspector/MetricDirections'
import { JobLoader } from './jobs/JobLoader'
import { ComparePicker } from './jobs/ComparePicker'
import { MaterialBrowser, wildcardMatch } from './browser/MaterialBrowser'
import { useEditor } from './state/editor'
import { Canvas } from './canvas/Canvas'
import { insertElement } from './canvas/layout'
import { beginOperation, finishOperation, pendingOperations, sourceIdentity } from './state/science'

/** 对比仅组合既有单作业快照，不产生第二种上游取数方式。 */
function snapshotKind(type: string): string { return ({ 'curve-overlay': 'metric-curve', 'parameter-diff': 'parameters', 'workflow-diff': 'workflow-canvas', 'change-list': 'workflow-canvas', 'yaml-diff': 'yaml', 'metric-comparison': 'key-metrics' } as Record<string, string>)[type] ?? type }

/** 常见内置元素选择明确来源；不能把空白来源解释成任意文件访问。 */
function defaultSource(type: string): SourceRef { return { attempt: 'latest', kind: type === 'environment' ? 'environment' : ['workflow-canvas', 'parameters', 'yaml'].includes(type) ? 'compilation' : 'run' } }

/** 生成比较元素的固定身份和显示设置，批量模板也先完整形成一条命令。 */
function comparisonElement(type: string, jobs: Job[], sources: SourceRef[], settings: Record<string, unknown> = {}, handoff?: string): Element {
  const definition = elementDefinition(type)!, id = identity('el')
  return { id, type, version: 1, jobs: jobs.map(job => job.key), sources: sources.length ? sources : [defaultSource(snapshotKind(type))], snapshots: {}, layout: { x: 0, y: 0, w: definition.w, h: definition.h }, settings: { ...settings, ...(handoff ? { handoff_request_id: handoff } : {}), title: definition.name, job_labels: Object.fromEntries(jobs.map(job => [job.key, job.display_name || job.run_id || job.version_id])), job_colors: Object.fromEntries(jobs.map(job => [job.key, job.color])), only_diff: settings.only_diff ?? true, reference: settings.reference ?? 'base' } }
}

/** 整个页面维持同一编辑器身份，首次创建只更新URL而不重新加载。 */
export function Builder({ api, initialId, onBack, onIdentity, breadcrumb, onDirty, comparisonHandoff }: { api: ReportApi; initialId: string; onBack: () => void; onIdentity: (id: string) => void; breadcrumb: string; onDirty?: (dirty: boolean) => void; comparisonHandoff?: ComparisonHandoff }) {
  const editor = useEditor(api, initialId, onIdentity), [toast, holder] = message.useMessage()
  const [selected, setSelected] = useState<string | null>(null), [loader, setLoader] = useState(false), [browser, setBrowser] = useState<string | null>(null), [preview, setPreview] = useState(false), [exporting, setExporting] = useState(false), [uploading, setUploading] = useState(false), [templates, setTemplates] = useState(false), [drafting, setDrafting] = useState(false), [search, setSearch] = useState(''), [comparison, setComparison] = useState<string | null>(null), [scope, setScope] = useState('job')
  const [catalogs, setCatalogs] = useState<Record<string, Catalog>>({}), [operations, setOperations] = useState<Record<string, Operation>>({}), [catalogRevision, setCatalogRevision] = useState(0)
  const comparisonTemplate = useRef(false)
  const replacement = useRef<string | null>(null), uploadTarget = useRef<string | null>(null)
  const uploadInput = useRef<HTMLInputElement>(null), uploadKind = useRef<'image' | 'video'>('image')
  const live = useRef(editor); live.current = editor
  const doc = editor.document, current = doc.jobs.find(job => job.key === doc.current_job), chosen = doc.elements.find(element => element.id === selected)
  const source = useMemo<ReaderSource>(() => editor.id ? onlineSource(api, editor.id) : { load: async () => { throw new Error('请先保存报告') }, file: () => '' }, [api, editor.id])
  useEffect(() => { onDirty?.(editor.dirty) }, [editor.dirty])
  useEffect(() => () => onDirty?.(false), [])
  const editable = editor.canEdit && !preview
  const CustomSettings = chosen ? elementDefinition(chosen.type)?.Settings : undefined
  /** 所有错误展示在操作发起处，不能静默生成空元素。 */
  const fail = (error: unknown) => { void toast.error(error instanceof Error ? error.message : '操作失败') }
  /** 用最新文档修改元素，避免后台固化完成覆盖期间的其他编辑。 */
  const patchElement = (id: string, patch: Partial<Element>, history = true) => { live.current.update(document => ({ ...document, elements: document.elements.map(item => item.id === id ? { ...item, ...patch } : item) }), history) }

  useEffect(() => {
    if (!current) { setCatalogs({}); return }
    const controller = new AbortController(); setCatalogs({})
    for (const group of ['overview', 'metrics', 'images', 'artifacts', 'visualizations']) void api.catalog(current, group, controller.signal, catalogRevision > 0).then(value => { if (!controller.signal.aborted) setCatalogs(previous => ({ ...previous, [group]: value })) }, error => { if (!controller.signal.aborted) setCatalogs(previous => ({ ...previous, [group]: { state: 'unavailable', items: [], reason: error.message } })) })
    return () => controller.abort()
  }, [api, current?.key, catalogRevision])

  useEffect(() => {
    if (!editor.id) return
    let stopped = false, timer: number
    /** 固化轮询只更新匹配操作的元素；撤销或移除后不复活它。 */
    const poll = async () => {
      const latest = live.current, pending = latest.document.elements.flatMap(element => Object.entries(pendingOperations(element)).map(([job, operationId]) => ({ elementId: element.id, job, operationId })))
      for (const { elementId, job, operationId } of pending) {
        try {
          const operation = await api.operation(latest.id!, operationId)
          if (stopped) return
          setOperations(previous => ({ ...previous, [operationId]: operation }))
          if (operation.status === 'succeeded' && operation.snapshot_id || operation.status === 'canceled') {
            live.current.update(document => ({ ...document, elements: document.elements.map(item => item.id === elementId ? finishOperation(item, job, operationId, operation.snapshot_id ?? undefined) : item) }), false)
          }
        } catch (error) { if (!stopped) setOperations(previous => ({ ...previous, [operationId]: { id: operationId, status: 'failed', snapshot_id: null, progress: {}, error_code: error instanceof Error ? error.message : '读取状态失败' } })) }
      }
      if (!stopped) timer = window.setTimeout(() => void poll(), 1500)
    }
    void poll()
    return () => { stopped = true; window.clearTimeout(timer) }
  }, [api, editor.id])

  /** 先保存报告身份，再申请固化；旧快照在刷新完成前保持有效。 */
  const collect = async (elementId: string, job: Job, kind: string, sources: SourceRef[], history = false) => {
    const reportId = await live.current.persist()
    const operation = await api.snapshot(reportId, job, kind, sources, identity())
    live.current.update(document => ({ ...document, elements: document.elements.map(item => item.id === elementId ? beginOperation(item, job.key, operation.id) : item) }), history)
    setOperations(previous => ({ ...previous, [operation.id]: operation }))
  }
  /** 点击和拖放共用一个新增用例，成功素材才能显示科学内容。 */
  const add = (type: string, sources: SourceRef[] = [], label?: string, target?: string, after = false, history = true) => {
    const definition = elementDefinition(type)
    if (!definition) return
    if (type.startsWith('upload-')) { uploadKind.current = type === 'upload-video' ? 'video' : 'image'; if (uploadInput.current) { uploadInput.current.accept = uploadKind.current + '/*'; uploadInput.current.click() }; return }
    if (definition.jobMin && !current) { setLoader(true); return }
    if (definition.scope === 'compare') { setComparison(type); return }
    const id = identity('el'), job = current
    const element: Element = { id, type, version: 1, jobs: job && definition.scope === 'job' ? [job.key] : [], sources: sources.length ? sources : definition.scope === 'job' ? [defaultSource(type)] : [], snapshots: {}, layout: { x: 0, y: 0, w: definition.w, h: definition.h }, settings: { ...definition.initialSettings, title: label || definition.name, ...(['heading', 'text', 'conclusion', 'cover'].includes(type) ? { content: { type: 'doc', content: [{ type: type === 'heading' ? 'heading' : 'paragraph', ...(type === 'heading' ? { attrs: { level: 2 } } : {}), content: [{ type: 'text', text: type === 'heading' ? '章节标题' : type === 'conclusion' ? '填写你的科学结论与局限' : type === 'cover' ? live.current.name : '在此输入正文' }] }] } } : {}) } }
    const latest = live.current
    latest.change({ ...latest.document, elements: insertElement(latest.document.elements, element, target, after) }, undefined, history); setSelected(id)
    if (job && definition.scope === 'job') void collect(id, job, type, element.sources ?? []).catch(fail)
  }
  /** 对比作为一条画布命令加入，各作业独立固化并保持用户指定顺序。 */
  const addComparison = async (type: string, jobs: Job[], sources: SourceRef[], settings: Record<string, unknown> = {}, handoff?: string, history = true) => {
    const element = comparisonElement(type, jobs, sources, settings, handoff), id = element.id, kind = snapshotKind(type)
    live.current.update(document => ({ ...document, jobs: [...document.jobs, ...jobs.filter(job => !document.jobs.some(item => item.key === job.key))], current_job: document.current_job ?? jobs[0]?.key ?? null, elements: insertElement(document.elements, element) }), history); setSelected(id)
    await Promise.all(jobs.map(job => collect(id, job, kind, element.sources ?? [])))
  }
  const appliedHandoffs = useRef(new Set<string>())
  useEffect(() => {
    const handoff = comparisonHandoff
    if (!handoff || editor.loading || appliedHandoffs.current.has(handoff.request_id)) return
    appliedHandoffs.current.add(handoff.request_id)
    /** 持久化请求身份和全部操作后再回执，同一个宿主意图不重复加入。 */
    const apply = async () => {
      const existing = live.current.document.elements.find(element => element.settings?.handoff_request_id === handoff.request_id)
      if (!existing) await addComparison(handoff.type, handoff.jobs, [], handoff.settings, handoff.request_id)
      else await Promise.all(handoff.jobs.filter(job => !existing.snapshots?.[job.key] && !pendingOperations(existing)[job.key]).map(job => collect(existing.id, job, snapshotKind(existing.type), existing.sources ?? [])))
      await live.current.flush(); sendHost('report:comparison-applied', { request_id: handoff.request_id })
    }
    void apply().catch(error => { appliedHandoffs.current.delete(handoff.request_id); fail(error) })
  }, [comparisonHandoff?.request_id, editor.loading])
  /** 素材逻辑条件可跨作业使用，文件身份和记录ID不会写入左侧。 */
  const importMaterials = (items: CatalogItem[], place: boolean, combine: boolean) => {
    if (combine && items.length > 8) { void toast.warning('一张曲线最多8项，请减少选择'); return }
    const latest = live.current
    if (replacement.current) {
      if (!current || items.length !== 1) { void toast.warning('请为当前作业选择一项替换素材'); return }
      const element = latest.document.elements.find(item => item.id === replacement.current), item = items[0]
      if (!element || element.type !== item.type) { void toast.warning('请选择与当前元素相同类型的素材'); return }
      replacement.current = null
      patchElement(element.id, { jobs: [current.key], sources: [item.source], snapshots: {}, settings: { ...element.settings, template_missing_source: false } })
      void collect(element.id, current, snapshotKind(element.type), [item.source]).catch(fail); return
    }
    const tiles: Tile[] = items.map(item => ({ id: identity('tile'), type: item.type, label: item.name, source: item.source, jobs: item.source.kind === 'visualization' && current ? [current.key] : [] }))
    latest.change({ ...latest.document, tiles: [...latest.document.tiles, ...tiles] })
    if (place) { if (combine) add('metric-curve', items.map(item => item.source), items.map(item => item.name).join(' / ')); else for (const item of items) add(item.type, [item.source], item.name) }
  }
  /** 中部仅合并同作业指标；上下部按实际落点插入整行。 */
  const drop = (event: DragEvent, targetId?: string, region?: 'before' | 'after' | 'middle') => {
    let payload: { type?: string; tile?: string }
    try { payload = JSON.parse(event.dataTransfer.getData('application/x-foundry-report')) } catch { return }
    const tile = live.current.document.tiles.find(item => item.id === payload.tile), target = live.current.document.elements.find(item => item.id === targetId)
    if (tile?.type === 'metric-curve' && target?.type === 'metric-curve' && region === 'middle' && target.jobs?.length === 1 && target.jobs[0] === current?.key) {
      if ((target.sources?.length ?? 0) >= 8) { void toast.warning('一张曲线最多8项'); return }
      const sources = [...(target.sources ?? []), tile.source]
      if (new Set(sources.map(source => sourceIdentity(source))).size !== sources.length) return
      patchElement(target.id, { sources }); void collect(target.id, current, target.type, sources).catch(fail); return
    }
    if (tile) add(tile.type, [tile.source], tile.label, targetId, region === 'after')
    else if (payload.type) add(payload.type, [], undefined, targetId, region === 'after')
  }
  /** 一次拖动只写一条历史，不把鼠标每帧写成正式修订。 */
  const layout = (items: GridItems) => {
    if (!editable) return
    const latest = live.current, elements = latest.document.elements.map(element => { const item = items.find(item => item.i === element.id); return item ? { ...element, layout: { x: item.x, y: item.y, w: item.w, h: item.h } } : element })
    if (JSON.stringify(elements) !== JSON.stringify(latest.document.elements)) latest.change({ ...latest.document, elements })
  }
  /** 模板只生成当前作业确实有目录的内容，没有数据不补造。 */
  const applyTemplate = async () => {
    if (!current) { setLoader(true); return }
    editor.update(document => document)
    add('heading', [], undefined, undefined, false, false); for (const type of ['key-metrics', ...(current.status === 'failed' ? ['steps'] : []), 'workflow-canvas', 'parameters', ...(current.status !== 'failed' ? ['steps'] : [])]) add(type, [], undefined, undefined, false, false)
    const metric = catalogs.metrics?.items[0], image = catalogs.artifacts?.items.find(item => item.type === 'image')
    if (metric) add(metric.type, [metric.source], metric.name, undefined, false, false)
    if (image) add(image.type, [image.source], image.name, undefined, false, false)
  }
  /** 对比模板只加入完整事实；两作业专用差异不静默省略其他作业。 */
  const applyComparisonTemplate = async (jobs: Job[]) => {
    const catalogs = await Promise.all(jobs.map(job => api.catalog(job, 'metrics')))
    const metric = catalogs.every(catalog => catalog.state !== 'unavailable') ? catalogs[0].items.find(item => catalogs.slice(1).every(catalog => catalog.items.some(other => sourceIdentity(other.source) === sourceIdentity(item.source)))) : undefined
    const types = ['parameter-diff', 'metric-comparison', ...(jobs.length === 2 ? ['workflow-diff', 'change-list', 'yaml-diff'] : [])]
    const elements = types.map(type => comparisonElement(type, jobs, []))
    if (metric) elements.push(comparisonElement('curve-overlay', jobs, [metric.source]))
    const heading: Element = { id: identity('el'), type: 'heading', version: 1, jobs: [], sources: [], snapshots: {}, layout: { x: 0, y: 0, w: 12, h: 3 }, settings: { title: '多作业对比报告', content: { type: 'doc', content: [{ type: 'heading', attrs: { level: 2 }, content: [{ type: 'text', text: '多作业对比报告' }] }] } } }
    live.current.update(document => ({ ...document, elements: [heading, ...elements].reduce((items, element) => insertElement(items, element), document.elements) }))
    setSelected(elements.at(-1)?.id ?? heading.id)
    // 全部块已一次提交；用户中途撤销后，后续固化只查找原身份，不会再补回元素。
    for (const element of elements) await Promise.all(jobs.map(job => collect(element.id, job, snapshotKind(element.type), element.sources ?? [])))
  }
  /** 离开前处理未保存意图，空白新报告不创建记录。 */
  const back = () => { if (!editor.dirty) { onBack(); return }; Modal.confirm({ title: '保存当前报告后返回？', okText: '保存并返回', cancelText: '继续编辑', onOk: async () => { await editor.flush(); onBack() } }) }
  const currentOperations = chosen ? Object.entries(pendingOperations(chosen)).map(([job, id]) => ({ job, operation: operations[id] })).filter(item => item.operation) : []
  /** 整份刷新沿用每个元素固定的逻辑来源，不切换到当前作业。 */
  const refreshAll = async () => {
    editor.update(document => document)
    for (const element of live.current.document.elements) for (const key of element.jobs ?? []) {
      const job = live.current.document.jobs.find(item => item.key === key)
      if (job && element.sources?.length) await collect(element.id, job, snapshotKind(element.type), element.sources, false)
    }
  }
  const definitions = elementDefinitions().filter(item => item.scope === scope && (!search || wildcardMatch(search, item.name)))
  useEffect(() => { if (!editor.loading && !editor.canEdit) setPreview(true) }, [editor.loading, editor.canEdit])
  if (editor.loading) return <Spin fullscreen description="读取报告"/>
  return <section className={'report-builder' + (preview ? ' report-preview' : '')}>{holder}<input type="file" ref={uploadInput} style={{ display: 'none' }} onChange={async event => {
      const file = event.currentTarget.files?.[0]; event.currentTarget.value = ''; if (!file) return
      setUploading(true)
      try { const report = await live.current.flush(), result = await api.upload(report.id, file, uploadKind.current), latest = live.current, id = identity('el'); const target = uploadTarget.current; uploadTarget.current = null
        if (target && latest.document.elements.some(element => element.id === target)) { latest.update(document => ({ ...document, elements: document.elements.map(element => element.id === target ? { ...element, snapshots: { upload: result.snapshot_id }, settings: { ...element.settings, template_missing_source: false } } : element) })); setSelected(target) }
        else { latest.change({ ...latest.document, elements: insertElement(latest.document.elements, { id, version: 1, type: uploadKind.current === 'image' ? 'upload-image' : 'upload-video', jobs: [], sources: [], snapshots: { upload: result.snapshot_id }, layout: { x: 0, y: 0, w: 6, h: 9 }, settings: { title: file.name } }) }); setSelected(id) } } catch (error) { fail(error) } finally { setUploading(false) }
    }}/>{uploading && <Spin fullscreen description="正在上传并探测媒体内容"/>}
    <header className="report-builder-header"><Button type="text" aria-label="返回报告中心" icon={<ArrowLeft size={18}/>} onClick={back}/><span className="report-breadcrumb">{breadcrumb}{current ? ` / ${current.version_name || current.version_id}` : ''}</span>{current && <Select aria-label="当前数据来源作业" value={current.key} options={doc.jobs.map(job => ({ value: job.key, label: job.display_name || job.run_id }))} onChange={value => editor.change({ ...doc, current_job: value })}/>}<Input aria-label="报告名称" value={editor.name} readOnly={!editable} maxLength={200} onChange={event => editor.change(doc, event.target.value)}/><span className={'report-save-state ' + editor.status}>{({ clean: '尚未修改', dirty: '待保存', saving: '保存中…', saved: '已保存', error: '保存失败', conflict: '保存冲突' })[editor.status]}</span><Space>{editable && <><Button aria-label="撤销" disabled={!editor.canUndo} icon={<Undo2 size={16}/>} onClick={editor.undo}/><Button aria-label="重做" disabled={!editor.canRedo} icon={<Redo2 size={16}/>} onClick={editor.redo}/></>}<>{editable && <><Button onClick={() => void refreshAll().catch(fail)}>刷新全部数据</Button><Button onClick={() => setTemplates(true)}>团队模板</Button><Button disabled={!doc.elements.some(element => Object.keys(element.snapshots ?? {}).length)} onClick={() => setDrafting(true)}>Agent起草</Button></>}</><Button icon={<Eye size={16}/>} onClick={() => setPreview(value => !value)}>{preview ? '返回编辑' : '预览'}</Button><Button icon={<Download size={16}/>} onClick={() => setExporting(true)}>导出</Button></Space></header>
    {editor.error && <Alert type="error" title={editor.error} action={<Space>{editor.status === 'conflict' ? <><Button onClick={() => void editor.reload().catch(fail)}>载入最新版</Button><Button onClick={() => void editor.saveCopy().catch(fail)}>另存副本</Button></> : <Button onClick={() => void editor.persist().catch(fail)}>重试保存</Button>}</Space>}/>}
    <div className="report-builder-body">{!preview && <aside className="report-left"><div className="report-loaded-jobs"><header><strong>作业 <small>{doc.jobs.length}</small></strong><Button size="small" disabled={!editable} icon={<Plus size={14}/>} onClick={() => setLoader(true)}>加载作业</Button></header><div role="listbox" aria-label="已加载作业" className="report-job-list" onKeyDown={event => { if (!['ArrowDown', 'ArrowUp'].includes(event.key) || !doc.jobs.length) return; event.preventDefault(); const index = doc.jobs.findIndex(job => job.key === doc.current_job), next = (index + (event.key === 'ArrowDown' ? 1 : -1) + doc.jobs.length) % doc.jobs.length; editor.change({ ...doc, current_job: doc.jobs[next].key }) }}>{doc.jobs.map(job => <div key={job.key} className={'report-loaded-job' + (job.key === doc.current_job ? ' active' : '')} role="option" aria-selected={job.key === doc.current_job} tabIndex={0} onClick={() => editor.change({ ...doc, current_job: job.key })}><i style={{ background: job.color }}/><div><small>{job.version_name || job.version_id} · {job.status}</small><strong>{job.display_name || job.run_id}</strong><small>{job.created_at ? new Date(job.created_at).toLocaleString() : ''}</small></div><Dropdown menu={{ items: [{ key: 'rename', label: '设置显示名' }, { key: 'remove', label: '从列表移除', danger: true }], onClick: ({ key, domEvent }) => { domEvent.stopPropagation(); if (key === 'remove') editor.change({ ...doc, jobs: doc.jobs.filter(item => item.key !== job.key), current_job: doc.current_job === job.key ? doc.jobs.find(item => item.key !== job.key)?.key ?? null : doc.current_job }); else { let name = job.display_name ?? ''; Modal.confirm({ title: '设置作业显示名', content: <Input defaultValue={name} maxLength={200} onChange={event => { name = event.target.value }}/>, onOk: () => live.current.change({ ...live.current.document, jobs: live.current.document.jobs.map(item => item.key === job.key ? { ...item, display_name: name } : item) }) }) } } }}><Button size="small" type="text" aria-label="作业操作" icon={<MoreHorizontal size={16}/>} onClick={event => event.stopPropagation()}/></Dropdown></div>)}{!doc.jobs.length && <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="先加载作业，再选择内容"/>}</div></div>
      <div className="report-element-library"><Input allowClear placeholder="搜索元素" value={search} onChange={event => setSearch(event.target.value)}/><Tabs activeKey={scope} onChange={setScope} items={[{ key: 'job', label: '单个作业' }, { key: 'compare', label: '多作业对比' }, { key: 'common', label: '文字与版面' }]}/>{definitions.filter(item => item.source === 'overview' || item.scope !== 'job').map(item => <button key={item.type} className="report-library-item" disabled={!editable || doc.jobs.length < item.jobMin} draggable={editable} onDragStart={event => event.dataTransfer.setData('application/x-foundry-report', JSON.stringify({ type: item.type }))} onClick={() => add(item.type)}>{item.name}<Plus size={14}/></button>)}{scope === 'job' && <><Button block disabled={!current} onClick={() => setCatalogRevision(value => value + 1)}>刷新素材目录</Button><h4>过程监控</h4><Button block disabled={!current} onClick={() => setBrowser('metrics')}>选择指标曲线</Button><Button block disabled={!current} onClick={() => setBrowser('images')}>选择监控图像</Button><h4>可视化结果</h4><Button block disabled={!current} onClick={() => setBrowser('visualizations')}>选择已保存的可视化</Button><Button block disabled={!current} onClick={() => setBrowser('artifacts')}>选择作业产物</Button></>}{doc.tiles.filter(tile => !search || wildcardMatch(search, tile.label ?? '')).map(tile => { const group = tile.source.kind === 'metric' ? 'metrics' : tile.source.kind === 'monitor-image' ? 'images' : tile.source.kind === 'visualization' ? 'visualizations' : 'artifacts', available = current && (!tile.jobs?.length || tile.jobs.includes(current.key)) && catalogs[group]?.items.some(item => sourceIdentity(item.source, false) === sourceIdentity(tile.source, false)); return <Tooltip key={tile.id} title={!available ? '这个作业没有此素材，或目录仍在加载' : tile.label}><button className="report-library-item report-tile" disabled={!available || !editable} draggable={Boolean(available && editable)} onDragStart={event => event.dataTransfer.setData('application/x-foundry-report', JSON.stringify({ tile: tile.id }))} onClick={() => add(tile.type, [tile.source], tile.label)}>{tile.label}<small>{tile.type}</small></button></Tooltip> })}</div>
    </aside>}
    <main className="report-canvas-scroll">{!doc.elements.length && !preview && <div className="report-start"><h2>从本次科学工作开始</h2><p>加载作业，把运行事实、图表和结论整理成报告。</p><Space><Button type="primary" onClick={() => setLoader(true)}>加载作业</Button><Button disabled={!current} onClick={() => void applyTemplate()}>训练报告模板</Button><Button disabled={doc.jobs.length < 2} onClick={() => { comparisonTemplate.current = true; setComparison('metric-comparison') }}>对比报告模板</Button></Space></div>}<Canvas elements={doc.elements} source={source} selected={selected} editable={editable} onSelect={setSelected} onLayout={layout} onRemove={id => editor.change({ ...doc, elements: doc.elements.filter(item => item.id !== id) })} onSettings={(id, settings) => patchElement(id, { settings })} onDrop={drop}/></main>
    {!preview && <aside className="report-settings">{chosen ? <><h3>元素设置</h3><label>标题<Input value={String(chosen.settings?.title ?? '')} onChange={event => patchElement(chosen.id, { settings: { ...chosen.settings, title: event.target.value } })}/></label><label>宽度（列）<InputNumber min={1} max={12} value={chosen.layout?.w} onChange={value => { if (value) patchElement(chosen.id, { layout: { ...chosen.layout!, w: value, x: Math.min(chosen.layout?.x ?? 0, 12 - value) } }) }}/></label><label>高度（行）<InputNumber min={2} max={200} value={chosen.layout?.h} onChange={value => { if (value) patchElement(chosen.id, { layout: { ...chosen.layout!, h: value } }) }}/></label>{CustomSettings && <CustomSettings element={chosen} onChange={settings => patchElement(chosen.id, { settings })}/>} {chosen.jobs?.length === 1 && <label>数据来源<Select value={chosen.jobs[0]} options={doc.jobs.map(job => ({ value: job.key, label: job.display_name || job.run_id }))} onChange={key => { const job = doc.jobs.find(item => item.key === key)!; patchElement(chosen.id, { jobs: [key] }); void collect(chosen.id, job, chosen.type, chosen.sources ?? []).catch(fail) }}/></label>}{editable && ['upload-image', 'upload-video'].includes(chosen.type) && <Button onClick={() => { uploadTarget.current = chosen.id; uploadKind.current = chosen.type === 'upload-video' ? 'video' : 'image'; if (uploadInput.current) { uploadInput.current.accept = uploadKind.current + '/*'; uploadInput.current.click() } }}>替换上传素材</Button>}{editable && ['image', 'table', 'visualization', 'scene3d', 'video'].includes(chosen.type) && <Button disabled={!current} onClick={() => { replacement.current = chosen.id; setBrowser(chosen.type === 'visualization' || chosen.type === 'scene3d' ? 'visualizations' : 'artifacts') }}>重新选择素材</Button>}{elementDefinition(chosen.type)?.scope === 'compare' && <><label>对比作业<Select mode="multiple" maxCount={elementDefinition(chosen.type)?.jobMax ?? 5} value={chosen.jobs ?? []} options={doc.jobs.map(job => ({ value: job.key, label: job.display_name || job.run_id || job.version_id }))} onChange={keys => { if (keys.length < 2) return; const old = chosen.jobs ?? []; patchElement(chosen.id, { jobs: keys, snapshots: Object.fromEntries(Object.entries(chosen.snapshots ?? {}).filter(([key]) => keys.includes(key))) }); for (const key of keys.filter(key => !old.includes(key))) { const job = doc.jobs.find(job => job.key === key)!; void collect(chosen.id, job, snapshotKind(chosen.type), chosen.sources ?? []).catch(fail) } }}/></label><label>基准作业<Select value={chosen.jobs?.[0]} options={(chosen.jobs ?? []).map(key => ({ value: key, label: doc.jobs.find(job => job.key === key)?.display_name || doc.jobs.find(job => job.key === key)?.run_id || key }))} onChange={key => patchElement(chosen.id, { jobs: [key, ...(chosen.jobs ?? []).filter(value => value !== key)] })}/></label>{chosen.type === 'parameter-diff' && <label>比较参照<Select value={String(chosen.settings?.reference ?? 'base')} options={[{ value: 'base', label: '首个基准' }, { value: 'parent', label: '前一个作业' }]} onChange={reference => patchElement(chosen.id, { settings: { ...chosen.settings, reference } })}/></label>}</>}{elementDefinition(chosen.type)?.scope === 'compare' && <label>只看差异<Switch checked={chosen.settings?.only_diff !== false} onChange={value => patchElement(chosen.id, { settings: { ...chosen.settings, only_diff: value } })}/></label>}{chosen.type === 'metric-comparison' && <MetricDirections element={chosen} source={source} onChange={settings => patchElement(chosen.id, { settings })}/>} {['metric-curve', 'curve-overlay'].includes(chosen.type) && <><label>平滑<InputNumber min={0} max={.99} step={.05} value={Number(chosen.settings?.smooth ?? 0)} onChange={value => patchElement(chosen.id, { settings: { ...chosen.settings, smooth: value ?? 0 } })}/></label><label>对数纵轴<Switch checked={chosen.settings?.y === 'log'} onChange={value => patchElement(chosen.id, { settings: { ...chosen.settings, y: value ? 'log' : 'linear', range: chosen.settings?.range ? { ...(chosen.settings.range as Record<string, unknown>), y: undefined } : undefined } })}/></label></>}{Boolean(chosen.sources?.length) && <Button onClick={() => { for (const key of chosen.jobs ?? []) { const job = doc.jobs.find(item => item.key === key); if (job) void collect(chosen.id, job, snapshotKind(chosen.type), chosen.sources ?? [], true).catch(fail) } }}>刷新科学数据</Button>}{currentOperations.map(({ job, operation: currentOperation }) => <Alert key={currentOperation.id} type={['failed', 'needs_login', 'interrupted', 'canceled'].includes(currentOperation.status) ? 'warning' : 'info'} title={(doc.jobs.find(item => item.key === job)?.display_name || job) + ' · ' + ({ queued: '排队中', running: '正在固化', needs_login: '登录已过期，请重新登录后续取', succeeded: '固化完成', failed: '固化失败', interrupted: '操作被中断，可以续取', canceled: '已取消' }[currentOperation.status])} description={<Space wrap><span>{Object.entries(currentOperation.progress).map(([key, value]) => `${key}: ${value}`).join(' · ')} {currentOperation.error_code}</span>{['failed', 'needs_login', 'interrupted'].includes(currentOperation.status) && <Button size="small" onClick={() => void api.operationAction(editor.id!, currentOperation.id, 'resume').catch(fail)}>续取</Button>}{!['queued', 'running', 'succeeded'].includes(currentOperation.status) && <Button size="small" onClick={() => editor.update(document => ({ ...document, elements: document.elements.map(item => item.id === chosen.id ? finishOperation(item, job, currentOperation.id) : item) }))}>结束此次固化</Button>}{['queued', 'running'].includes(currentOperation.status) && <Button size="small" onClick={() => void api.operationAction(editor.id!, currentOperation.id, 'cancel').catch(fail)}>取消</Button>}</Space>}/>)}</> : <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="选择画布元素以修改显示设置"/>}</aside>}
    </div><ComparePicker api={api} type={comparison} jobs={doc.jobs} onClose={() => { comparisonTemplate.current = false; setComparison(null) }} onAdd={(type, jobs, sources) => { const template = comparisonTemplate.current; comparisonTemplate.current = false; void (template ? applyComparisonTemplate(jobs) : addComparison(type, jobs, sources)).catch(fail) }}/><JobLoader api={api} open={loader} loaded={doc.jobs} onClose={() => setLoader(false)} onLoad={jobs => { const latest = live.current.document; editor.change({ ...latest, jobs: [...latest.jobs, ...jobs], current_job: latest.current_job ?? jobs[0]?.key ?? null }) }}/>{current && <MaterialBrowser api={api} job={current} source={browser} onClose={() => { replacement.current = null; setBrowser(null) }} onImport={importMaterials}/>}
  <TemplatesPanel api={api} open={templates} jobs={doc.jobs} flush={editor.flush} onClose={() => setTemplates(false)} onApply={document => {
      editor.change(document)
      for (const element of document.elements ?? []) {
        if (element.sources?.length) for (const key of element.jobs ?? []) { const selectedJob = document.jobs?.find(item => item.key === key); if (selectedJob) void collect(element.id, selectedJob, snapshotKind(element.type), element.sources).catch(fail) }
      }
    }}/><DraftingPanel api={api} open={drafting} document={doc} flush={editor.flush} onClose={() => setDrafting(false)} onAccept={elements => { const latest = live.current.document; editor.change({ ...latest, elements: [...latest.elements, ...elements] }) }}/>
    <ExportPanel api={api} open={exporting} canEdit={editor.canEdit} document={doc} flush={editor.flush} onClose={() => setExporting(false)}/>
  </section>
}
