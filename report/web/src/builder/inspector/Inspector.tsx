/** 搭建页右侧属性设置面板（280px）：与设计图 1:1 对齐的控件、宽度分段与操作区。 */
import { useEffect, useMemo, useState } from 'react'
import { Alert, Button, Input, Segmented, Select, Slider, Space, Switch } from 'antd'
import { Copy, Download, RefreshCw, Trash2 } from 'lucide-react'
import type { Catalog, Operation, ReportApi } from '../../api/client'
import type { Element, Job, SourceRef } from '../../api/types'
import { bindingOf, chartSources } from '../../elements/echarts/ChartPicker'
import { ChartSettings } from '../../elements/echarts/ChartSettings'
import { elementDefinition } from '../../elements/registry'
import { downloadSeriesCsv, type Series } from '../../elements/metric-curve/Curve'
import type { ReaderSource } from '../../reader/ElementView'
import { formatJobTag } from '../../theme/theme'
import { pendingOperations, sourceIdentity } from '../state/science'

const TEXT_ONLY_TYPES = new Set(['heading', 'text', 'conclusion', 'cover', 'page-break'])

export function Inspector({
  api,
  reportId,
  elements = [],
  element,
  jobs,
  editable,
  catalogs,
  operations,
  source,
  onPatchElement,
  onChangeJob,
  onChangeCompareJobs,
  onChangeMetricSources,
  onChangeImageStep,
  onDuplicate,
  onRemove,
  onRefreshElement,
  refreshing,
  onReplaceMaterial,
  onReplaceUpload,
  onOperationAction,
  onClearOperation,
  onWarn,
}: {
  api: ReportApi
  elements?: Element[]
  reportId: string | null
  element?: Element
  jobs: Job[]
  editable: boolean
  catalogs: Record<string, Catalog>
  operations: Record<string, Operation>
  source: ReaderSource
  onPatchElement: (id: string, patch: Partial<Element>) => void
  onChangeJob: (element: Element, jobKey: string) => void
  onChangeCompareJobs: (element: Element, jobKeys: string[]) => void
  onChangeMetricSources: (element: Element, sources: SourceRef[]) => void
  onChangeImageStep: (element: Element, step: number) => void
  onDuplicate: (element: Element) => void
  onRemove: (id: string) => void
  refreshing?: boolean
  onRefreshElement: (element: Element) => void
  onReplaceMaterial: (element: Element) => void
  onReplaceUpload: (element: Element) => void
  onOperationAction: (opId: string, action: 'resume' | 'cancel') => void
  onClearOperation: (elementId: string, jobKey: string, opId: string) => void
  onWarn: (msg: string) => void
}) {
  const [downloading, setDownloading] = useState(false)
  const [metricKeys, setMetricKeys] = useState<string[]>([])

  // 指标对比表需要知道所有指标键以配合“更好的方向”整体设置
  useEffect(() => {
    if (!element || element.type !== 'metric-comparison') {
      setMetricKeys([])
      return
    }
    const ids = Object.values(element.snapshots ?? {})
    if (!ids.length) {
      setMetricKeys([])
      return
    }
    let active = true
    void Promise.all(ids.map(id => source.load(id)))
      .then(snaps => {
        if (!active) return
        const keys = [
          ...new Set(
            snaps.flatMap(snap =>
              Array.isArray(snap.data.metrics)
                ? (snap.data.metrics as Record<string, unknown>[]).map(m =>
                    [m.source, m.call_path, m.case, m.key, m.unit]
                      .filter(v => v !== undefined && v !== null && v !== '')
                      .join(' / '),
                  )
                : [],
            ),
          ),
        ]
        setMetricKeys(keys)
      })
      .catch(() => {
        if (active) setMetricKeys([])
      })
    return () => {
      active = false
    }
  }, [element?.id, element?.type, JSON.stringify(element?.snapshots), source])

  const metricOptions = useMemo(() => {
    const items = catalogs.metrics?.items ?? []
    const existing = (element?.sources ?? []).filter(s => s.kind === 'metric')
    const map = new Map<string, { value: string; label: string; source: SourceRef }>()
    for (const item of items) {
      const id = sourceIdentity(item.source)
      map.set(id, { value: id, label: item.name, source: item.source })
    }
    for (const src of existing) {
      const id = sourceIdentity(src)
      if (!map.has(id)) map.set(id, { value: id, label: src.key || id, source: src })
    }
    return [...map.values()]
  }, [catalogs.metrics, element?.sources])

  const imageSteps = useMemo(() => {
    if (!element || element.type !== 'image' || element.sources?.[0]?.kind !== 'monitor-image') return []
    const target = element.sources[0]
    const matched = catalogs.images?.items.find(it => sourceIdentity(it.source, false) === sourceIdentity(target, false))
    return matched?.steps ?? (target.step !== undefined ? [target.step] : [])
  }, [catalogs.images, element])

  if (!element) {
    return (
      <aside className="prop" aria-label="元素设置">
        <p className="none">选中元素后在这里设置</p>
      </aside>
    )
  }

  const def = elementDefinition(element.type)
  const settings = element.settings ?? {}
  const CustomSettings = def?.Settings
  const isTextOnly = TEXT_ONLY_TYPES.has(element.type)
  const isCurve = element.type === 'metric-curve' || element.type === 'curve-overlay'
  const chart = element.type==='echarts'
  const chartMetric = chart && (settings.binding==='metric-curve' || settings.binding==='curve-overlay')
  const isCompare = def?.scope === 'compare' || chartMetric
  const isMonitorImage = element.type === 'image' && element.sources?.[0]?.kind === 'monitor-image'
  const range = settings.range as { x?: [number, number]; y?: [number, number] } | undefined

  const jobOptions = [...new Set([...jobs.map(j => j.key), ...(element.jobs ?? [])])].map(key => {
    const job = jobs.find(j => j.key === key)
    return {
      value: key,
      label: job ? formatJobTag(job) : String((settings.job_labels as Record<string, string> | undefined)?.[key] ?? key),
    }
  })

  const activeOps = Object.entries(pendingOperations(element))
    .map(([jobKey, opId]) => ({ jobKey, op: operations[opId] }))
    .filter(item => Boolean(item.op))

  const handleDownloadCsv = async () => {
    const snapIds = (element.jobs ?? []).map(k => element.snapshots?.[k]).filter((id): id is string => Boolean(id))
    if (!snapIds.length) {
      onWarn('暂无已固化的曲线原始数据')
      return
    }
    setDownloading(true)
    try {
      const snaps = await Promise.all(snapIds.map(id => source.load(id)))
      const series: Series[] = snaps.flatMap((snap, idx) => {
        const prefix =
          element.type === 'curve-overlay'
            ? `${jobOptions.find(o => o.value === element.jobs?.[idx])?.label ?? element.jobs?.[idx]} · `
            : ''
        return ((snap.data.series as Series[]) ?? []).map(line => ({ ...line, key: prefix + line.key }))
      })
      downloadSeriesCsv(String(settings.title || 'metrics'), series)
    } catch {
      onWarn('读取原始数据失败')
    } finally {
      setDownloading(false)
    }
  }

  const currentMetricValues = (element.sources ?? []).filter(s => s.kind === 'metric').map(s => sourceIdentity(s))
  const currentStep = element.sources?.[0]?.step ?? imageSteps.at(-1) ?? 0
  const currentStepIdx = imageSteps.length ? Math.max(0, imageSteps.indexOf(currentStep)) : 0
  const widthValue = element.layout?.w ?? 6
  const widthChoice = [4, 6, 8, 12].includes(widthValue) ? widthValue : undefined

  return (
    <aside className="prop" aria-label="元素设置">
      <div className="prop-head">
        <h3>{def?.name ?? element.type}</h3>
        {editable && Boolean(element.sources?.length) && (
          <Button
            type="text"
            size="small"
            loading={refreshing}
            disabled={refreshing}
            aria-label="刷新科学数据"
            title="刷新科学数据"
            icon={<RefreshCw size={14} />}
            onClick={() => onRefreshElement(element)}
            style={{ color: 'var(--muted)' }}
          />
        )}
      </div>

      {!isTextOnly && (
        <label>
          标题
          <Input
            key={element.id + String(settings.title)}
            maxLength={200}
            aria-label="元素标题"
            onPressEnter={event => { if (!event.nativeEvent.isComposing) event.currentTarget.blur() }}
            defaultValue={String(settings.title ?? '')}
            disabled={!editable}
            onBlur={event => {
              const title = event.target.value.trim()
              if (!title) event.target.value = String(settings.title ?? '')
              if (title && title !== String(settings.title ?? '')) {
                onPatchElement(element.id, { settings: { ...settings, title, customTitle: true } })
              }
            }}
          />
        </label>
      )}

      {chart && <label>数据来源
        <Select aria-label="替换图表快照" disabled={!editable || refreshing} value="current"
          options={[{value:'current',label:'当前绑定 · '+(element.sources?.map(s=>s.key||s.path||s.kind).join('、')||'快照')},
            ...chartSources(elements).filter(e=>e.id!==element.id).map(e=>({value:'el:'+e.id,label:'快照 · '+(e.settings?.title||e.type)}))]}
          onChange={v=>{
            const src=chartSources(elements).find(e=>'el:'+e.id===v)
            if(src)onPatchElement(element.id,{jobs:src.jobs,sources:src.sources,snapshots:src.snapshots,
              settings:{...settings,binding:bindingOf(src),job_labels:src.settings?.job_labels,columnX:src.settings?.columnX,
                columnsY:src.settings?.columnsY,extent:undefined,metrics:src.settings?.metrics,step_range:src.settings?.step_range,
                operation_ids:{},operation_id:undefined,refreshTarget:undefined,option:undefined,y:'linear',title:settings.customTitle?settings.title:src.settings?.title||settings.title}})
          }}/>
      </label>}
      {chart && <ChartSettings key={element.id} element={element} source={source} onChange={settings=>onPatchElement(element.id,{settings})}/>}
      {def && def.jobMax === 1 && (
        <label>
          作业
          <Select
            aria-label="元素作业"
            disabled={!editable || refreshing}
            value={element.jobs?.[0]}
            options={jobOptions}
            onChange={key => onChangeJob(element, key)}
          />
        </label>
      )}

      {isCompare && def && (
        <label>
          {chart ? '对比作业' : '作业（第一个为基准）'}
          <Select
            mode="multiple"
            maxCount={def.jobMax}
            aria-label="元素作业"
            disabled={!editable || refreshing}
            value={element.jobs ?? []}
            options={jobOptions}
            onChange={keys => {
              if (keys.length < def.jobMin) {
                onWarn(`至少选择 ${def.jobMin} 个作业`)
                return
              }
              onChangeCompareJobs(element, keys)
            }}
          />
        </label>
      )}

      {(isCurve || chartMetric) && (
        <label>
          {chartMetric ? '更换上游指标（重新取数）' : element.type === 'curve-overlay' ? '指标' : '指标（可多选）'}
          <Select
            showSearch
            mode={element.type === 'curve-overlay' ? undefined : 'multiple'}
            maxCount={element.type === 'metric-curve' || chartMetric ? 8 : undefined}
            maxTagCount={4}
            aria-label="指标"
            disabled={!editable || refreshing}
            value={element.type === 'curve-overlay' ? currentMetricValues[0] : currentMetricValues}
            options={metricOptions.map(o => ({ value: o.value, label: o.label }))}
            onChange={val => {
              const ids = Array.isArray(val) ? val : val ? [val] : []
              if (!ids.length) return
              const nextSources = ids
                .map(id => metricOptions.find(o => o.value === id)?.source)
                .filter((s): s is SourceRef => Boolean(s))
              if (nextSources.length) onChangeMetricSources(element, nextSources)
            }}
          />
        </label>
      )}

      {isCurve && (
        <>
          <label>
            平滑
            <Slider
              aria-label="平滑"
              key={element.id}
              min={0}
              max={0.99}
              step={0.01}
              disabled={!editable}
              defaultValue={Number(settings.smooth ?? 0)}
              onChangeComplete={smooth => onPatchElement(element.id, { settings: { ...settings, smooth } })}
            />
          </label>
          <div className="row">
            <span>纵轴用对数</span>
            <Switch
              size="small"
              aria-label="纵轴用对数"
              disabled={!editable}
              checked={settings.y !== 'linear'}
              onChange={log =>
                onPatchElement(element.id, {
                  settings: { ...settings, y: log ? 'log' : 'linear', range: undefined },
                })
              }
            />
          </div>
          <div className="row">
            <span>显示范围</span>
            {range?.x ? (
              <span>
                步 {Math.round(range.x[0]).toLocaleString('en-US')}–{Math.round(range.x[1]).toLocaleString('en-US')}
              </span>
            ) : (
              <span>全部</span>
            )}
          </div>
          <p className="tipline">在图上拖框放大，双击还原</p>
        </>
      )}

      {isMonitorImage && imageSteps.length > 1 && (
        <label>
          步 {currentStep}
          <Slider
            aria-label="图像步"
            key={element.id + ':' + currentStep}
            min={0}
            max={imageSteps.length - 1}
            step={1}
            disabled={!editable}
            defaultValue={currentStepIdx}
            tooltip={{ formatter: idx => (idx !== undefined ? `步 ${imageSteps[idx]}` : '') }}
            onChangeComplete={idx => {
              const targetStep = imageSteps[idx]
              if (targetStep !== undefined && targetStep !== null && targetStep !== currentStep) onChangeImageStep(element, targetStep)
            }}
          />
        </label>
      )}

      {element.type === 'parameter-diff' && (
        <div className="row">
          <span>只显示不同的参数</span>
          <Switch
            size="small"
            aria-label="只显示不同的参数"
            disabled={!editable}
            checked={settings.only_diff !== false}
            onChange={v => onPatchElement(element.id, { settings: { ...settings, only_diff: v } })}
          />
        </div>
      )}

      {element.type === 'metric-comparison' && (
        <label>
          更好的方向
          <Segmented<'down' | 'up' | 'none'>
            block
            disabled={!editable}
            value={(settings.goal as 'down' | 'up' | 'none') ?? 'down'}
            options={[
              { value: 'down', label: '越小' },
              { value: 'up', label: '越大' },
              { value: 'none', label: '不标' },
            ]}
            onChange={goal => {
              const directions = Object.fromEntries(metricKeys.map(k => [k, goal]))
              onPatchElement(element.id, { settings: { ...settings, goal, directions } })
            }}
          />
        </label>
      )}

      <label>
        宽度
        <Segmented<number>
          block
          disabled={!editable}
          value={widthChoice as number}
          options={[
            { label: '1/3', value: 4 },
            { label: '1/2', value: 6 },
            { label: '2/3', value: 8 },
            { label: '全宽', value: 12 },
          ]}
          onChange={w =>
            onPatchElement(element.id, {
              layout: {
                x: Math.min(element.layout?.x ?? 0, 12 - w),
                y: element.layout?.y ?? 0,
                w,
                h: element.layout?.h ?? 8,
              },
            })
          }
        />
      </label>

      {!isTextOnly && (
        <>
          <div className="row">
            <span>显示标题</span>
            <Switch
              size="small"
              aria-label="显示标题"
              disabled={!editable}
              checked={settings.showTitle !== false}
              onChange={showTitle => onPatchElement(element.id, { settings: { ...settings, showTitle } })}
            />
          </div>
          <div className="row">
            <span>显示来源</span>
            <Switch
              size="small"
              aria-label="显示来源"
              disabled={!editable}
              checked={settings.showSource !== false}
              onChange={showSource => onPatchElement(element.id, { settings: { ...settings, showSource } })}
            />
          </div>
        </>
      )}

      {CustomSettings && <CustomSettings element={element} onChange={next => onPatchElement(element.id, { settings: next })} />}

      {isCurve && (
        <Button block loading={downloading} icon={<Download size={14} />} onClick={() => void handleDownloadCsv()}>
          下载原始数据
        </Button>
      )}

      {editable && (
        <div className="acts">
          <Button icon={<Copy size={14} />} onClick={() => onDuplicate(element)}>
            复制
          </Button>
          <Button danger icon={<Trash2 size={14} />} onClick={() => onRemove(element.id)}>
            删除
          </Button>
        </div>
      )}

      {editable && (['upload-image', 'upload-video', 'image', 'table', 'visualization', 'scene3d', 'video'].includes(element.type) || activeOps.length > 0) && (
        <div className="prop-extra">
          {['upload-image', 'upload-video'].includes(element.type) && (
            <Button size="small" block onClick={() => onReplaceUpload(element)}>
              替换上传素材
            </Button>
          )}
          {['image', 'table', 'visualization', 'scene3d', 'video'].includes(element.type) && (
            <Button size="small" block onClick={() => onReplaceMaterial(element)}>
              重新选择素材
            </Button>
          )}
          {activeOps.map(({ jobKey, op }) => (
            <Alert
              key={op.id}
              type={['failed', 'needs_login', 'interrupted', 'canceled'].includes(op.status) ? 'warning' : 'info'}
              title={
                (jobOptions.find(o => o.value === jobKey)?.label || jobKey) +
                ' · ' +
                ({
                  queued: '排队中',
                  running: '正在固化',
                  needs_login: '登录已过期，请重新登录后续取',
                  succeeded: '固化完成',
                  failed: '固化失败',
                  interrupted: '操作被中断，可以续取',
                  canceled: '已取消',
                }[op.status] ?? op.status)
              }
              description={
                <Space wrap size={4}>
                  {op.error_code && <span>{op.error_code}</span>}
                  {reportId && ['failed', 'needs_login', 'interrupted'].includes(op.status) && (
                    <Button size="small" onClick={() => onOperationAction(op.id, 'resume')}>
                      续取
                    </Button>
                  )}
                  {!['queued', 'running', 'succeeded'].includes(op.status) && (
                    <Button size="small" onClick={() => onClearOperation(element.id, jobKey, op.id)}>
                      结束
                    </Button>
                  )}
                  {reportId && ['queued', 'running'].includes(op.status) && (
                    <Button size="small" onClick={() => onOperationAction(op.id, 'cancel')}>
                      取消
                    </Button>
                  )}
                </Space>
              }
            />
          ))}
        </div>
      )}
    </aside>
  )
}
