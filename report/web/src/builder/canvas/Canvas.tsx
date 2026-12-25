/** 白色纸面 12 列网格画布：无框清爽排版、顶边拖柄、实时落点虚线框与空白双模板起始页。 */
import { useEffect, useRef, useState, type ReactNode, type DragEvent, type RefObject } from 'react'
import { Button } from 'antd'
import { FolderInput, Pencil } from 'lucide-react'
import { GridLayout, useContainerWidth, type Layout as GridItems } from 'react-grid-layout'
import type { Element, Job, Layout, Tile } from '../../api/types'
import { elementDefinition } from '../../elements/registry'
import { contents, elementTitle } from '../../reader/contents'
import { AssetRefresh } from '../AssetRefresh'
import { isAsset } from '../state/refresh'
import { ExpandElement } from '../../reader/ExpandElement'
import { ElementView, type ReaderSource } from '../../reader/ElementView'
import { normalizeJobStatus } from '../../theme/theme'
import { dropTarget, insertAtLayout } from './layout'

/** 固定网格保留原尺寸，首次接近视口后常驻，避免滚动丢失相机或文本状态。 */
function VisibleBody({ children, eager }: { children: ReactNode; eager: boolean }) {
  const ref = useRef<HTMLDivElement>(null)
  const [seen, setSeen] = useState(() => eager || typeof IntersectionObserver === 'undefined')
  useEffect(() => {
    if (seen) return
    if (eager) { setSeen(true); return }
    const observer = new IntersectionObserver(entries => {
      if (entries.some(entry => entry.isIntersecting)) {
        setSeen(true)
        observer.disconnect()
      }
    }, { rootMargin: '140px 0px' })
    observer.observe(ref.current!)
    return () => observer.disconnect()
  }, [seen, eager])
  return <div ref={ref} className="item-body">{(seen || eager) && children}</div>
}

export interface DragPayload {
  chart?: import('../../elements/echarts/ChartPicker').Binding
  type?: string
  tile?: Tile
}

/** 编辑显示标题时只改报告设置，不重取数据、不覆盖原始名称。 */
export function EditableTitle({ title, editable, onSave }: {
  title: string; editable: boolean; onSave: (title: string) => void
}) {
  const [editing, setEditing] = useState(false)
  if (!editable) return <h4>{title}</h4>
  if (!editing) return (
    <h4>
      <button className="rename-title" type="button" aria-label={'修改标题 ' + title} title="修改标题" onClick={() => setEditing(true)}>
        <span>{title}</span><Pencil size={13} />
      </button>
    </h4>
  )
  return (
    <input className="edit-title" aria-label="编辑元素标题" maxLength={200} defaultValue={title} autoFocus
      onFocus={e => e.currentTarget.select()}
      onKeyDown={event => {
        if (event.nativeEvent.isComposing) return
        if (event.key === 'Escape') event.currentTarget.value = title
        if (event.key === 'Enter' || event.key === 'Escape') event.currentTarget.blur()
      }}
      onBlur={event => {
        const next = event.currentTarget.value.trim()
        setEditing(false)
        if (next && next !== title) onSave(next)
      }}
    />
  )
}

