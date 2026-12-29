/** 报告搭建页：对齐 Studio 的 48px 顶栏、336px 左侧栏、1056px 白色纸面画布与 280px 右侧设置。 */
import { useEffect, useMemo, useRef, useState, type DragEvent } from 'react'
import { Alert, App as AntApp, Breadcrumb, Button, Dropdown, Input, Modal, Space, Spin } from 'antd'
import {
  ArrowLeft, ChevronDown, Download, Eye, FileText, LayoutTemplate,
  ScanSearch, Pencil, Redo2, RefreshCw, Sparkles, Undo2,
} from 'lucide-react'
import type { Layout as GridItems } from 'react-grid-layout'
import { ReportApi, type Catalog, type CatalogItem, type Operation } from '../api/client'
import { sendHost, type ComparisonHandoff } from '../host/protocol'
import { identity, type Element, type Job, type Layout, type SourceRef, type Tile } from '../api/types'
import { elementDefinition } from '../elements/registry'
import { onlineSource, type ReaderSource } from '../reader/ElementView'
import { ReportTools } from '../agent/ReportTools'
import { DraftingPanel } from '../agent/DraftingPanel'
import { TemplatesPanel } from '../templates/TemplatesPanel'
import { ExportPanel } from '../reader/ExportPanel'
import { JobLoader } from './jobs/JobLoader'
import { MaterialBrowser, type BrowserDomain } from './browser/MaterialBrowser'
import { makeOption, readData } from '../elements/echarts/options'
import { ChartPicker, type Binding } from '../elements/echarts/ChartPicker'
import { Library } from './palette/Library'
import { Canvas, type DragPayload } from './canvas/Canvas'
import { Inspector } from './inspector/Inspector'
import { appendPosition, compactElements, insertAtLayout, insertElement } from './canvas/layout'
import { assetGroup, hasThumbnail, resolveAsset, isAsset } from './state/refresh'
import { GroupRefresh } from './GroupRefresh'
import { InspectionPanel } from './InspectionPanel'
import { snapshotKind } from './state/groupRefresh'
import { useEditor } from './state/editor'
import { beginMetricChange, beginOperation, finishOperation, importTiles, insertMaterial, pendingOperations, sourceIdentity } from './state/science'
import { formatJobTag, normalizeJobStatus, shortVersion } from '../theme/theme'

/** 常见内置元素选择明确来源；不能把空白来源解释成任意文件访问。 */
function defaultSource(type: string): SourceRef {
  return {
    attempt: 'latest',
    kind: type === 'environment' ? 'environment' : ['workflow-canvas', 'parameters', 'yaml'].includes(type) ? 'compilation' : 'run',
  }
}

/** 默认章节写入可编辑的正文，保留独立的章节标识供素材定位。 */
function defaultTextContent(type: string, reportName: string, label?: string) {
  const text =
    type === 'heading'
      ? label || '新标题'
      : type === 'conclusion'
        ? '在这里写结论。'
        : type === 'cover'
          ? reportName
          : '在这里写结论或说明。'
  return {
    type: 'doc',
    content: [
      {
        type: type === 'heading' ? 'heading' : 'paragraph',
        ...(type === 'heading' ? { attrs: { level: 2 } } : {}),
        content: [{ type: 'text', text }],
      },
    ],
  }
}

/** 对比元素默认设置，保留各作业固定标签与配色。 */
function buildComparisonElement(
  type: string,
  jobs: Job[],
  sources: SourceRef[],
  settings: Record<string, unknown> = {},
  handoff?: string,
  layout?: Required<Layout>,
): Element {
  const definition = elementDefinition(type)!
  const id = identity('el')
  return {
    id,
    type,
    version: 1,
    jobs: jobs.map(j => j.key),
    sources: sources.length ? sources : [defaultSource(snapshotKind(type))],
    snapshots: {},
    layout: layout ?? { x: 0, y: 0, w: definition.w, h: definition.h },
    settings: {
      showTitle: true,
      showSource: true,
      goal: 'down',
      only_diff: true,
      reference: 'base',
      ...(type === 'curve-overlay' ? { y: 'log', smooth: 0 } : {}),
      ...settings,
      ...(handoff ? { handoff_request_id: handoff } : {}),
      title: settings.title ?? definition.name,
      job_labels: Object.fromEntries(jobs.map(j => [j.key, formatJobTag(j)])),
      job_colors: Object.fromEntries(jobs.map(j => [j.key, j.color])),
    },
  }
}

/** 单项添加和批量导入共用元素默认值，构造阶段不触发保存或固化。 */
function buildElement(
  type: string,
  sources: SourceRef[],
  label: string | undefined,
  job: Job | undefined,
  reportName: string,
  explicitPos?: Required<Layout>,
  extraSettings: Record<string, unknown> = {},
): Element {
  const def = elementDefinition(type)!
  const id = identity('el')
  const firstKey = sources[0]?.key ?? ''
  const defaultLog = type === 'metric-curve' ? !/system|weight|lr$|seconds/i.test(firstKey) : undefined
  const isText = ['heading', 'text', 'conclusion', 'cover'].includes(type)
  return {
    id,
    type,
    version: 1,
    jobs: job && def.scope === 'job' ? [job.key] : [],
    sources: sources.length ? sources : def.scope === 'job' ? [defaultSource(type)] : [],
    snapshots: {},
    layout: explicitPos ?? { x: 0, y: 0, w: def.w, h: def.h },
    settings: {
      showTitle: true,
      showSource: true,
      ...(defaultLog !== undefined ? { y: defaultLog ? 'log' : 'linear', smooth: 0 } : {}),
      ...def.initialSettings,
      ...extraSettings,
      title: label || def.name,
      ...(isText ? { content: defaultTextContent(type, reportName, label) } : {}),
    },
  }
}

/** 默认正文按阅读顺序排版，标题直接使用报告名，导出时无需复制一份。 */
export function defaultLayout(job: Job, name: string): Element[] {
  return [
    buildElement('workflow-canvas', [], undefined, job, name, { x: 0, y: 0, w: 12, h: 10 }, { defaultHeight: 10 }),
    buildElement('parameters', [], undefined, job, name, { x: 0, y: 10, w: 6, h: 8 }, { defaultHeight: 8 }),
    buildElement('yaml', [], undefined, job, name, { x: 6, y: 10, w: 6, h: 8 }, { defaultHeight: 8 }),
    buildElement('heading', [], '监控', undefined, name, { x: 0, y: 18, w: 12, h: 2 }, { section: 'monitor' }),
    buildElement('heading', [], '结果', undefined, name, { x: 0, y: 20, w: 12, h: 2 }, { section: 'results' }),
  ]
}

