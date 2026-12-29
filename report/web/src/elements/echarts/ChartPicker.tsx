/** 图表入口：选当前目录重新固化，或直接复用画布中已有的不可变快照。 */
import { useState, type DragEvent } from 'react'
import { Button, Select, Tooltip } from 'antd'
import { ChartNoAxesCombined } from 'lucide-react'
import { Experiment, type ExperimentProps } from './Experiment'
import { Thumbnail } from './Thumbnail'
import { bindable, charts, presets, type Preset } from './options'
import type { Catalog } from '../../api/client'
import type { Element, SourceRef, Tile } from '../../api/types'
import { pendingOperations } from '../../builder/state/science'

export interface Binding {
  title: string
  preset: Preset
  sources: SourceRef[]
  existing?: Element
  binding: string
}

/** 只提供拥有完整固定快照的引用，避免把正在固化的系列复制出去。 */
export function chartSources(elements: Element[]) {
  return elements.filter(
    (el) =>
      bindable.includes(bindingOf(el)) &&
      !(bindingOf(el) === 'table' && /[.](json|txt)$/i.test(el.sources?.[0]?.path ?? '')) &&
      el.jobs?.length &&
      el.jobs.every((k) => el.snapshots?.[k]) &&
      !Object.keys(pendingOperations(el)).length,
  )
}
/** 从已有元素取绑定，避免链式复制把 echarts 当作快照类型。 */
export function bindingOf(el: Element) {
  return el.type === 'echarts' ? String(el.settings?.binding ?? 'metric-curve') : el.type
}
/** 数据分析栏同时支持先选图和先选数据。拖动时携带引用，画布只接收内部拖拽。 */
export function ChartPicker({
  elements,
  tiles,
  metrics,
  search,
  editable,
  onAdd,
  onDrag,
  onEnd,
  hasJob,
  experiment,
}: {
  elements: Element[]
  tiles: Tile[]
  metrics?: Catalog
  search: string
  editable: boolean
  hasJob: boolean
  experiment: ExperimentProps
  onAdd: (b: Binding) => void
  onDrag: (b: Binding, event: DragEvent) => void
  onEnd: () => void
}) {
  const [preview, setPreview] = useState<Binding>()
  const entries = chartSources(elements)
  const [source, setSource] = useState(entries.length ? 'el:' + entries[0].id : 'metrics')
  const [ids, setIds] = useState<string[]>([])
  const [selected, setSelected] = useState<Preset>()
  const existing = entries.find((el) => 'el:' + el.id === source)
  const tables = tiles.filter((t) => t.type === 'table' && !/[.](json|txt)$/i.test(t.source.path ?? ''))
  const tile = tables.find((t) => 'tile:' + t.id === source)
  const pair = ['train/loss', 'val/loss'].map((key) => metrics?.items.filter((t) => t.source.key === key) ?? [])
  const quick =
    source === 'metrics' &&
    !ids.length &&
    pair.every((matches) => matches.length === 1) &&
    pair[0][0].source.case === pair[1][0].source.case
  const items = ids.map((id) => metrics?.items.find((t) => t.id === id)).filter((t) => !!t)
  const sources = existing?.sources ?? (tile ? [tile.source] : source === 'metrics' ? items.map((t) => t.source) : [])
  const binding = existing ? bindingOf(existing) : tile ? 'table' : 'metric-curve'
  const title = String(existing?.settings?.title || tile?.label || items.map((t) => t.name).join('、'))
  const ready = editable && !!(existing || (hasJob && sources.length))
  const count =
    binding === 'metric-curve' || binding === 'curve-overlay'
      ? (Array.isArray(existing?.settings?.metrics) ? existing.settings.metrics.length : sources.length) *
        (existing?.jobs?.length || 1)
      : 0
  const reason = (k: Preset) => {
    const c = charts[k]
    if (ready && count && new Set(items.map((t) => t.unit).filter(Boolean)).size > 1 && !['combo', 'parallel'].includes(k))
      return '不同单位请用双轴或平行坐标'
    return !ready || !count
      ? ''
      : k === 'combo' && count !== 2
        ? '需要恰好两个系列'
        : count < c.min_series
          ? '至少需要 ' + c.min_series + ' 个系列'
          : ''
  }
  const cIsNumeric = (k: Preset) => charts[k].axes || ['parallel', 'heatmap', 'boxplot', 'radar'].includes(k)
  const proposal = (preset: Preset) => ({ title, preset, sources, binding, existing })
  const add = (k: Preset) => {
    setSelected(k)
    if (ready && !reason(k)) {
      onAdd(proposal(k))
      setSelected(undefined)
    }
  }
  const presetsShown = (Object.keys(charts) as Preset[]).filter((k) =>
    [k, charts[k].group, charts[k].label].some((v) => v.toLowerCase().includes(search.trim().toLowerCase())),
  )
  return (
    <>
      <div className="ec-picker">
        <strong>数据来源</strong>
        <Select
          aria-label="图表数据来源"
          value={existing || tile || source === 'metrics' ? source : undefined}
          placeholder="重新选择数据源"
          onChange={setSource}
          options={[
            { value: 'metrics', label: '当前作业 · MLflow 指标', disabled: !hasJob },
            ...entries.map((el) => ({ value: 'el:' + el.id, label: '快照 · ' + (el.settings?.title || el.type) })),
            ...tables.map((t) => ({ value: 'tile:' + t.id, label: '表格 · ' + t.label })),
          ]}
        />
        {source === 'metrics' && hasJob && (
          <Select
            aria-label="选择图表指标"
            placeholder="选择 1–8 个指标"
            mode="multiple"
            maxCount={8}
            maxTagCount={2}
            showSearch={{ optionFilterProp: 'label' }}
            value={ids}
            loading={!metrics}
            onChange={setIds}
            notFoundContent={metrics?.reason || '没有可用指标'}
            options={metrics?.items.map((t) => ({
              value: t.id,
              label: metrics.items.some((other) => other.id !== t.id && other.name === t.name)
                ? [t.name, t.source.call_path].filter(Boolean).join(' · ')
                : t.name,
            }))}
          />
        )}
        {['metric-curve', 'curve-overlay'].includes(binding) && (
          <Button
            type="primary"
            disabled={!editable || (!ready && !quick)}
            icon={<ChartNoAxesCombined size={16} />}
            onClick={() => {
              if (quick) {
                const chosen = pair.map((matches) => matches[0])
                setIds(chosen.map((t) => t.id))
                setPreview({
                  ...proposal('line'),
                  title: chosen.map((t) => t.name).join('、'),
                  sources: chosen.map((t) => t.source),
                })
              } else setPreview(proposal('line'))
            }}
          >
            {quick ? '快速分析 · 训练与验证损失' : '实验分析 · 预览与对比'}
          </Button>
        )}
        {preview && <Experiment {...experiment} binding={preview} close={() => setPreview(undefined)} />}
        {selected && reason(selected) && <small>{reason(selected)}</small>}
        {selected ? (
          <Button type="primary" disabled={!ready || !!reason(selected)} onClick={() => add(selected)}>
            添加{presets[selected]}
          </Button>
        ) : (
          <small>
            {!hasJob && !existing
              ? '请先加载作业或选择已有快照'
              : ready
                ? '点击添加，或拖到画布指定位置'
                : '可先选图表，再选择数据'}
          </small>
        )}
      </div>
      {Array.from(new Set(presetsShown.map((k) => charts[k].group))).map((group) => (
        <section key={group}>
          <div className="gh">{group}</div>
          <div className="ec-kinds">
            {presetsShown
              .filter((k) => charts[k].group === group)
              .map((k) => {
                const warning = reason(k)
                return (
                  <Tooltip
                    title={warning || (count && !cIsNumeric(k) ? '取各系列末值。请确认数据可相加且单位一致。' : undefined)}
                    key={k}
                  >
                    <button
                      type="button"
                      aria-pressed={selected === k}
                      data-preset={k}
                      draggable={ready && !warning}
                      disabled={!editable || !!warning}
                      onClick={() => add(k)}
                      onDragStart={(e) => onDrag(proposal(k), e)}
                      onDragEnd={onEnd}
                    >
                      <Thumbnail kind={k} />
                      {presets[k]}
                    </button>
                  </Tooltip>
                )
              })}
          </div>
        </section>
      ))}
      {!presetsShown.length && <small>未找到匹配的图表</small>}
    </>
  )
}
