/** 统一科学素材选择器：导入过程监控（指标/系统资源/图像）与导入可视化资产（任务工作区/命名配置/作业产物），1:1 对齐设计图。 */
import { useEffect, useMemo, useRef, useState } from 'react'
import { Alert, Button, Checkbox, Empty, Input, Menu, Modal, Pagination, Segmented, Select, Slider, Spin, Tag, Tree } from 'antd'
import { Box, Film, Image as ImageIcon, Search, Table2 } from 'lucide-react'
import type { Catalog, CatalogItem, ReportApi } from '../../api/client'
import type { Job } from '../../api/types'
import { formatJobTag, formatSci } from '../../theme/theme'

/** 通配符只有*具有特殊含义，其他输入当作普通搜索字符。 */
export function wildcardMatch(pattern: string, value: string): boolean {
  const words = pattern.trim().split(/\s+/).filter(Boolean)
  if (!words.length) return true
  return words.every(word => {
    const expression = word.split('*').map(part => part.replace(/[.+?^${}()|[\]\\]/g, '\\$&')).join('.*')
    return new RegExp(expression, 'i').test(value)
  })
}

const IMAGE_GROUP_LABELS: Record<string, string> = {
  u: '预测 u',
  v: '预测 v',
  error_u: '误差 u',
  error_v: '误差 v',
}

const STEP_GROUP_LABELS: Record<string, string> = {
  infer: '模型推理',
  Infer: '模型推理',
  Inference: '模型推理',
  evaluate: '结果评估',
  Evaluate: '结果评估',
  figure: '结果可视化',
  Visualize: '结果可视化',
  Visualize_Visualize: '结果可视化',
}

function isSystemMetric(item: CatalogItem): boolean {
  const k = item.name.toLowerCase()
  return k.startsWith('system/') || k.startsWith('sys/') || k.startsWith('gpu/') || k.startsWith('cpu/')
}

function metricPrefix(name: string): string {
  const idx = name.indexOf('/')
  return idx > 0 ? name.slice(0, idx) : '其他'
}

function imageCategory(item: CatalogItem): string {
  const key = item.name
  const first = key.includes('/') ? key.split('/')[0] : item.group?.split('/').pop() || '图像'
  return first
}

function imageCase(item: CatalogItem): string | null {
  const match = item.name.match(/(case[-_]\d+)/i)
  return match ? match[1] : null
}

/** 素材类型由源对象确定，筛选不转换产物。 */
function visKindLabel(item: CatalogItem): '三维' | '图片' | '表格' | '视频' {
  if (item.type === 'scene3d') return '三维'
  if (item.type === 'table') return '表格'
  if (item.type === 'video') return '视频'
  return '图片'
}

const fileLabels: Record<string, string> = { png: 'PNG', png_sequence: 'PNG 序列', scene3d: 'VTP', csv: 'CSV', mp4: 'MP4', webm: 'WebM' }

const KIND_ICON = {
  三维: Box,
  图片: ImageIcon,
  表格: Table2,
  视频: Film,
} as const

interface Branch {
  key: string
  label: string
  items: CatalogItem[]
  children: Branch[]
}

/** 用修订及节点身份组树，同名文件不会合并，选中父节点可浏览整条派生链。 */
function assetBranches(items: CatalogItem[]) {
  const nodes = new Map<string, Branch>()
  const groups = new Map<string, Branch>()
  const branch = (key: string, label: string): Branch => ({ key, label, children: [], items: [] })
  const nodeKey = (item: CatalogItem, key?: string | null) =>
    '0.' + JSON.stringify([item.source.visualization_id, item.revision, key])
  for (const item of items) {
    const key = nodeKey(item, item.source.key)
    if (item.source.kind === 'geometry') nodes.set(key, branch(key, item.name))
  }
  for (const item of items) {
    const id = item.tree ? nodeKey(item) : '0.exports'
    const group = groups.get(id) ?? branch(id, item.tree?.[0] ?? '已导出文件')
    groups.set(id, group)
    const node = nodes.get(nodeKey(item, item.source.key)) ?? branch('0.' + item.id, item.name)
    const parent = item.parent ? nodes.get(nodeKey(item, item.parent)) : undefined
    const container = parent ?? group
    container.children.push(node)
    node.items.push(item)
  }
  const result: Branch[] = []
  /** 只聚合后代引用，原始多选集合仍按素材 ID 去重。 */
  function collect(node: Branch) {
    result.push(node)
    for (const child of node.children) {
      collect(child)
      node.items.push(...child.items)
    }
  }
  for (const group of groups.values()) collect(group)
  return result
}