/** 整个页面维持同一编辑器身份，首次创建只更新 URL 而不重新加载。 */
export function Builder({
  api,
  initialId,
  projectName,
  taskName,
  onBack,
  onIdentity,
  onDirty,
  comparisonHandoff,
}: {
  api: ReportApi
  initialId: string
  projectName: string
  taskName: string
  onBack: () => void
  onIdentity: (id: string) => void
  onDirty?: (dirty: boolean) => void
  comparisonHandoff?: ComparisonHandoff
}) {
  const editor = useEditor(api, initialId, onIdentity)
  const { message, modal } = AntApp.useApp()

  const [selected, setSelected] = useState<string | null>(null)
  const [loader, setLoader] = useState(false)
  const [browser, setBrowser] = useState<{ domain: BrowserDomain; single?: boolean } | null>(null)
  const [preview, setPreview] = useState(false)
  const [exportModal, setExportModal] = useState<{ open: boolean; format: string }>({ open: false, format: 'html' })
  const [uploading, setUploading] = useState(false)
  const [templates, setTemplates] = useState(false)
  const [drafting, setDrafting] = useState(false)
  const [scope, setScope] = useState<'job' | 'compare' | 'analysis' | 'common'>('job')
  const [busy, setBusy] = useState(false)
  const [namingJob, setNamingJob] = useState<{ key: string; value: string; placeholder: string } | null>(null)

  const [catalogs, setCatalogs] = useState<Record<string, Catalog>>({})
  const [operations, setOperations] = useState<Record<string, Operation>>({})
  const [refreshingTiles, setRefreshingTiles] = useState<Set<string>>(new Set())
  const [refreshingElements, setRefreshingElements] = useState<Set<string>>(new Set())
  const refreshLocks = useRef(new Set<string>())
  const catalogRequests = useRef(new Map<string, symbol>())

  const dragPayload = useRef<DragPayload | undefined>(undefined)
  const replacement = useRef<string | null>(null)
  const uploadTarget = useRef<string | null>(null)
  const uploadInput = useRef<HTMLInputElement>(null)
  const uploadKind = useRef<'image' | 'video'>('image')
  const live = useRef(editor)
  live.current = editor

  const doc = editor.document
  const current = doc.jobs.find(job => job.key === doc.current_job)
  const chosen = doc.elements.find(element => element.id === selected)
  const editable = editor.canEdit && !preview
  const [review, setReview] = useState<{kind: 'inspect'|'refresh'; revision: number; doc: typeof doc} | null>(null)
  const ready = !!editor.id && !editor.dirty && editor.status === 'saved' &&
    !doc.elements.some(el => Object.keys(pendingOperations(el)).length || el.settings?.metricChange)
  const stale = review && (!ready || editor.revision !== review.revision || review.doc !== doc)


  const source = useMemo<ReaderSource>(
    () =>
      editor.id
        ? onlineSource(api, editor.id)
        : {
            load: async () => {
              throw new Error('请先保存报告')
            },
            file: () => '',
          },
    [api, editor.id],
  )

  useEffect(() => {
    onDirty?.(editor.dirty)
  }, [editor.dirty])
  useEffect(() => () => onDirty?.(false), [])

  useEffect(() => {
    if (!editor.loading && !editor.canEdit) setPreview(true)
  }, [editor.loading, editor.canEdit])

  // 键盘 Delete / Backspace 删除选中元素（编辑文字或弹窗内时不触发）
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (!editable || !selected) return
      if (event.key !== 'Delete' && event.key !== 'Backspace') return
      const target = event.target as HTMLElement | null
      if (target?.closest('input, textarea, [contenteditable], [role="dialog"]')) return
      event.preventDefault()
      removeElement(selected)
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [editable, selected])

  const fail = (err: unknown) => {
    void message.error(err instanceof Error ? err.message : '操作失败')
  }

  const patchElement = (id: string, patch: Partial<Element>, history = true) => {
    live.current.update(
      document => ({
        ...document,
        elements: document.elements.map(item => (item.id === id ? { ...item, ...patch } : item)),
      }),
      history,
    )
  }

  const revealElement = (id: string) => {
    setSelected(id)
    window.setTimeout(() => {
      document.querySelector(`[data-item="${id}"]`)?.scrollIntoView({ behavior: 'smooth', block: 'center' })
    }, 80)
  }

  // 仅加载当前报告用到的目录。作业切换取消旧请求，属性面板选择时立即查询。
  const requestedGroups = [...new Set(doc.tiles.map(tile => assetGroup(tile.source)).filter(Boolean))].sort().join(',')
  const selectedGroup = scope === 'analysis' ? 'metrics' : chosen?.sources?.[0] && assetGroup(chosen.sources[0])
  useEffect(() => {
    setCatalogs({})
    catalogRequests.current.clear()
  }, [api, current?.key])
  useEffect(() => {
    if (!current || preview) return
    const controller = new AbortController()
    const pending = new Map<string, symbol>()
    const load = (group: string) => {
      if (!group || catalogRequests.current.has(group)) return
      const token = Symbol()
      pending.set(group, token)
      catalogRequests.current.set(group, token)
      const complete = (value: Catalog) => {
        if (controller.signal.aborted || catalogRequests.current.get(group) !== token) return
        pending.delete(group)
        setCatalogs(prev => ({ ...prev, [group]: value }))
      }
      void api.catalog(current, group, controller.signal).then(complete,
        err => complete({ state: 'unavailable', items: [], reason: err.message }))
    }
    if (selectedGroup === 'metrics' || selectedGroup === 'images') load(selectedGroup)
    const timer = window.setTimeout(() => requestedGroups.split(',').forEach(load), 1200)
    return () => {
      controller.abort()
      window.clearTimeout(timer)
      for (const [group, token] of pending) {
        if (catalogRequests.current.get(group) === token) catalogRequests.current.delete(group)
      }
    }
  }, [api, current?.key, requestedGroups, selectedGroup, preview])

  // 后台轮询进行中的固化操作
  useEffect(() => {
    if (!editor.id) return
    let stopped = false
    let timer: number
    const poll = async () => {
      const latest = live.current
      const pending = latest.document.elements.flatMap(element =>
        Object.entries(pendingOperations(element)).map(([job, operationId]) => ({ elementId: element.id, job, operationId })),
      )
      for (const { elementId, job, operationId } of pending) {
        try {
          const op = await api.operation(latest.id!, operationId)
          if (stopped) return
          setOperations(prev => ({ ...prev, [operationId]: op }))
          const item = live.current.document.elements.find(el => el.id === elementId)
          if (!item || pendingOperations(item)[job] !== operationId) continue
          if (item.settings?.metricChange) {
            if (!['succeeded', 'canceled', 'failed'].includes(op.status)) continue
            let sid = op.status === 'succeeded' && !op.progress?.missing_input ? op.snapshot_id ?? undefined : undefined
            const next = finishOperation(item, job, operationId, sid)
            if (sid && next.type === 'echarts' && !next.settings?.metricChange) {
              try {
                const snaps = await Promise.all(next.jobs!.map(key => source.load(next.snapshots![key])))
                makeOption(readData(snaps, next.settings!), next.settings!, '', '')
              } catch (e) {
                sid = undefined
                void message.warning('新数据无法绘图，已保留原图。' + (e as Error).message)
              }
              if (stopped || live.current.document.elements.find(el => el.id === elementId) !== item) continue
            } else if (!sid) void message.warning('换源未完成，已保留原图')
            live.current.update(d => ({ ...d, elements: d.elements.map(el =>
              el.id === elementId ? finishOperation(el, job, operationId, sid) : el) }), false)
            continue
          }
          const retained = item.snapshots?.[job]
          if ((op.status === 'succeeded' && op.snapshot_id) || op.status === 'canceled' || (op.status === 'failed' && retained)) {
            const missing = Boolean(op.progress?.missing_input)
            if (retained && (missing || op.status === 'failed')) {
              void message.warning('刷新未取得完整数据，已保留上次内容')
            } else if (retained && op.status === 'succeeded') {
              void message.success({ key: 'asset-refresh', content: String(item.settings?.title || '画布数据') + ' 已刷新' })
            }
            live.current.update(document => {
              const elements = document.elements.map(item =>
                item.id === elementId ? finishOperation(item, job, operationId, op.snapshot_id ?? undefined, missing) : item,
              )
              return { ...document, elements: missing && !retained ? compactElements(elements) : elements }
            }, false)
          }
        } catch (err) {
          if (!stopped) {
            setOperations(prev => ({
              ...prev,
              [operationId]: {
                id: operationId,
                status: 'failed',
                snapshot_id: null,
                progress: {},
                error_code: err instanceof Error ? err.message : '读取状态失败',
              },
            }))
          }
        }
      }
      if (!stopped) timer = window.setTimeout(() => void poll(), 1500)
    }
    void poll()
    return () => {
      stopped = true
      window.clearTimeout(timer)
    }
  }, [api, editor.id, source])

  const collect = async (elementId: string, job: Job, kind: string, sources: SourceRef[], history = false, original?: Element) => {
    const reportId = original ? (await live.current.flush()).id : await live.current.persist()
    const op = await api.snapshot(reportId, job, kind, sources, identity())
    // 目录或创建请求返回时，用户有可能已撤销、换源或删除元素。
    const active = live.current.document.elements.find(item => item.id === elementId)
    if (original && (!active || !active.jobs?.includes(job.key) || active.sources !== original.sources ||
      active.snapshots?.[job.key] !== original.snapshots?.[job.key] || live.current.id !== reportId)) return
    const next = original && original.sources !== sources ? sources : undefined
    live.current.update(
      document => ({
        ...document,
        elements: document.elements.map(item => (item.id === elementId ? beginOperation(item, job.key, op.id, next) : item)),
      }),
      history,
    )
    setOperations(prev => ({ ...prev, [op.id]: op }))
  }

  /** 按设计方案 5 节的绑定规则为对比元素选取默认作业（不弹中断弹窗）。 */
  const defaultCompareJobs = (type: string): Job[] => {
    const def = elementDefinition(type)
    const allJobs = live.current.document.jobs
    if (!def || allJobs.length < def.jobMin) return []
    if (def.jobMax === 2) {
      const first = allJobs[0]
      const second = current && current.key !== first.key ? current : allJobs[1]
      return [first, second]
    }
    return allJobs.slice(0, def.jobMax)
  }

  const addComparison = async (
    type: string,
    targetJobs: Job[],
    sources: SourceRef[],
    settings: Record<string, unknown> = {},
    handoff?: string,
    history = true,
    explicitPos?: Required<Layout>,
  ) => {
    let resolvedSources = sources
    if (type === 'curve-overlay' && !resolvedSources.length) {
      const cats = await Promise.all(targetJobs.map(j => api.catalog(j, 'metrics')))
      if (cats.some(c => c.state === 'unavailable')) {
        void message.warning('所选作业的指标目录暂不可用')
        return
      }
      const preferred =
        cats[0].items.find(
          it => it.name === 'val/loss' && cats.slice(1).every(c => c.items.some(o => sourceIdentity(o.source) === sourceIdentity(it.source))),
        ) ??
        cats[0].items.find(it => cats.slice(1).every(c => c.items.some(o => sourceIdentity(o.source) === sourceIdentity(it.source))))
      if (!preferred) {
        void message.warning('所选作业没有共同的指标，无法叠加曲线')
        return
      }
      resolvedSources = [preferred.source]
    }
    const element = buildComparisonElement(type, targetJobs, resolvedSources, settings, handoff, explicitPos)
    const kind = snapshotKind(type)
    live.current.update(
      document => ({
        ...document,
        jobs: [...document.jobs, ...targetJobs.filter(j => !document.jobs.some(ex => ex.key === j.key))],
        current_job: document.current_job ?? targetJobs[0]?.key ?? null,
        elements: explicitPos ? insertAtLayout(document.elements, element, explicitPos) : insertMaterial(document.elements, element),
      }),
      history,
    )
    revealElement(element.id)
    await Promise.all(targetJobs.map(j => collect(element.id, j, kind, element.sources ?? [])))
  }

  /** 预览已核对同组快照。整组占用完整新行，历史中只产生一次插入。 */
  const insertAnalysis = (origin: Element, views: Record<string, unknown>[], count: number) => {
    const previous = live.current.document.elements
    if (!editable || !views.length || previous.length + views.length > 1000) {
      void message.warning('请确认画布可编辑且有足够的元素名额')
      return false
    }
    const bottom = Math.max(0, ...previous.map(e => (e.layout?.y ?? 0) + (e.layout?.h ?? 0)))
    const additions = views.map((view, index) => {
      const half = count <= 3 && views.length === 3 && index > 0
      return {
        ...origin, id: identity('el'),
        settings: { ...origin.settings, ...view, showTitle: true, showSource: true, customTitle: true },
        layout: { x: half && index === 2 ? 6 : 0, y: bottom + (index ? 11 : 0) + (index === 2 && !half ? 10 : 0), w: half ? 6 : 12, h: index ? 10 : 11 },
      }
    })
    live.current.update(d => ({ ...d, elements: [...d.elements, ...additions] }))
    revealElement(additions[0].id)
    return true
  }

  /** 复用源元素的快照与作业身份，图形展示、标题和位置相互独立。 */
  const addChart = ({preset,title,sources,binding,existing}:Binding,pos?:Required<Layout>) => {
    if (!editable || (!current && !existing)) return
    const el=buildElement('echarts',sources,title,current,live.current.name,pos,{
      preset, binding, job_labels: existing?.settings?.job_labels,
      y: ['line', 'step', 'area', 'scatter'].includes(preset) && sources.every(s => s.key?.endsWith('/loss')) ? 'auto' : 'linear',
    })
    if(existing){
      el.sources=existing.sources??[]
      el.settings={...el.settings, columnX:existing.settings?.columnX, columnsY:existing.settings?.columnsY,
        metrics:existing.settings?.metrics, step_range:existing.settings?.step_range}
      el.jobs=existing.jobs
      el.snapshots={...existing.snapshots}
    }
    live.current.update(d=>({...d,elements:pos ? insertAtLayout(d.elements,el,pos):insertMaterial(d.elements,el)}))
    revealElement(el.id)
    if(!existing && current) void collect(el.id,current,snapshotKind(el.type,el),sources).catch(fail)
  }

  const addElement = (
    type: string,
    sources: SourceRef[] = [],
    label?: string,
    explicitPos?: Required<Layout>,
    history = true,
    extraSettings: Record<string, unknown> = {},
  ) => {
    const def = elementDefinition(type)
    if (!def) return
    if(type==='echarts') return
    if (type.startsWith('upload-')) {
      uploadKind.current = type === 'upload-video' ? 'video' : 'image'
      if (uploadInput.current) {
        uploadInput.current.accept = uploadKind.current + '/*'
        uploadInput.current.click()
      }
      return
    }
    if (def.scope === 'compare') {
      const targetJobs = defaultCompareJobs(type)
      if (targetJobs.length < def.jobMin) {
        void message.warning(`请先加载至少 ${def.jobMin} 个作业`)
        return
      }
      void addComparison(type, targetJobs, sources, extraSettings, undefined, history, explicitPos).catch(fail)
      return
    }
    if (def.jobMin && !current) {
      setLoader(true)
      return
    }
    const job = current
    const element = buildElement(type, sources, label, job, live.current.name, explicitPos, extraSettings)
    live.current.update(document => ({
      ...document,
      elements: explicitPos ? insertAtLayout(document.elements, element, explicitPos) : insertMaterial(document.elements, element),
    }), history)
    revealElement(element.id)
    if (job && def.scope === 'job') void collect(element.id, job, type, element.sources ?? []).catch(fail)
  }

  const addFromTile = (tile: Tile, explicitPos?: Required<Layout>) => {
    const tileSources = tile.sources?.length ? tile.sources : [tile.source]
    addElement(tile.type, tileSources, tile.label, explicitPos)
  }

  const removeElement = (id: string) => {
    const latest = live.current
    latest.change({ ...latest.document, elements: compactElements(latest.document.elements.filter(item => item.id !== id)) })
    setSelected(prev => (prev === id ? null : prev))
  }

  const duplicateElement = (element: Element) => {
    const latest = live.current
    const copy: Element = {
      ...structuredClone(element),
      id: identity('el'),
      layout: {
        x: element.layout?.x ?? 0,
        y: (element.layout?.y ?? 0) + (element.layout?.h ?? 8),
        w: element.layout?.w ?? 6,
        h: element.layout?.h ?? 8,
      },
    }
    const next = insertAtLayout(latest.document.elements, copy, copy.layout as Required<Layout>)
    latest.change({ ...latest.document, elements: next })
    revealElement(copy.id)
  }

  // 处理来自 Studio 版本对比页的“加入报告”交接
  const appliedHandoffs = useRef(new Set<string>())
  useEffect(() => {
    const handoff = comparisonHandoff
    if (!handoff || editor.loading || appliedHandoffs.current.has(handoff.request_id)) return
    appliedHandoffs.current.add(handoff.request_id)
    const apply = async () => {
      const existing = live.current.document.elements.find(el => el.settings?.handoff_request_id === handoff.request_id)
      if (!existing) await addComparison(handoff.type, handoff.jobs, [], handoff.settings, handoff.request_id)
      else {
        await Promise.all(
          handoff.jobs
            .filter(j => !existing.snapshots?.[j.key] && !pendingOperations(existing)[j.key])
            .map(j => collect(existing.id, j, snapshotKind(existing.type), existing.sources ?? [])),
        )
      }
      await live.current.flush()
      sendHost('report:comparison-applied', { request_id: handoff.request_id })
    }
    void apply().catch(err => {
      appliedHandoffs.current.delete(handoff.request_id)
      fail(err)
    })
  }, [comparisonHandoff?.request_id, editor.loading])

  /** 素材导入：支持多指标合成一张图（保存到左侧磁贴 + 可选直接排入报告末尾）。 */
  const importMaterials = (items: CatalogItem[], place: boolean, combine: boolean) => {
    const metrics = items.filter(it => it.type === 'metric-curve')
    const rest = items.filter(it => it.type !== 'metric-curve')
    if (combine && metrics.length > 8) {
      void message.warning('一张图最多 8 项')
      return
    }
    const latest = live.current

    // 弹窗每次都读取最新工作区，左侧磁贴同步本次选中的修订。
    const selectedAssets = items.filter(item => item.source.kind === 'geometry' || item.source.kind === 'visualization')
    if (selectedAssets.length) {
      setCatalogs(previous => {
        const catalog = previous.visualizations
        const ids = new Set(selectedAssets.map(item => item.id))
        const existing = (catalog?.items ?? []).filter(item => !ids.has(item.id))
        return { ...previous, visualizations: { ...catalog, state: 'ready', items: [...existing, ...selectedAssets] } }
      })
    }

    // 单项替换模式（从右侧属性面板“重新选择素材”触发）
    if (replacement.current) {
      if (!current || items.length !== 1) {
        void message.warning('请为当前作业选择一项替换素材')
        return
      }
      const element = latest.document.elements.find(item => item.id === replacement.current)
      const picked = items[0]
      if (!element) return
      replacement.current = null
      patchElement(element.id, {
        type: picked.type,
        jobs: [current.key],
        sources: [picked.source],
        snapshots: {},
        settings: { ...element.settings, title: element.settings?.customTitle ? element.settings.title : picked.name, template_missing_source: false },
      })
      void collect(element.id, current, snapshotKind(picked.type), [picked.source]).catch(fail)
      return
    }

    const newTiles: Tile[] = []
    if (combine && metrics.length > 1) {
      const title =
        metrics
          .slice(0, 2)
          .map(m => m.name)
          .join('、') + (metrics.length > 2 ? ` 等 ${metrics.length} 项` : '')
      newTiles.push({
        id: identity('tile'),
        type: 'metric-curve',
        label: title,
        source: metrics[0].source,
        sources: metrics.map(m => m.source),
        jobs: [],
      })
    } else {
      for (const m of metrics) {
        newTiles.push({
          id: identity('tile'),
          type: 'metric-curve',
          label: m.name,
          source: m.source,
          sources: [m.source],
          jobs: [],
        })
      }
    }
    for (const item of rest) {
      newTiles.push({
        id: identity('tile'),
        type: item.type,
        label: item.name,
        source: item.source,
        sources: [item.source],
        jobs: (item.source.kind === 'visualization' || item.source.kind === 'geometry') && current ? [current.key] : [],
      })
    }

    if (place && !current) {
      void message.warning('请先加载作业')
      return
    }
    if (place && newTiles.some(tile => elementDefinition(tile.type)?.scope !== 'job')) {
      void message.warning('所选素材中有不支持的元素类型')
      return
    }
    const additions = place ? newTiles.map(tile =>
      buildElement(tile.type, tile.sources?.length ? tile.sources : [tile.source], tile.label, current, latest.name),
    ) : []
    // 在首个快照请求之前一次写入整批素材，不能逐个重用渲染时的旧文档。
    latest.update(document => importTiles(document, newTiles, additions))
    if (!place) {
      void message.success(`已导入 ${newTiles.length} 项`)
      return
    }
    if (additions.length) revealElement(additions[additions.length - 1].id)
    for (const element of additions) {
      void collect(element.id, current!, element.type, element.sources ?? []).catch(fail)
    }
  }

  /** 所有候选操作创建成功后才登记换源，不清空有效图表。 */
  const changeMetrics = async (el: Element, sources: SourceRef[]) => {
    if (!editable || !sources.length || !el.jobs?.length || refreshLocks.current.has(el.id) || isRefreshing(el)) return
    const jobs = el.jobs.map(key => doc.jobs.find(job => job.key === key))
    if (jobs.some(job => !job)) throw Error('请先重新加载关联作业')
    refreshLocks.current.add(el.id)
    setRefreshingElements(previous => new Set(previous).add(el.id))
    try {
      const { id } = await live.current.flush()
      const ops = await Promise.all(jobs.map(job => api.snapshot(id, job!, 'metric-curve', sources, identity())))
      const active = live.current.document.elements.find(item => item.id === el.id)
      if (live.current.id !== id || active?.sources !== el.sources || active?.jobs !== el.jobs ||
          active?.snapshots !== el.snapshots) return
      const pending = Object.fromEntries(el.jobs.map((job, i) => [job, ops[i].id]))
      live.current.update(d => ({ ...d, elements: d.elements.map(item =>
        item.id === el.id ? beginMetricChange(item, sources, pending) : item) }))
      setOperations(previous => ({ ...previous, ...Object.fromEntries(ops.map(op => [op.id, op])) }))
    } finally {
      refreshLocks.current.delete(el.id)
      setRefreshingElements(previous => { const next = new Set(previous); next.delete(el.id); return next })
    }
  }

  /** 将左侧指标磁贴拖到已有曲线中部：并进同一张图。 */
  const mergeMetricOntoCurve = (targetId: string, tile: Tile) => {
    if (!current) return
    const target = live.current.document.elements.find(el => el.id === targetId)
    if (!target || !['metric-curve','echarts'].includes(target.type)) return
    const incoming = tile.sources?.length ? tile.sources : [tile.source]
    const existing = target.sources ?? []
    const combined = [...existing]
    for (const src of incoming) {
      if (!combined.some(ex => sourceIdentity(ex) === sourceIdentity(src))) combined.push(src)
    }
    if (combined.length > 8) {
      void message.warning('一张图最多 8 项')
      return
    }
    if (combined.length === existing.length) return
    void changeMetrics(target, combined).catch(fail)
    setSelected(target.id)
  }

  /** 网格拖放结束：只提交一条可撤销命令。 */
  const handleLayout = (items: GridItems) => {
    if (!editable) return
    const latest = live.current
    const updated = compactElements(
      latest.document.elements.map(el => {
        const pos = items.find(item => item.i === el.id)
        return pos ? { ...el, layout: { x: pos.x, y: pos.y, w: pos.w, h: pos.h } } : el
      }),
    )
    if (JSON.stringify(updated) !== JSON.stringify(latest.document.elements)) {
      latest.change({ ...latest.document, elements: updated })
    }
  }

  /** 训练报告模板（一键生成，与设计方案 4.3 节一致）。 */
  const applyTrainTemplate = async () => {
    const succeeded = doc.jobs.filter(j => normalizeJobStatus(j.status).kind === 'ok')
    const targetJob = current && succeeded.some(j => j.key === current.key) ? current : succeeded[0]
    if (!targetJob) {
      setLoader(true)
      return
    }
    live.current.update(d => ({ ...d, current_job: targetJob.key }), false)
    const [mCat, aCat] = await Promise.all([
      api.catalog(targetJob, 'metrics').catch(() => ({ state: 'unavailable', items: [] } as Catalog)),
      api.catalog(targetJob, 'artifacts').catch(() => ({ state: 'unavailable', items: [] } as Catalog)),
    ])
    const elements: Element[] = []
    const push = (el: Element) => {
      const pos = appendPosition(elements, el.layout?.w ?? 6, el.layout?.h ?? 8)
      elements.push({ ...el, layout: pos })
    }
    push({
      id: identity('el'),
      type: 'heading',
      version: 1,
      jobs: [],
      sources: [],
      snapshots: {},
      layout: { x: 0, y: 0, w: 12, h: 2 },
      settings: { title: live.current.name, content: { type: 'doc', content: [{ type: 'heading', attrs: { level: 2 }, content: [{ type: 'text', text: live.current.name }] }] } },
    })
    push({
      id: identity('el'),
      type: 'key-metrics',
      version: 1,
      jobs: [targetJob.key],
      sources: [defaultSource('key-metrics')],
      snapshots: {},
      layout: { x: 0, y: 2, w: 12, h: 3 },
      settings: { title: '关键指标', showTitle: false, showSource: false },
    })
    const firstImg = aCat.items.find(it => it.type === 'image')
    if (firstImg) {
      push({
        id: identity('el'),
        type: 'image',
        version: 1,
        jobs: [targetJob.key],
        sources: [firstImg.source],
        snapshots: {},
        layout: { x: 0, y: 5, w: 12, h: 8 },
        settings: { title: firstImg.name, showTitle: true, showSource: true },
      })
    }
    const lossMetrics = mCat.items.filter(it => it.name === 'train/loss' || it.name === 'val/loss')
    const stepMetric = mCat.items.find(it => it.name === 'train/loss_step')
    if (lossMetrics.length) {
      push({
        id: identity('el'),
        type: 'metric-curve',
        version: 1,
        jobs: [targetJob.key],
        sources: lossMetrics.map(m => m.source),
        snapshots: {},
        layout: { x: 0, y: 13, w: 6, h: 9 },
        settings: { title: lossMetrics.map(m => m.name).join('、'), y: 'log', smooth: 0, showTitle: true, showSource: true },
      })
    } else if (mCat.items[0]) {
      push({
        id: identity('el'),
        type: 'metric-curve',
        version: 1,
        jobs: [targetJob.key],
        sources: [mCat.items[0].source],
        snapshots: {},
        layout: { x: 0, y: 13, w: 6, h: 9 },
        settings: { title: mCat.items[0].name, y: 'log', smooth: 0, showTitle: true, showSource: true },
      })
    }
    if (stepMetric) {
      push({
        id: identity('el'),
        type: 'metric-curve',
        version: 1,
        jobs: [targetJob.key],
        sources: [stepMetric.source],
        snapshots: {},
        layout: { x: 6, y: 13, w: 6, h: 9 },
        settings: { title: stepMetric.name, y: 'log', smooth: 0, showTitle: true, showSource: true },
      })
    }
    for (const [t, w, h] of [
      ['workflow-canvas', 12, 14],
      ['steps', 6, 9],
      ['parameters', 6, 9],
    ] as const) {
      const def = elementDefinition(t)!
      push({
        id: identity('el'),
        type: t,
        version: 1,
        jobs: [targetJob.key],
        sources: [defaultSource(t)],
        snapshots: {},
        layout: { x: 0, y: 0, w, h },
        settings: { title: def.name, showTitle: true, showSource: true },
      })
    }
    live.current.update(d => ({ ...d, elements: compactElements([...d.elements, ...elements]) }))
    setScope('job')
    for (const el of elements) {
      if (el.jobs?.length && el.sources?.length) {
        void collect(el.id, targetJob, snapshotKind(el.type, el), el.sources).catch(fail)
      }
    }
  }

  /** 对比报告模板（直接用已加载的成功作业生成，不弹多余弹窗）。 */
  const applyCompareTemplate = async () => {
    const succeeded = doc.jobs.filter(j => normalizeJobStatus(j.status).kind === 'ok').slice(0, 5)
    if (succeeded.length < 2) {
      void message.warning('请先加载至少 2 个成功的作业')
      return
    }
    const cats = await Promise.all(succeeded.map(j => api.catalog(j, 'metrics').catch(() => ({ state: 'unavailable', items: [] } as Catalog))))
    const commonMetric = cats.every(c => c.state !== 'unavailable')
      ? cats[0].items.find(it => it.name === 'val/loss' && cats.slice(1).every(c => c.items.some(o => sourceIdentity(o.source) === sourceIdentity(it.source)))) ??
        cats[0].items.find(it => cats.slice(1).every(c => c.items.some(o => sourceIdentity(o.source) === sourceIdentity(it.source))))
      : undefined

    const pair = succeeded.slice(0, 2)
    const elements: Element[] = [
      {
        id: identity('el'),
        type: 'heading',
        version: 1,
        jobs: [],
        sources: [],
        snapshots: {},
        layout: { x: 0, y: 0, w: 12, h: 2 },
        settings: { title: live.current.name, content: { type: 'doc', content: [{ type: 'heading', attrs: { level: 2 }, content: [{ type: 'text', text: live.current.name }] }] } },
      },
      {
        id: identity('el'),
        type: 'conclusion',
        version: 1,
        jobs: [],
        sources: [],
        snapshots: {},
        layout: { x: 0, y: 2, w: 12, h: 3 },
        settings: { title: '结论', content: defaultTextContent('conclusion', live.current.name) },
      },
      buildComparisonElement('parameter-diff', succeeded, [], {}, undefined, { x: 0, y: 5, w: 12, h: 7 }),
      ...(commonMetric
        ? [buildComparisonElement('curve-overlay', succeeded, [commonMetric.source], {}, undefined, { x: 0, y: 12, w: 6, h: 10 })]
        : []),
      buildComparisonElement('metric-comparison', succeeded, [], {}, undefined, { x: commonMetric ? 6 : 0, y: 12, w: commonMetric ? 6 : 12, h: 10 }),
      buildComparisonElement('workflow-diff', pair, [], {}, undefined, { x: 0, y: 22, w: 12, h: 8 }),
      buildComparisonElement('yaml-diff', pair, [], {}, undefined, { x: 0, y: 30, w: 12, h: 10 }),
    ]

    live.current.update(d => ({ ...d, elements: compactElements([...d.elements, ...elements]) }))
    setScope('compare')
    for (const el of elements) {
      if (el.jobs?.length && el.sources?.length) {
        const elJobs = el.jobs.map(k => succeeded.find(j => j.key === k)).filter((j): j is Job => Boolean(j))
        void Promise.all(elJobs.map(j => collect(el.id, j, snapshotKind(el.type, el), el.sources ?? []))).catch(fail)
      }
    }
  }

  /** 左侧只更新选中的素材条件与预览，不修改已经放上画布的实例。 */
  const refreshTile = async (tile: Tile) => {
    const group = assetGroup(tile.source)
    if (!editable || !current || !group || refreshingTiles.has(tile.id)) return
    setRefreshingTiles(previous => new Set(previous).add(tile.id))
    try {
      const catalog = await api.catalog(current, group, undefined, true)
      const previous = tile.sources?.length ? tile.sources : [tile.source]
      const items = previous.map(src => resolveAsset(catalog, src, tile.type))
      const first = items[0]
      let thumbnail = first.thumbnail
      if (!thumbnail && hasThumbnail(first.source, tile.type, first.format)) {
        const preview = await api.preview(current, first.source) as { thumbnail?: string }
        if (!preview.thumbnail) throw new Error('未能刷新缩略图，已保留原预览')
        thumbnail = preview.thumbnail
      }
      if (live.current.document.current_job !== current.key || !live.current.document.tiles.includes(tile)) return
      // 弃用进入页面时尚未完成的请求。缩略图只用于本次预览，不写入报告草稿。
      catalogRequests.current.set(group, Symbol())
      setCatalogs(state => ({ ...state, [group]: thumbnail ? {
        ...catalog, items: catalog.items.map(item => item.id === first.id ? { ...first, thumbnail } : item),
      } : catalog }))
      const sources = items.map(item => item.source)
      const label = items.length === 1 ? first.name : tile.label
      if (label !== tile.label || sources.some((src, index) => sourceIdentity(src) !== sourceIdentity(previous[index]))) {
        const refreshed = { ...tile, label, source: sources[0], sources }
        live.current.update(document => ({ ...document, tiles: document.tiles.map(t => t === tile ? refreshed : t) }))
      }
      const value = items.length === 1 ? first.last_value : null
      void message.success(label + ' 已刷新' + (value != null ? ' · 最新值 ' + value : ''))
    } finally {
      setRefreshingTiles(previous => { const next = new Set(previous); next.delete(tile.id); return next })
    }
  }

  /** 在目录请求和后台取数两个阶段禁用同一按钮。失败后可以再次发起。 */
  const isRefreshing = (el: Element) => Boolean(el.settings?.metricChange) || refreshingElements.has(el.id) || Object.values(pendingOperations(el))
    .some(id => !operations[id] || ['queued', 'running'].includes(operations[id].status))

  /** 画布取元素自己绑定的作业。VIS 先解析最新修订，曲线与作业产物直接读取完整来源。 */
  const refreshElement = async (el: Element, history = true, catalogs = new Map<string, Promise<Catalog>>()) => {
    if (!editable || refreshLocks.current.has(el.id) || isRefreshing(el) || !el.sources?.length) return
    const jobs = (el.jobs ?? []).map(key => live.current.document.jobs.find(job => job.key === key)).filter((job): job is Job => !!job)
    if (!jobs.length || jobs.length !== el.jobs?.length) throw new Error('请先重新加载该元素关联的作业')
    refreshLocks.current.add(el.id)
    setRefreshingElements(previous => new Set(previous).add(el.id))
    try {
      let sources = el.sources
      if (assetGroup(sources[0]) === 'visualizations') {
        const job = jobs[0]
        if (!catalogs.has(job.key)) catalogs.set(job.key, api.catalog(job, 'visualizations', undefined, true))
        const catalog = await catalogs.get(job.key)!
        sources = sources.map(src => resolveAsset(catalog, src, snapshotKind(el.type,el)).source)
      }
      for (const job of jobs) {
        await collect(el.id, job, snapshotKind(el.type, el), sources, history, el)
        history = false
      }
    } finally {
      refreshLocks.current.delete(el.id)
      setRefreshingElements(previous => { const next = new Set(previous); next.delete(el.id); return next })
    }
  }

  /** 整份刷新按作业共用一份目录；一项已删除不应阻断其他元素。 */
  const refreshAll = async () => {
    editor.update(document => document)
    const catalogs = new Map<string, Promise<Catalog>>()
    let failed = 0
    for (const el of live.current.document.elements) {
      if (!el.jobs?.length || !el.sources?.length) continue
      try { await refreshElement(el, false, catalogs) } catch { failed++ }
    }
    if (failed) void message.warning(`${failed} 个元素未能发起刷新，已保留原内容`)
    else void message.success('已发起全部数据刷新')
  }

  const handleBack = () => {
    if (!editor.dirty) {
      onBack()
      return
    }
    modal.confirm({
      title: '保存当前报告后返回？',
      okText: '保存并返回',
      cancelText: '继续编辑',
      onOk: async () => {
        await editor.flush()
        onBack()
      },
    })
  }

  // 面包屑中的版本与作业下拉（仅显示已加载的作业）
  const loadedVersions = [...new Set(doc.jobs.map(j => shortVersion(j)))]
  const versionDropdown = current && (
    <Dropdown
      trigger={['click']}
      menu={{
        selectedKeys: [shortVersion(current)],
        items: loadedVersions.map(ver => ({ key: ver, label: ver })),
        onClick: ({ key }) => {
          const target = doc.jobs.find(j => shortVersion(j) === key)
          if (target) {
            editor.change({ ...doc, current_job: target.key })
            setScope('job')
          }
        },
      }}
    >
      <Button type="text" className="task-version-trigger" aria-label="版本" icon={<ChevronDown size={14} />} iconPlacement="end">
        <span>{shortVersion(current)}</span>
      </Button>
    </Dropdown>
  )

  const jobDropdown = current && (
    <Dropdown
      trigger={['click']}
      menu={{
        selectedKeys: [current.key],
        items: doc.jobs
          .filter(j => shortVersion(j) === shortVersion(current))
          .map(j => ({ key: j.key, label: j.display_name || j.run_id || j.key })),
        onClick: ({ key }) => {
          editor.change({ ...doc, current_job: key })
          setScope('job')
        },
      }}
    >
      <Button type="text" className="task-version-trigger" aria-label="作业" icon={<ChevronDown size={14} />} iconPlacement="end">
        <span>{current.display_name || current.run_id}</span>
      </Button>
    </Dropdown>
  )

  const saveLabel = ({
    clean: '已保存',
    dirty: '待保存',
    saving: '保存中…',
    saved: '已保存',
    error: '保存失败',
    conflict: '保存冲突',
  } as const)[editor.status]

  const exportMenu = {
    items: [
      { key: 'html', label: '离线 HTML', icon: <FileText size={14} /> },
      { key: 'pdf', label: 'PDF（静态排版）', icon: <FileText size={14} /> },
      { key: 'more', label: '更多导出与发布版本…', icon: <Download size={14} /> },
      ...(editable
        ? [
            { type: 'divider' as const },
            { key: 'group', label: '成组刷新…', disabled: !ready || !doc.elements.some(isAsset), icon: <RefreshCw size={14} /> },
            { key: 'refresh', label: '刷新全部数据', icon: <RefreshCw size={14} /> },
            { key: 'templates', label: '团队模板…', icon: <LayoutTemplate size={14} /> },
            {
              key: 'draft',
              label: 'Agent 起草…',
              icon: <Sparkles size={14} />,
              disabled: !doc.elements.some(el => Object.keys(el.snapshots ?? {}).length > 0),
            },
          ]
        : []),
    ],
    onClick: ({ key }: { key: string }) => {
      if (key === 'html') setExportModal({ open: true, format: 'html' })
      else if (key === 'pdf') setExportModal({ open: true, format: 'pdf' })
      else if (key === 'more') setExportModal({ open: true, format: 'zip' })
      else if (key === 'group') setReview({kind:'refresh',revision:editor.revision,doc})
      else if (key === 'refresh') void refreshAll().catch(fail)
      else if (key === 'templates') setTemplates(true)
      else if (key === 'draft') setDrafting(true)
    },
  }

  if (editor.loading) return <Spin fullscreen description="读取报告" />

  return (
    <section className="task-workspace">
      <input
        type="file"
        ref={uploadInput}
        style={{ display: 'none' }}
        onChange={async event => {
          const file = event.currentTarget.files?.[0]
          event.currentTarget.value = ''
          if (!file) return
          setUploading(true)
          try {
            const record = await live.current.flush()
            const result = await api.upload(record.id, file, uploadKind.current)
            const latest = live.current
            const id = identity('el')
            const target = uploadTarget.current
            uploadTarget.current = null
            if (target && latest.document.elements.some(el => el.id === target)) {
              latest.update(d => ({
                ...d,
                elements: d.elements.map(el =>
                  el.id === target ? { ...el, snapshots: { upload: result.snapshot_id }, settings: { ...el.settings, template_missing_source: false } } : el,
                ),
              }))
              setSelected(target)
            } else {
              latest.change({
                ...latest.document,
                elements: insertElement(latest.document.elements, {
                  id,
                  version: 1,
                  type: uploadKind.current === 'image' ? 'upload-image' : 'upload-video',
                  jobs: [],
                  sources: [],
                  snapshots: { upload: result.snapshot_id },
                  layout: { x: 0, y: 0, w: 6, h: 8 },
                  settings: { title: file.name, showTitle: true, showSource: true },
                }),
              })
              revealElement(id)
            }
          } catch (err) {
            fail(err)
          } finally {
            setUploading(false)
          }
        }}
      />
      {uploading && <Spin fullscreen description="正在上传并探测媒体内容" />}

      <header className="task-context">
        <div className="task-context-path">
          <Button
            type="text"
            className="task-context-control"
            aria-label="返回报告中心"
            title="返回报告中心"
            icon={<ArrowLeft size={16} />}
            onClick={handleBack}
          />
          <span className="task-context-divider" />
          <Breadcrumb
            items={[
              { title: <a title={projectName}>{projectName}</a> },
              { title: <h1 className="task-context-name"><a title={taskName}>{taskName}</a></h1> },
              ...(current ? [{ title: versionDropdown }, { title: jobDropdown }] : []),
            ]}
          />
        </div>

        <div className="task-context-center">
          <Input
            className="rname"
            variant="borderless"
            aria-label="报告名称"
            readOnly={!editable}
            maxLength={200}
            value={editor.name}
            onChange={event => editor.change(doc, event.target.value)}
          />
        </div>

        <div className="task-context-right">
          <span className={`saved ${editor.status}`}>{saveLabel}</span>
          {editable && (
            <>
              <Button
                type="text"
                className="task-context-control"
                aria-label="撤销"
                icon={<Undo2 size={16} />}
                disabled={!editor.canUndo}
                onClick={editor.undo}
              />
              <Button
                type="text"
                className="task-context-control"
                aria-label="重做"
                icon={<Redo2 size={16} />}
                disabled={!editor.canRedo}
                onClick={editor.redo}
              />
            </>
          )}
          {editable && editor.id && !preview && <ReportTools api={api} id={editor.id} revision={editor.revision}
            ready={ready}
            selected={chosen} onApply={async(rev,id)=>{await editor.acceptTools(rev);if(id)revealElement(id)}}/>}
          {editor.id && <Button aria-label="报告检查" title={ready?'全篇检查与局部预览':'请先保存报告并等待固化完成'}
            icon={<ScanSearch size={16}/>} disabled={!ready} onClick={()=>setReview({kind:'inspect',revision:editor.revision,doc})}/>}
          <Button
            icon={preview ? <Pencil size={15} /> : <Eye size={15} />}
            onClick={() => {
              setPreview(value => !value)
              setSelected(null)
            }}
          >
            {preview ? '继续编辑' : '预览'}
          </Button>
          <Dropdown trigger={['click']} menu={exportMenu}>
            <Button type="primary" icon={<Download size={15} />}>
              导出
            </Button>
          </Dropdown>
        </div>
      </header>

      {stale && <Modal open title="检查结果已过期" onCancel={()=>setReview(null)} footer={<Button onClick={()=>setReview(null)}>关闭</Button>}>草稿已修改，请保存后重新检查。</Modal>}
      {review && !stale && editor.id && (review.kind==='inspect'
        ? <InspectionPanel api={api} id={editor.id} revision={review.revision} elements={doc.elements}
            onClose={()=>setReview(null)} onLocate={id=>{setReview(null); setPreview(false); revealElement(id)}}/>
        : <GroupRefresh api={api} id={editor.id} revision={review.revision} doc={doc} selected={selected}
            onClose={()=>setReview(null)} save={async candidate=>{
              const active=live.current
              if (!active.id || active.dirty || active.document!==review.doc || active.revision!==review.revision)
                throw Error('草稿已修改，请保存后重新检查')
              const result=await api.refreshTool<{revision:number}>(active.id,'apply',{
                expected_revision:review.revision,candidate:candidate.candidate,request_id:candidate.request
              })
              await active.acceptTools(result.revision)
              void message.success('整组已更新并保存，可撤销')
            }}/> )}
      {editor.error && (
        <div style={{ padding: '8px 16px', background: 'var(--surface)', borderBottom: '1px solid var(--line)' }}>
          <Alert
            type="error"
            title={editor.error}
            action={
              <Space>
                {editor.status === 'conflict' ? (
                  <>
                    <Button size="small" onClick={() => void editor.reload().catch(fail)}>
                      载入最新版
                    </Button>
                    <Button size="small" onClick={() => void editor.saveCopy().catch(fail)}>
                      另存副本
                    </Button>
                  </>
                ) : (
                  <Button size="small" onClick={() => void editor.persist().catch(fail)}>
                    重试保存
                  </Button>
                )}
              </Space>
            }
          />
        </div>
      )}

      <div className="rbody">
        <div className={`bd${preview ? ' preview' : ''}${busy ? ' busy' : ''}`}>
          {!preview && (
            <Library
              analysis={search=><ChartPicker key={current?.key??'none'} elements={doc.elements}
                experiment={{api,jobs:doc.jobs,current,persist:editor.flush,insert:insertAnalysis}}
                tiles={doc.tiles.filter(t=>!t.jobs?.length||t.jobs.includes(current?.key??''))}
                metrics={catalogs.metrics} editable={editable} hasJob={!!current} search={search}
                onAdd={addChart} onDrag={(chart,event)=>{
                  dragPayload.current={type:'echarts',chart}
                  event.dataTransfer.setData('application/x-foundry-report','echarts')
                  event.dataTransfer.effectAllowed='copy'
                  window.setTimeout(()=>setBusy(true))
                }} onEnd={()=>{dragPayload.current=undefined;setBusy(false)}}/>}
              api={api}
              jobs={doc.jobs}
              current={current}
              editable={editable}
              scope={scope}
              setScope={setScope}
              tiles={doc.tiles}
              catalogs={catalogs}
              onSelectJob={key => editor.change({ ...doc, current_job: key })}
              onOpenLoader={() => setLoader(true)}
              onDropJob={key =>
                editor.change({
                  ...doc,
                  jobs: doc.jobs.filter(j => j.key !== key),
                  current_job: doc.current_job === key ? (doc.jobs.find(j => j.key !== key)?.key ?? null) : doc.current_job,
                })
              }
              onRenameJob={job => setNamingJob({ key: job.key, value: job.display_name ?? '', placeholder: job.run_id || job.version_id })}
              onBrowse={domain => {
                replacement.current = null
                setBrowser({ domain })
              }}
              onAddElement={type => addElement(type)}
              onAddTile={tile => addFromTile(tile)}
              onRefreshTile={tile => void refreshTile(tile).catch(fail)}
              refreshingTiles={refreshingTiles}
              onDropTile={tileId => editor.change({ ...doc, tiles: doc.tiles.filter(t => t.id !== tileId) })}
              onStartDrag={(payload, event: DragEvent) => {
                dragPayload.current = payload
                event.dataTransfer.setData('application/x-foundry-report', JSON.stringify({ type: payload.type, tile: payload.tile?.id }))
                event.dataTransfer.effectAllowed = 'copy'
                window.setTimeout(() => setBusy(true))
              }}
              onEndDrag={() => {
                dragPayload.current = undefined
                setBusy(false)
              }}
            />
          )}

          <Canvas
            reportName={doc.elements.some(el => el.settings?.defaultHeight || el.settings?.section) ? editor.name : undefined}
            onRename={name => editor.change(live.current.document, name)}
            elements={doc.elements}
            jobs={doc.jobs}
            currentJob={current}
            source={source}
            selected={selected}
            editable={editable}
            dragPayloadRef={dragPayload}
            onSelect={setSelected}
            onLayout={handleLayout}
            onRefreshElement={el => void refreshElement(el).catch(fail)}
            isRefreshing={isRefreshing}
            onSettings={(id, settings) => patchElement(id, { settings })}
            onBusyChange={setBusy}
            onDropAt={(payload, pos) => {
              if (payload.chart) addChart(payload.chart,pos)
              else if (payload.tile) addFromTile(payload.tile, pos)
              else if (payload.type) addElement(payload.type, [], undefined, pos)
            }}
            onMergeMetric={mergeMetricOntoCurve}
            onOpenLoader={() => setLoader(true)}
            onApplyTrainTemplate={() => void applyTrainTemplate().catch(fail)}
            onApplyCompareTemplate={() => void applyCompareTemplate().catch(fail)}
          />

          {!preview && (
            <Inspector
              elements={doc.elements}
              api={api}
              reportId={editor.id}
              element={chosen}
              jobs={doc.jobs}
              editable={editable}
              catalogs={catalogs}
              operations={operations}
              source={source}
              onPatchElement={(id, patch) => patchElement(id, patch)}
              onChangeJob={(el, jobKey) => {
                const job = doc.jobs.find(j => j.key === jobKey)
                if (!job) return
                patchElement(el.id, { jobs: [jobKey], snapshots: {} })
                void collect(el.id, job, snapshotKind(el.type, el), el.sources ?? []).catch(fail)
              }}
              onChangeCompareJobs={(el, keys) => {
                const old = el.jobs ?? []
                const nextLabels = Object.fromEntries(
                  keys.map(k => {
                    const j = doc.jobs.find(item => item.key === k)
                    return [k, j ? formatJobTag(j) : k]
                  }),
                )
                const nextColors = Object.fromEntries(
                  keys.map(k => [k, doc.jobs.find(item => item.key === k)?.color ?? '#2a78d6']),
                )
                patchElement(el.id, {
                  jobs: keys,
                  snapshots: Object.fromEntries(Object.entries(el.snapshots ?? {}).filter(([k]) => keys.includes(k))),
                  settings: { ...el.settings, job_labels: nextLabels, job_colors: nextColors },
                })
                for (const key of keys.filter(k => !old.includes(k))) {
                  const job = doc.jobs.find(j => j.key === key)
                  if (job) void collect(el.id, job, snapshotKind(el.type, el), el.sources ?? []).catch(fail)
                }
              }}
              onChangeMetricSources={(el, sources) => void changeMetrics(el, sources).catch(fail)}
              onChangeImageStep={(el, step) => {
                const job = doc.jobs.find(j => j.key === el.jobs?.[0])
                const first = el.sources?.[0]
                if (!job || !first) return
                const nextSources: SourceRef[] = [{ ...first, step }]
                patchElement(el.id, { sources: nextSources })
                void collect(el.id, job, snapshotKind(el.type, el), nextSources).catch(fail)
              }}
              onDuplicate={duplicateElement}
              onRemove={removeElement}
              onRefreshElement={el => void refreshElement(el).catch(fail)}
              refreshing={chosen && isRefreshing(chosen)}
              onReplaceMaterial={el => {
                replacement.current = el.id
                const domain: BrowserDomain = el.sources?.[0]?.kind === 'monitor-image' ? 'mon' : 'vis'
                setBrowser({ domain, single: true })
              }}
              onReplaceUpload={el => {
                uploadTarget.current = el.id
                uploadKind.current = el.type === 'upload-video' ? 'video' : 'image'
                if (uploadInput.current) {
                  uploadInput.current.accept = uploadKind.current + '/*'
                  uploadInput.current.click()
                }
              }}
              onOperationAction={(opId, action) => {
                if (editor.id) void api.operationAction(editor.id, opId, action).catch(fail)
              }}
              onClearOperation={(elId, jobKey, opId) => {
                editor.update(d => ({
                  ...d,
                  elements: d.elements.map(item => (item.id === elId ? finishOperation(item, jobKey, opId) : item)),
                }))
              }}
              onWarn={msg => void message.warning(msg)}
            />
          )}
        </div>
      </div>

      <JobLoader
        api={api}
        open={loader}
        loaded={doc.jobs}
        onClose={() => setLoader(false)}
        offerLayout={initialId === 'new' && !doc.jobs.length && !doc.elements.length && !comparisonHandoff}
        onLoad={(loadedJobs, useLayout) => {
          const latest = live.current.document
          const first = loadedJobs[0]
          const apply = useLayout && first && !latest.jobs.length && !latest.elements.length
          const name = apply && editor.name === '未命名报告' ? (taskName + ' · ' + first.version_id + ' 运行报告').slice(0, 200) : editor.name
          const elements = apply ? defaultLayout(first, name) : latest.elements
          editor.change({
            ...latest,
            elements,
            jobs: [...latest.jobs, ...loadedJobs],
            current_job: latest.current_job ?? first?.key ?? null,
          }, name)
          if (apply) {
            for (const item of elements) {
              if (item.jobs?.length) void collect(item.id, first, item.type, item.sources ?? []).catch(fail)
            }
          }
        }}
      />

      {current && (
        <MaterialBrowser
          api={api}
          job={current}
          domain={browser?.domain ?? null}
          singleSelect={Boolean(browser?.single)}
          onClose={() => {
            replacement.current = null
            setBrowser(null)
          }}
          onImport={importMaterials}
        />
      )}

      <Modal
        open={Boolean(namingJob)}
        title="设置显示名"
        okText="保存"
        cancelText="取消"
        onCancel={() => setNamingJob(null)}
        onOk={() => {
          if (!namingJob) return
          const trimmed = namingJob.value.trim()
          live.current.change({
            ...live.current.document,
            jobs: live.current.document.jobs.map(j => (j.key === namingJob.key ? { ...j, display_name: trimmed } : j)),
          })
          setNamingJob(null)
        }}
      >
        {namingJob && (
          <Input
            autoFocus
            aria-label="显示名"
            maxLength={200}
            placeholder={namingJob.placeholder}
            value={namingJob.value}
            onChange={event => setNamingJob({ ...namingJob, value: event.target.value })}
            onPressEnter={() => {
              const trimmed = namingJob.value.trim()
              live.current.change({
                ...live.current.document,
                jobs: live.current.document.jobs.map(j => (j.key === namingJob.key ? { ...j, display_name: trimmed } : j)),
              })
              setNamingJob(null)
            }}
          />
        )}
      </Modal>

      <TemplatesPanel
        api={api}
        open={templates}
        jobs={doc.jobs}
        flush={editor.flush}
        onClose={() => setTemplates(false)}
        onApply={document => {
          editor.change(document)
          for (const el of document.elements ?? []) {
            if (el.sources?.length) {
              for (const key of el.jobs ?? []) {
                const targetJob = document.jobs?.find(j => j.key === key)
                if (targetJob) void collect(el.id, targetJob, snapshotKind(el.type, el), el.sources).catch(fail)
              }
            }
          }
        }}
      />

      <DraftingPanel
        api={api}
        open={drafting}
        document={doc}
        flush={editor.flush}
        onClose={() => setDrafting(false)}
        onAccept={elements => {
          const latest = live.current.document
          editor.change({ ...latest, elements: compactElements([...latest.elements, ...elements]) })
        }}
      />

      <ExportPanel
        api={api}
        open={exportModal.open}
        initialFormat={exportModal.format}
        canEdit={editor.canEdit}
        document={doc}
        flush={editor.flush}
        onClose={() => setExportModal(prev => ({ ...prev, open: false }))}
      />
    </section>
  )
}