/** 元素内容只读快照，布局在一次拖放结束后作为一条命令提交。 */
export function Canvas({
  reportName, onRename,
  elements,
  jobs,
  currentJob,
  source,
  selected,
  editable,
  dragPayloadRef,
  onSelect,
  onLayout,
  onSettings,
  onRefreshElement,
  isRefreshing,
  onBusyChange,
  onDropAt,
  onMergeMetric,
  onOpenLoader,
  onApplyTrainTemplate,
  onApplyCompareTemplate,
}: {
  reportName?: string
  onRename: (name: string) => void
  elements: Element[]
  jobs: Job[]
  currentJob?: Job
  source: ReaderSource
  selected: string | null
  editable: boolean
  dragPayloadRef: RefObject<DragPayload | undefined>
  onSelect: (id: string | null) => void
  onLayout: (layout: GridItems) => void
  onSettings: (id: string, value: Record<string, unknown>) => void
  onRefreshElement: (element: Element) => void
  isRefreshing: (element: Element) => boolean
  onBusyChange: (busy: boolean) => void
  onDropAt: (payload: DragPayload, pos: Required<Layout>) => void
  onMergeMetric: (targetId: string, tile: Tile) => void
  onOpenLoader: () => void
  onApplyTrainTemplate: () => void
  onApplyCompareTemplate: () => void
}) {
  const { width, containerRef, mounted } = useContainerWidth()
  const [ghost, setGhost] = useState<Required<Layout> | null>(null)
  const [onto, setOnto] = useState<string | null>(null)

  const handleDragOver = (event: DragEvent<HTMLDivElement>) => {
    const payload = dragPayloadRef.current
    if (!payload || !editable) return
    event.preventDefault()
    event.dataTransfer.dropEffect = 'copy'

    // 指标磁贴拖到同一作业曲线中部：高亮“加入这张图”
    if (payload.tile?.type === 'metric-curve' && currentJob) {
      const el = (event.target as HTMLElement).closest?.('.item') as HTMLElement | null
      const hit = el ? elements.find(item => item.id === el.dataset.item) : undefined
      if ((hit?.type === 'metric-curve' || (hit?.type==='echarts' && hit.settings?.binding==='metric-curve')) && hit.jobs?.length === 1 && hit.jobs[0] === currentJob.key && el) {
        const rect = el.getBoundingClientRect()
        if (Math.abs((event.clientY - rect.top) / rect.height - 0.5) < 0.3) {
          setOnto(hit.id)
          setGhost(null)
          return
        }
      }
    }
    setOnto(null)

    const gridEl = event.currentTarget.querySelector('.grid')
    if (!gridEl) return
    const box = gridEl.getBoundingClientRect()
    const defType = payload.tile?.type ?? payload.type ?? 'text'
    const def = elementDefinition(defType)
    const size = { w: def?.w ?? 6, h: def?.h ?? 8 }
    const col = Math.max(0, Math.min(11, Math.floor((event.clientX - box.left) / ((box.width + 16) / 12))))
    const row = Math.max(0, Math.floor((event.clientY - box.top) / 40))
    const next = dropTarget(elements, col, row, size)
    if (!ghost || ghost.x !== next.x || ghost.y !== next.y || ghost.w !== next.w || ghost.h !== next.h) {
      setGhost(next)
    }
  }

  const handleDrop = (event: DragEvent<HTMLDivElement>) => {
    event.preventDefault()
    const payload = dragPayloadRef.current
    if (!payload || !editable) {
      setGhost(null)
      setOnto(null)
      onBusyChange(false)
      return
    }
    if (onto && payload.tile) {
      onMergeMetric(onto, payload.tile)
    } else if (ghost) {
      onDropAt(payload, ghost)
    }
    setGhost(null)
    setOnto(null)
    onBusyChange(false)
  }

  const handleDragLeave = (event: DragEvent<HTMLDivElement>) => {
    if (!event.currentTarget.contains(event.relatedTarget as Node | null)) {
      setGhost(null)
      setOnto(null)
    }
  }

  const shown: (Element | { id: 'ghost'; layout: Required<Layout> })[] = ghost
    ? insertAtLayout(elements, { id: 'ghost', type: 'text', version: 1, layout: ghost }, ghost)
    : elements

  const layoutItems = shown.map(item => ({
    i: item.id,
    x: item.layout?.x ?? 0,
    y: item.layout?.y ?? 0,
    w: item.layout?.w ?? 6,
    h: item.layout?.h ?? 8,
    minW: item.id === 'ghost' ? 2 : (elementDefinition((item as Element).type)?.minW ?? 3),
    minH: item.id === 'ghost' ? 2 : (elementDefinition((item as Element).type)?.minH ?? 2),
  }))

  const headings = contents(elements)
  const succeededJobs = jobs.filter(j => normalizeJobStatus(j.status).kind === 'ok')
  const trainDisabled = succeededJobs.length < 1
  const compareDisabled = succeededJobs.length < 2

  return (
    <main className="stage">
      <div
        className="paper"
        onDragEnter={handleDragOver}
        onDragOver={handleDragOver}
        onDrop={handleDrop}
        onDragLeave={handleDragLeave}
        onClick={event => {
          if (!(event.target as HTMLElement).closest('.item')) onSelect(null)
        }}
      >
        {reportName !== undefined && (editable
          ? <input className="paper-name" aria-label="报告标题" maxLength={200} value={reportName} onChange={e => onRename(e.target.value)} />
          : <h1 className="paper-name">{reportName}</h1>)}
        <div ref={containerRef}>
          {mounted && (
            <GridLayout
              className="grid"
              width={width}
              layout={layoutItems}
              gridConfig={{ cols: 12, rowHeight: 28, margin: [16, 12], containerPadding: [0, 0] }}
              dragConfig={{ enabled: editable, handle: '.grab' }}
              resizeConfig={{ enabled: editable, handles: ['se'] }}
              onDragStart={() => onBusyChange(true)}
              onResizeStart={() => onBusyChange(true)}
              onDragStop={items => {
                onBusyChange(false)
                onLayout(items)
              }}
              onResizeStop={items => {
                onBusyChange(false)
                onLayout(items)
              }}
            >
              {shown.map(raw => {
                if (raw.id === 'ghost') return <div key="ghost" className="ghost" />
                const element = raw as Element
                const def = elementDefinition(element.type)
                const isSelected = selected === element.id && editable
                const isOnto = onto === element.id
                const title = elementTitle(element, def?.name)
                return (
                  <section
                    id={element.id}
                    key={element.id}
                    data-item={element.id}
                    data-kind={element.type}
                    className={`item${isSelected ? ' sel' : ''}${isOnto ? ' onto' : ''}`}
                    onMouseDownCapture={event => {
                      if (editable && !(event.target as HTMLElement).closest('.asset-refresh')) onSelect(element.id)
                    }}
                  >
                    {editable && <div className="grab" title="拖动" />}
                    {isOnto && <b className="hint">加入这张图</b>}
                    {editable && isAsset(element) && (
                      <AssetRefresh label={title || def?.name || element.type} loading={isRefreshing(element)}
                        onClick={() => onRefreshElement(element)} />
                    )}
                    <ExpandElement title={title} element={element} source={source} headings={headings} jobs={jobs} onSettings={editable ? value => onSettings(element.id, value) : undefined} />
                    {title && <EditableTitle title={title} editable={editable}
                      onSave={value => onSettings(element.id, { ...element.settings, title: value, customTitle: true })} />}
                    <VisibleBody eager={isSelected || !element.jobs?.length || element.layout?.y === 0}>
                      <ElementView
                        element={element}
                        jobs={jobs}
                        headings={headings}
                        source={source}
                        editable={editable}
                        onSettings={value => onSettings(element.id, value)}
                      />
                    </VisibleBody>
                  </section>
                )
              })}
            </GridLayout>
          )}
        </div>

        {!shown.length && editable && (
          <div className="start">
            <h2>{jobs.length ? '从模板开始，或拖入元素' : '先加载作业'}</h2>
            {!jobs.length && (
              <Button type="primary" icon={<FolderInput size={15} />} onClick={onOpenLoader}>
                加载作业
              </Button>
            )}
            <div className="tpls">
              <button type="button" disabled={trainDisabled} onClick={onApplyTrainTemplate}>
                <i className="mini train">
                  <b />
                  <b />
                  <b />
                  <b />
                </i>
                <strong>训练报告</strong>
                <small>{trainDisabled ? '加载成功的作业后可用' : '关键指标、结果图、曲线、画布'}</small>
              </button>
              <button type="button" disabled={compareDisabled} onClick={onApplyCompareTemplate}>
                <i className="mini compare">
                  <b />
                  <b />
                  <b />
                  <b />
                </i>
                <strong>对比报告</strong>
                <small>{compareDisabled ? '加载至少 2 个成功的作业后可用' : '参数差异、叠加曲线、指标对比'}</small>
              </button>
            </div>
          </div>
        )}
      </div>
    </main>
  )
}