/** 任务工作区、命名配置和作业文件使用同一选择入口。 */
function assetTreeData(subs: Branch[]) {
  const children = new Set(subs.flatMap(group => group.children))
  return subs.filter(sub => !children.has(sub))
}

/** 选择器内的小曲线卡片（可见时加载抽样点并按需取对数绘制）。 */
function SparkCard({
  api,
  job,
  item,
  onPointsLoaded,
}: {
  api: ReportApi
  job: Job
  item: CatalogItem
  onPointsLoaded?: (count: number) => void
}) {
  const root = useRef<HTMLDivElement>(null)
  const [points, setPoints] = useState<{ step: number; value: number | null }[]>([])

  useEffect(() => {
    const el = root.current
    if (!el) return
    const controller = new AbortController()
    const observer = new IntersectionObserver(entries => {
      if (entries.some(e => e.isIntersecting)) {
        observer.disconnect()
        void api.preview(job, item.source, controller.signal).then(
          val => {
            const pts = (val as { points?: typeof points }).points ?? []
            setPoints(pts)
            onPointsLoaded?.(pts.length)
          },
          () => {},
        )
      }
    })
    observer.observe(el)
    return () => {
      observer.disconnect()
      controller.abort()
    }
  }, [api, job.run_id, item.id])

  const valid = points.filter(p => p.value !== null && Number.isFinite(p.value))
  const useLog = !/system|weight|lr$|seconds/i.test(item.name)
  let path = ''
  if (valid.length >= 2) {
    const W = 240
    const H = 56
    const n = Math.min(120, valid.length)
    const bucket = valid.length / n
    const ys = Array.from({ length: n }, (_, i) => {
      const v = valid[Math.min(valid.length - 1, Math.floor(i * bucket))].value!
      return useLog ? Math.log10(Math.max(v, 1e-12)) : v
    })
    const lo = Math.min(...ys)
    const hi = Math.max(...ys)
    path = ys
      .map((v, i) => `${i ? 'L' : 'M'}${((i / (n - 1)) * W).toFixed(1)},${(4 + ((hi - v) / (hi - lo || 1)) * (H - 8)).toFixed(1)}`)
      .join('')
  }

  return (
    <div ref={root}>
      <svg viewBox="0 0 240 56" preserveAspectRatio="none" aria-hidden="true">
        {path ? (
          <path d={path} fill="none" stroke="#2a78d6" strokeWidth="1.5" vectorEffect="non-scaling-stroke" />
        ) : (
          <line x1="0" y1="28" x2="240" y2="28" stroke="#dadee3" strokeWidth="1" strokeDasharray="4 4" />
        )}
      </svg>
    </div>
  )
}

/** 图像/可视化缩略图卡片：支持按共享步滑块切换预览。 */
function ThumbCard({
  api,
  job,
  item,
  step,
  fallbackIcon: FallbackIcon,
}: {
  api: ReportApi
  job: Job
  item: CatalogItem
  step?: number
  fallbackIcon: typeof ImageIcon
}) {
  const root = useRef<HTMLDivElement>(null)
  const [visible, setVisible] = useState(Boolean(item.thumbnail))
  const [thumb, setThumb] = useState(item.thumbnail ?? '')
  const [failed, setFailed] = useState(false)

  useEffect(() => {
    if (item.thumbnail) {
      setThumb(item.thumbnail)
      return
    }
    const el = root.current
    if (!el) return
    const observer = new IntersectionObserver(entries => {
      if (entries.some(e => e.isIntersecting)) {
        setVisible(true)
        observer.disconnect()
      }
    })
    observer.observe(el)
    return () => observer.disconnect()
  }, [item.thumbnail])

  useEffect(() => {
    if (item.thumbnail || !visible) return
    const canPreviewVis =
      item.source.kind === 'visualization' &&
      (item.format === 'png' || item.format === 'png_sequence')
    if (item.source.kind !== 'monitor-image' && !(item.source.kind === 'artifact' && item.type === 'image') && !canPreviewVis) {
      setFailed(true)
      return
    }
    const controller = new AbortController()
    setFailed(false)
    const reqSource = step !== undefined && item.source.kind === 'monitor-image' ? { ...item.source, step } : item.source
    void api.preview(job, reqSource, controller.signal).then(
      val => {
        if (controller.signal.aborted) return
        const url = (val as { thumbnail?: string }).thumbnail ?? ''
        if (url) setThumb(url)
        else setFailed(true)
      },
      () => {
        if (!controller.signal.aborted) setFailed(true)
      },
    )
    return () => controller.abort()
  }, [api, job.key, item.id, item.thumbnail, visible, step])

  return (
    <div ref={root}>
      {thumb ? (
        <img src={thumb} alt={item.name} draggable={false} loading="lazy" />
      ) : (
        <i className="noimg">
          <FallbackIcon size={32} strokeWidth={1.25} />
          {!failed && <span style={{ fontSize: 11 }}>加载中…</span>}
        </i>
      )}
    </div>
  )
}

export type BrowserDomain = 'mon' | 'vis'

/** 搜索、目录切换和翻页都不清空已经勾选的素材。 */
export function MaterialBrowser({
  api,
  job,
  domain,
  singleSelect = false,
  onClose,
  onImport,
}: {
  api: ReportApi
  job: Job
  domain: BrowserDomain | null
  singleSelect?: boolean
  onClose: () => void
  onImport: (items: CatalogItem[], place: boolean, combine: boolean) => void
}) {
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const [reloadEpoch, setReloadEpoch] = useState(0)
  const [monCatalogs, setMonCatalogs] = useState<{ metrics: Catalog | null; images: Catalog | null }>({ metrics: null, images: null })
  const [visCatalogs, setVisCatalogs] = useState<{ visualizations: Catalog | null; artifacts: Catalog | null }>({ visualizations: null, artifacts: null })

  const [navKey, setNavKey] = useState('0')
  const [query, setQuery] = useState('')
  const [where, setWhere] = useState<string | undefined>(undefined)
  const [page, setPage] = useState(1)
  const [selectedIds, setSelectedIds] = useState<string[]>([])
  const [combine, setCombine] = useState(false)
  const [step, setStep] = useState<number | undefined>(undefined)
  const [lastId, setLastId] = useState<string | null>(null)
  const [sampledCounts, setSampledCounts] = useState<Record<string, number>>({})

  useEffect(() => {
    if (!domain) return
    const controller = new AbortController()
    setLoading(true)
    setError('')
    setSelectedIds([])
    setQuery('')
    setWhere(undefined)
    setPage(1)
    setCombine(false)
    setLastId(null)
    setNavKey('0')

    if (domain === 'mon') {
      void Promise.all([
        api.catalog(job, 'metrics', controller.signal, reloadEpoch > 0).catch(err => ({ state: 'unavailable', items: [], reason: err instanceof Error ? err.message : '读取指标失败' } as Catalog)),
        api.catalog(job, 'images', controller.signal, reloadEpoch > 0).catch(err => ({ state: 'unavailable', items: [], reason: err instanceof Error ? err.message : '读取图像失败' } as Catalog)),
      ])
        .then(([metrics, images]) => {
          if (controller.signal.aborted) return
          setMonCatalogs({ metrics, images })
          const allSteps = [...new Set(images.items.flatMap(it => it.steps ?? (it.step !== undefined ? [it.step] : [])))].sort((a, b) => a - b)
          setStep(allSteps.at(-1))
        })
        .catch(err => {
          if (!controller.signal.aborted) setError(err instanceof Error ? err.message : '读取目录失败')
        })
        .finally(() => {
          if (!controller.signal.aborted) setLoading(false)
        })
    } else {
      void Promise.all([
        api.catalog(job, 'visualizations', controller.signal, true).catch(err => ({ state: 'unavailable', items: [], reason: err instanceof Error ? err.message : '读取可视化失败' } as Catalog)),
        api.catalog(job, 'artifacts', controller.signal, reloadEpoch > 0).catch(err => ({ state: 'unavailable', items: [], reason: err instanceof Error ? err.message : '读取产物失败' } as Catalog)),
      ])
        .then(([visualizations, artifacts]) => {
          if (controller.signal.aborted) return
          setVisCatalogs({ visualizations, artifacts })
        })
        .catch(err => {
          if (!controller.signal.aborted) setError(err instanceof Error ? err.message : '读取目录失败')
        })
        .finally(() => {
          if (!controller.signal.aborted) setLoading(false)
        })
    }
    return () => controller.abort()
  }, [api, job.run_id, domain, reloadEpoch])

  // 构建左侧二级目录树
  const navTree = useMemo(() => {
    if (domain === 'mon') {
      const allMetrics = monCatalogs.metrics?.items ?? []
      const regular = allMetrics.filter(it => !isSystemMetric(it))
      const system = allMetrics.filter(it => isSystemMetric(it))
      const images = monCatalogs.images?.items ?? []

      const metricPrefixes = [...new Set(regular.map(it => metricPrefix(it.name)))]
      const metricSubs = metricPrefixes.map(prefix => ({
        key: `0.${prefix}`,
        label: prefix === '其他' ? '其他' : `${prefix}/`,
        items: regular.filter(it => metricPrefix(it.name) === prefix),
      }))

      const imgGroups = [...new Set(images.map(imageCategory))]
      const imgSubs = imgGroups.map(g => ({
        key: `2.${g}`,
        label: IMAGE_GROUP_LABELS[g] ?? g,
        items: images.filter(it => imageCategory(it) === g),
      }))

      return [
        { key: '0', label: '指标', kind: 'metric' as const, items: regular, subs: metricSubs },
        { key: '1', label: '系统资源', kind: 'metric' as const, items: system, subs: [] },
        { key: '2', label: '图像', kind: 'image' as const, items: images, subs: imgSubs },
      ]
    }
    const saved = visCatalogs.visualizations?.items ?? []
    const artifacts = visCatalogs.artifacts?.items ?? []
    const assetSubs = assetBranches(saved)
    const stepIds = [...new Set(artifacts.map(it => it.source.step_id || it.group?.split('/')[0] || '其他'))]
    const artSubs = stepIds.map(s => ({
      key: `1.${s}`,
      label: STEP_GROUP_LABELS[s] ?? s,
      items: artifacts.filter(it => (it.source.step_id || it.group?.split('/')[0] || '其他') === s),
    }))
    return [
      { key: '0', label: '可视化资产', kind: 'vis' as const, items: saved, subs: assetSubs },
      { key: '1', label: '作业产物', kind: 'vis' as const, items: artifacts, subs: artSubs },
    ]
  }, [domain, monCatalogs, visCatalogs])

  const allItems = useMemo(() => navTree.flatMap(sec => sec.items), [navTree])
  const itemById = useMemo(() => new Map(allItems.map(it => [it.id, it])), [allItems])

  const activeSection = useMemo(() => {
    const topIdx = Number(navKey.split('.')[0])
    const sec = navTree[topIdx] ?? navTree[0]
    if (!sec) return { kind: 'metric' as const, items: [] as CatalogItem[] }
    if (navKey.includes('.')) {
      const sub = sec.subs.find(s => s.key === navKey)
      return { kind: sec.kind, items: sub?.items ?? sec.items }
    }
    return { kind: sec.kind, items: sec.items }
  }, [navTree, navKey])

  const availableCases = useMemo(() => {
    if (activeSection.kind !== 'image') return []
    return [...new Set(activeSection.items.map(imageCase).filter((c): c is string => Boolean(c)))].sort()
  }, [activeSection])

  const availableSteps = useMemo(() => {
    if (activeSection.kind !== 'image') return []
    return [...new Set(activeSection.items.flatMap(it => it.steps ?? (it.step !== undefined ? [it.step] : [])))].sort((a, b) => a - b)
  }, [activeSection])

  const filtered = useMemo(() => {
    return activeSection.items.filter(item => {
      if (query.trim() && !wildcardMatch(query, `${item.name} ${item.group ?? ''} ${fileLabels[item.format ?? ''] ?? ''}`)) return false
      if (where) {
        if (activeSection.kind === 'image' && imageCase(item) !== where) return false
        if (activeSection.kind === 'vis' && visKindLabel(item) !== where) return false
      }
      return true
    })
  }, [activeSection, query, where])

  const pageSize = activeSection.kind === 'metric' ? 20 : 15
  const visible = filtered.slice((page - 1) * pageSize, page * pageSize)

  const allChecked = filtered.length > 0 && filtered.every(it => selectedIds.includes(it.id))
  const someChecked = !allChecked && filtered.some(it => selectedIds.includes(it.id))

  const selectedItems = selectedIds.map(id => itemById.get(id)).filter((it): it is CatalogItem => Boolean(it))
  const selectedMetrics = selectedItems.filter(it => it.type === 'metric-curve')
  const tooMany = combine && selectedMetrics.length > 8

  const toggleItem = (id: string, shift: boolean) => {
    if (singleSelect) {
      setSelectedIds(prev => (prev.includes(id) ? [] : [id]))
      return
    }
    const a = lastId ? filtered.findIndex(x => x.id === lastId) : -1
    const b = filtered.findIndex(x => x.id === id)
    setLastId(id)
    if (shift && a >= 0 && b >= 0) {
      const range = filtered.slice(Math.min(a, b), Math.max(a, b) + 1).map(x => x.id)
      setSelectedIds(prev => [...new Set([...prev, ...range])])
      return
    }
    setSelectedIds(prev => (prev.includes(id) ? prev.filter(x => x !== id) : [...prev, id]))
  }

  const toggleAllCurrent = () => {
    if (singleSelect) return
    const ids = filtered.map(it => it.id)
    setSelectedIds(prev => (allChecked ? prev.filter(id => !ids.includes(id)) : [...new Set([...prev, ...ids])]))
  }

  const finish = (place: boolean) => {
    const out = selectedItems.map(item => {
      if (item.source.kind === 'monitor-image' && step !== undefined) {
        const chosenStep = item.steps?.length
          ? item.steps.reduce((best, s) => (Math.abs(s - step) < Math.abs(best - step) ? s : best), item.steps[0])
          : step
        return { ...item, step: chosenStep, source: { ...item.source, step: chosenStep } }
      }
      return item
    })
    onImport(out, place, combine)
    onClose()
  }

  const warnings: string[] = []
  if (domain === 'mon') {
    if (monCatalogs.metrics?.truncated || monCatalogs.images?.truncated) warnings.push('上游目录达到查询上限，当前显示可读取的部分')
  }

  const sliderIdx = availableSteps.length ? Math.max(0, availableSteps.indexOf(step ?? availableSteps.at(-1)!)) : 0
  const displayStep = availableSteps[sliderIdx] ?? step ?? 0

  const activeCatalog =
    domain === 'mon'
      ? activeSection.kind === 'image'
        ? monCatalogs.images
        : monCatalogs.metrics
      : navKey.startsWith('1')
        ? visCatalogs.artifacts
        : visCatalogs.visualizations

  const catalogAlert =
    activeCatalog && (activeCatalog.state === 'disabled' || activeCatalog.state === 'unavailable')
      ? {
          type: (activeCatalog.state === 'disabled' ? 'info' : 'warning') as 'info' | 'warning',
          text:
            activeCatalog.reason ||
            (activeCatalog.state === 'disabled' ? '当前控制服务未启用此素材来源' : '此素材来源暂不可用，请稍后重试'),
        }
      : null

  return (
    <Modal
      className="browser"
      open={Boolean(domain)}
      centered
      width={1480}
      styles={{ container: { maxWidth: 'calc(100vw - 48px)' } }}
      title={
        <>
          {domain === 'mon' ? '导入过程监控' : '导入可视化资产'}
          <small>
            {formatJobTag(job)} · {domain === 'mon' ? '来自 MLflow' : '来自可视化和作业产物'}
          </small>
        </>
      }
      onCancel={onClose}
      footer={
        <div className="bfoot">
          <div className="chosen">
            {selectedItems.length ? (
              <>
                <b>已选 {selectedItems.length} 项</b>
                {selectedItems.slice(0, 4).map(it => (
                  <Tag
                    key={it.id}
                    closable
                    onClose={e => {
                      e.preventDefault()
                      setSelectedIds(prev => prev.filter(x => x !== it.id))
                    }}
                  >
                    {it.name}
                  </Tag>
                ))}
                {selectedItems.length > 4 && <span>等</span>}
                <Button type="link" size="small" onClick={() => setSelectedIds([])}>
                  清空
                </Button>
              </>
            ) : (
              <span>未选择</span>
            )}
          </div>
          {!singleSelect && selectedMetrics.length > 1 && (
            <Segmented<boolean>
              aria-label="指标成图方式"
              value={combine}
              onChange={setCombine}
              options={[
                { value: false, label: '每项一张图' },
                { value: true, label: '合成一张图' },
              ]}
            />
          )}
          {tooMany && <em>一张图最多 8 项</em>}
          <Button onClick={onClose}>取消</Button>
          {!singleSelect && (
            <Button disabled={!selectedItems.length || tooMany} onClick={() => finish(true)}>
              导入并放入报告
            </Button>
          )}
          <Button type="primary" disabled={!selectedItems.length || tooMany} onClick={() => finish(singleSelect)}>
            {singleSelect ? '确认替换' : '导入到左侧'}
          </Button>
        </div>
      }
    >
      {(error || warnings.length > 0) && (
        <div style={{ marginBottom: 10 }}>
          <Alert type="warning" title={error || warnings.join('；')} />
        </div>
      )}
      <Spin spinning={loading}>
        <div className="bmain">
          {domain === 'vis' ? (
            <div className="asset-tree" aria-label="素材目录">
              <Tree blockNode showLine defaultExpandAll key={navTree.map(s => s.items.length).join('-')}
                fieldNames={{ title: 'label' }} selectedKeys={[navKey]}
                titleRender={node => <span title={node.label}>{node.label}</span>}
                onSelect={(_, info) => { setNavKey(String(info.node.key)); setPage(1); setWhere(undefined) }}
                treeData={navTree.map(section => ({
                  key: section.key, label: section.label + ' (' + section.items.length + ')',
                  children: section.key === '0' ? assetTreeData(section.subs as Branch[]) : section.subs,
                }))} />
            </div>
          ) : (
          <Menu
            mode="inline"
            inlineIndent={12}
            aria-label="素材目录"
            selectedKeys={[navKey]}
            onClick={e => {
              setNavKey(e.key)
              setPage(1)
              setWhere(undefined)
            }}
            items={navTree.flatMap(sec => [
              {
                key: sec.key,
                className: 'top',
                label: (
                  <span className="nv">
                    <b>{sec.label}</b>
                    <em>{sec.items.length.toLocaleString('en-US')}</em>
                  </span>
                ),
              },
              ...sec.subs.map(sub => ({
                key: sub.key,
                className: 'sub',
                label: (
                  <span className="nv">
                    <span>{sub.label}</span>
                    <em>{sub.items.length.toLocaleString('en-US')}</em>
                  </span>
                ),
              })),
            ])}
          />
          )}

          <div className="bright">
            <div className="btools">
              <Input
                allowClear
                prefix={<Search size={15} />}
                aria-label="搜索素材"
                placeholder={activeSection.kind === 'metric' ? '搜索指标，可用 * ，如 case-09*/rel_l2' : domain === 'vis' && navKey === '0' ? '搜索资产、派生对象或格式' : '搜索名称'}
                value={query}
                onChange={e => {
                  setQuery(e.target.value)
                  setPage(1)
                }}
              />
              {activeSection.kind === 'image' && (
                <>
                  {availableCases.length > 0 && (
                    <Select
                      allowClear
                      showSearch
                      placeholder="全部工况"
                      aria-label="工况"
                      value={where}
                      onChange={v => {
                        setWhere(v)
                        setPage(1)
                      }}
                      options={availableCases.map(c => ({ value: c, label: c }))}
                    />
                  )}
                  {availableSteps.length > 1 && (
                    <div className="stepper">
                      <span>步</span>
                      <Slider
                        aria-label="步"
                        min={0}
                        max={availableSteps.length - 1}
                        step={1}
                        value={sliderIdx}
                        onChange={idx => setStep(availableSteps[idx])}
                        tooltip={{ open: false }}
                      />
                      <b>{displayStep}</b>
                    </div>
                  )}
                </>
              )}
              {activeSection.kind === 'vis' && activeSection.items.length > 0 && (
                <Segmented
                  aria-label="按资产类型筛选"
                  value={where ?? '全部'}
                  options={['全部', ...new Set(activeSection.items.map(visKindLabel))]}
                  onChange={value => {
                    setWhere(value === '全部' ? undefined : String(value))
                    setPage(1)
                  }}
                />
              )}
              {!singleSelect && (
                <Checkbox checked={allChecked} indeterminate={someChecked} disabled={!filtered.length} onChange={toggleAllCurrent}>
                  全选 {filtered.length} 项
                </Checkbox>
              )}
            </div>

            {catalogAlert && (
              <Alert
                type={catalogAlert.type}
                showIcon
                title={catalogAlert.text}
                style={{ marginBottom: 10 }}
                action={
                  <Button size="small" onClick={() => setReloadEpoch(v => v + 1)}>
                    重试
                  </Button>
                }
              />
            )}

            <div className={`cards ${activeSection.kind}`}>
              {visible.map(item => {
                const on = selectedIds.includes(item.id)
                if (activeSection.kind === 'metric') {
                  const pts = item.points_count ?? sampledCounts[item.id] ?? item.step
                  return (
                    <button
                      type="button"
                      key={item.id}
                      data-key={item.name}
                      className="card"
                      aria-pressed={on}
                      onClick={e => toggleItem(item.id, e.shiftKey)}
                    >
                      <Checkbox checked={on} tabIndex={-1} />
                      <strong title={item.group ? item.group + ' / ' + item.name : item.name}>{item.name}</strong>
                      <SparkCard
                        api={api}
                        job={job}
                        item={item}
                        onPointsLoaded={count => setSampledCounts(prev => (prev[item.id] ? prev : { ...prev, [item.id]: count }))}
                      />
                      <small>
                        <span>最后值 {formatSci(item.last_value)}</span>
                        <span>{pts !== undefined && pts !== null ? `${Number(pts).toLocaleString('en-US')} 点` : '—'}</span>
                      </small>
                    </button>
                  )
                }

                if (activeSection.kind === 'image') {
                  const imgStep = item.steps?.length
                    ? item.steps.reduce((best, s) => (Math.abs(s - displayStep) < Math.abs(best - displayStep) ? s : best), item.steps[0])
                    : item.step ?? displayStep
                  const parts = item.name.split('/')
                  const prettyTitle = parts.length === 2 && IMAGE_GROUP_LABELS[parts[0]] ? `${parts[1]} ${IMAGE_GROUP_LABELS[parts[0]]}` : item.name
                  return (
                    <button
                      type="button"
                      key={item.id}
                      data-key={item.name}
                      className="card"
                      aria-pressed={on}
                      onClick={e => toggleItem(item.id, e.shiftKey)}
                    >
                      <Checkbox checked={on} tabIndex={-1} />
                      <ThumbCard api={api} job={job} item={item} step={imgStep} fallbackIcon={ImageIcon} />
                      <strong title={item.name}>{prettyTitle}</strong>
                      <small>
                        <span>步 {imgStep}</span>
                        <span>{item.steps?.length || 1} 步</span>
                      </small>
                    </button>
                  )
                }

                const kind = visKindLabel(item)
                const KindIcon = KIND_ICON[kind]
                return (
                  <button
                    type="button"
                    key={item.id}
                    data-key={item.name}
                    data-export-id={item.source.export_id ?? undefined}
                    className="card"
                    aria-pressed={on}
                    onClick={e => toggleItem(item.id, e.shiftKey)}
                  >
                    <Checkbox checked={on} tabIndex={-1} />
                    {kind === '表格' ? (
                      <i className="noimg">
                        <Table2 size={32} strokeWidth={1.25} />
                      </i>
                    ) : (
                      <ThumbCard api={api} job={job} item={item} fallbackIcon={KindIcon} />
                    )}
                    <strong title={item.group ? item.group + ' / ' + item.name : item.name}>{item.name}</strong>
                    {item.tree && <span className="asset-path" title={item.group}>{item.group}</span>}
                    <small>
                      <span className="kd">
                        <KindIcon size={13} />
                        {item.kind === 'slice' ? '切面' : item.kind === 'source' ? '网格' : item.format ? fileLabels[item.format] ?? kind : kind}
                      </span>
                      {item.revision && <span>修订 {item.revision}</span>}
                    </small>
                  </button>
                )
              })}
              {!loading && !filtered.length && (
                <Empty
                  image={Empty.PRESENTED_IMAGE_SIMPLE}
                  description={query || where ? '没有匹配的素材' : catalogAlert ? catalogAlert.text : domain === 'vis' && navKey === '0' ? '暂无工作区资产，可从作业产物选择网格' : '这个作业没有此类素材'}
                />
              )}
            </div>

            <Pagination
              size="small"
              align="end"
              current={page}
              pageSize={pageSize}
              total={filtered.length}
              showSizeChanger={false}
              onChange={setPage}
              showTotal={count => `共 ${count} 项`}
            />
          </div>
        </div>
      </Spin>
    </Modal>
  )
}
