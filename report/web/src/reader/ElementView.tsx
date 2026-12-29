/** 编辑与阅读共用的真实内容显示，不在渲染时请求上游科学数据。 */
import { lazy, Suspense, useEffect, useState } from 'react'
import { Alert, Button, Empty, Slider, Spin, Table } from 'antd'
import type { ReportApi, Snapshot } from '../api/client'
import { pendingOperations } from '../builder/state/science'
import type { Element, Job } from '../api/types'
import { EChartsElement } from '../elements/echarts/EChartsElement'
import { Curve, type CurveSettings, type Series } from '../elements/metric-curve/Curve'
import { EnvironmentFacts, StepFacts } from './RunFacts'
import { plain } from './contents'
import { Text } from '../elements/text/Text'
import { StudioView } from '../studio-embed/StudioView'
import { elementDefinition } from '../elements/registry'
import { JOB_COLORS, formatDuration, formatJobTag, formatSci, formatShortTime } from '../theme/theme'

/** 三维依赖只在存在此类元素时才下载。 */
const Scene = lazy(() => import('../elements/scene3d/Scene').then(module => ({ default: module.Scene })))

export interface ReaderSource {
  load(id: string, signal?: AbortSignal): Promise<Snapshot>
  file(snapshot: string, name: string): string
  studioPage?: string
}

/** 在线读取始终通过报告权限路径，离线阅读器可注入内嵌资源。 */
export function onlineSource(api: ReportApi, reportId: string): ReaderSource {
  return {
    load: (id, signal) => api.snapshotData(reportId, id, signal),
    file: (snapshot, name) => api.fileUrl(reportId, snapshot, name),
  }
}

const KPI_LABEL_MAP: Record<string, string> = {
  'train/loss': '最终训练损失',
  'val/loss': '最终验证损失',
  'val/min_loss': '最低验证损失',
  'val/rel_l2': '相对 L2 误差',
  'train/epochs': '训练轮数',
}

function sourcePrefix(element: Element, data: Record<string, unknown>, provenance: Record<string, unknown>): string {
  if (element.type==='echarts') return data.kind==='table'?'数据表':'MLflow · 固定快照'
  const def = elementDefinition(element.type)
  if (data.kind === 'parameters' || data.kind === 'workflow-canvas') {
    return provenance.document_source === 'revision' ? 'Control · 固定修订 r' + provenance.revision : 'Control · 编译文档'
  }
  if (data.kind === 'yaml') return 'Control · 编译 YAML'
  if (element.type === 'image') {
    if (provenance.tracking_run_id || element.sources?.[0]?.kind === 'monitor-image') {
      const step = data.step ?? element.sources?.[0]?.step
      return `MLflow${step !== undefined && step !== null ? ` 步 ${step}` : ''}`
    }
    return '作业产物'
  }
  return def?.fromLabel || 'Control'
}

/** 只在快照身份改变时加载；图表移动和纯显示设置不重新取数。 */
/** 多帧 PNG 序列回放器：不发起网络请求，仅在已固化快照的本地文件清单间切换。 */
function SequenceView({
  snapshotId,
  files,
  source,
  alt,
}: {
  snapshotId: string
  files: { name: string; media_type: string }[]
  source: ReaderSource
  alt: string
}) {
  const [index, setIndex] = useState(0)
  const safeIndex = Math.max(0, Math.min(files.length - 1, index))
  const current = files[safeIndex]
  return (
    <div className="report-sequence">
      <img className="report-image" src={source.file(snapshotId, current.name)} alt={`${alt}（第 ${safeIndex + 1} 帧）`} draggable={false} />
      <div className="report-sequence-bar">
        <Button size="small" disabled={safeIndex <= 0} onClick={() => setIndex(v => Math.max(0, v - 1))}>
          上一帧
        </Button>
        <Slider
          aria-label="序列帧"
          min={0}
          max={files.length - 1}
          step={1}
          value={safeIndex}
          onChange={setIndex}
          tooltip={{ open: false }}
        />
        <Button size="small" disabled={safeIndex >= files.length - 1} onClick={() => setIndex(v => Math.min(files.length - 1, v + 1))}>
          下一帧
        </Button>
        <span className="report-sequence-count">
          第 {safeIndex + 1} / {files.length} 帧
        </span>
      </div>
    </div>
  )
}

export function ElementView({
  element,
  jobs = [],
  source,
  headings = [],
  editable = false,
  onSettings,
}: {
  element: Element
  jobs?: Job[]
  source: ReaderSource
  headings?: { id: string; title: string }[]
  editable?: boolean
  onSettings?: (settings: Record<string, unknown>) => void
}) {
  const [snapshots, setSnapshots] = useState<Snapshot[]>([])
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(false)

  const orderedKeys = [
    ...(element.jobs ?? []).filter(key => element.snapshots?.[key]),
    ...Object.keys(element.snapshots ?? {}).filter(key => !element.jobs?.includes(key)),
  ]
  const ids = orderedKeys.map(key => element.snapshots![key])

  useEffect(() => {
    const controller = new AbortController()
    setError('')
    setSnapshots([])
    setLoading(false)
    if (!ids.length) return () => controller.abort()
    setLoading(true)
    void Promise.all(ids.map(id => source.load(id, controller.signal)))
      .then(
        values => {
          if (!controller.signal.aborted) setSnapshots(values)
        },
        err => {
          if (!controller.signal.aborted) setError(err instanceof Error ? err.message : '读取快照失败')
        },
      )
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false)
      })
    return () => controller.abort()
  }, [source, ids.join('|')])

  const settings = element.settings ?? {}
  const snapshot = snapshots[0]
  const data = snapshot?.data
  const CustomView = elementDefinition(element.type)?.View

  if (CustomView) {
    return (
      <div className="report-element-content" data-snapshot-ready={!loading && !error && snapshots.length === ids.length ? 'true' : undefined}>
        {error ? <Alert type="error" title={error} /> : loading ? <Spin /> : <CustomView element={element} snapshots={snapshots} source={source} editable={editable} onSettings={onSettings} />}
      </div>
    )
  }

  if (['heading', 'text', 'conclusion', 'cover'].includes(element.type)) {
    return (
      <div className={`report-content-${element.type}`} data-snapshot-ready={!ids.length || snapshots.length === ids.length ? 'true' : undefined}>
        <Text
          content={settings.content}
          editable={editable}
          plain={element.type === 'heading' || element.type === 'cover'}
          onChange={content => onSettings?.({ ...settings, content, ...(element.type === 'heading' ? { title: plain(content) } : {}) })}
        />
        {Array.isArray(settings.citations) && (
          <details style={{ marginTop: 6, fontSize: 12, color: 'var(--muted)' }}>
            <summary>科学证据（{settings.citations.length}）</summary>
            <ul>
              {(settings.citations as { evidence_id: string; snapshot_id: string; pointer: string; value: unknown; unit?: string }[]).map((citation, index) => (
                <li id={'evidence-' + citation.evidence_id} key={index}>
                  {String(citation.value)} {citation.unit} · {String(snapshots.find(s => s.id === citation.snapshot_id)?.provenance.run_id ?? citation.snapshot_id)} · {citation.pointer}
                </li>
              ))}
            </ul>
          </details>
        )}
      </div>
    )
  }

  if (element.type === 'page-break') return <div className="report-page-break"><span>分页符</span></div>
  if (element.type === 'toc') {
    return (
      <nav className="report-toc">
        {headings.length ? headings.map(entry => <a key={entry.id} href={'#' + entry.id}>{entry.title}</a>) : <span style={{ color: 'var(--muted)', fontSize: 13 }}>报告中暂无标题</span>}
      </nav>
    )
  }
  if (loading) return <div className="report-element-loading"><Spin description="读取固化内容" /></div>
  if (error) return <Alert type="error" title={error} />
  if (!data || !snapshot) {
    return (
      <Empty
        image={Empty.PRESENTED_IMAGE_SIMPLE}
        description={
          settings.template_missing_source
            ? '模板不携带原任务的媒体或可视化，请为目标作业重新选择素材或上传'
            : Object.keys(pendingOperations(element)).length
              ? '正在固化所选数据…'
              : '此元素尚未关联已完成的科学素材'
        }
      />
    )
  }

  const run = data.run as Record<string, unknown> | undefined
  const provenance = snapshot.provenance
  const jobByKey = new Map(jobs.map(j => [j.key, j]))
  const showSource = settings.showSource !== false && !['key-metrics', 'job-info'].includes(element.type)

  const jobTagForKey = (key: string, prov: Record<string, unknown>) => {
    const j = jobByKey.get(key)
    if (j) return formatJobTag(j)
    const label = (settings.job_labels as Record<string, string> | undefined)?.[key]
    if (label) return label
    const ver = String(prov.version_id ?? '')
    const name = String(prov.job_name || prov.run_id || '')
    return ver && name ? `${ver} · ${name}` : ver || name || key
  }

  const runningSuffix =
    provenance.status && !['succeeded', 'failed', 'canceled', 'completed', 'FINISHED'].includes(String(provenance.status))
      ? ` · 数据截至 ${formatShortTime(String(provenance.captured_at ?? ''))}`
      : ''

  const sourceLine =
    snapshots.length > 1
      ? `来源：${sourcePrefix(element, data, provenance)} · ${snapshots.map((item, idx) => (element.type === 'echarts' ? String.fromCharCode(65 + idx) + ' · ' : '') + jobTagForKey(orderedKeys[idx], item.provenance)).join('、')}`
      : `来源：${sourcePrefix(element, data, provenance)}${orderedKeys[0] ? ` · ${jobTagForKey(orderedKeys[0], provenance)}` : ''}${runningSuffix}`

  let content: React.ReactNode
  if (element.type === 'echarts') {
    content = element.jobs?.some(k=>!element.snapshots?.[k])
      ? <div className="missing-fact"><strong>等待所有作业的数据</strong></div>
      : <EChartsElement snapshots={snapshots} settings={settings} change={onSettings}
      labels={snapshots.map((snap,i)=>jobTagForKey(orderedKeys[i],snap.provenance))} />
  } else if (element.type === 'curve-overlay') {
    const colors = (settings.job_colors as Record<string, string> | undefined) ?? {}
    const overlayMetric = (snapshots[0]?.data.series as Series[] | undefined)?.[0]?.key ?? element.sources?.[0]?.key ?? ''
    const series = snapshots.flatMap((snap, idx) => {
      const key = orderedKeys[idx]
      const job = jobByKey.get(key)
      const label = jobTagForKey(key, snap.provenance)
      const color = job?.color ?? colors[key] ?? JOB_COLORS[idx % JOB_COLORS.length]
      return ((snap.data.series as Series[]) ?? []).map(line => ({ ...line, key: label, color }))
    })
    content = (
      <Curve
        series={series}
        overlayMetric={overlayMetric}
        settings={settings as CurveSettings}
        onChange={onSettings ? value => onSettings({ ...settings, ...value }) : undefined}
      />
    )
  } else if (['parameter-diff', 'workflow-diff', 'change-list', 'yaml-diff', 'metric-comparison'].includes(element.type)) {
    content = (
      <StudioView
        view={element.type}
        data={{
          columns: snapshots.map((snap, idx) => ({
            id: orderedKeys[idx],
            label: jobTagForKey(orderedKeys[idx], snap.provenance),
            data: snap.data,
            provenance: snap.provenance,
          })),
          settings,
        }}
        offlinePage={source.studioPage}
      />
    )
  } else if (data.kind === 'metric-curve') {
    const series = ((data.series as Series[]) ?? []).map((line, idx) => ({
      ...line,
      color: line.color ?? JOB_COLORS[idx % JOB_COLORS.length],
    }))
    content = (
      <Curve
        series={series}
        settings={settings as CurveSettings}
        onChange={onSettings ? value => onSettings({ ...settings, ...value }) : undefined}
      />
    )
  } else if (data.kind === 'scene3d') {
    content = (
      <Suspense fallback={<Spin />}>
        <Scene snapshot={snapshot} source={source} settings={settings} onChange={onSettings} />
      </Suspense>
    )
  } else if (data.kind === 'job-info' && run) {
    const job = orderedKeys[0] ? jobByKey.get(orderedKeys[0]) : undefined
    const computedDuration =
      typeof run.duration_seconds === 'number'
        ? run.duration_seconds
        : run.started_at && run.finished_at
          ? Math.max(0, (Date.parse(String(run.finished_at)) - Date.parse(String(run.started_at))) / 1000)
          : null
    const facts = [
      ['版本', job?.version_id || String(provenance.version_id ?? '—'), false],
      ['作业 ID', String(run.id ?? '—'), true],
      ['提交时间', formatShortTime(String(run.submitted_at ?? run.created_at ?? '')), false],
      ['用时', formatDuration(Number.isFinite(computedDuration ?? NaN) ? computedDuration : null), false],
    ] as const
    content = (
      <div className="kpis">
        {facts.map(([label, val, mono]) => (
          <div key={label}>
            <span>{label}</span>
            <strong className={mono ? 'mono-val' : undefined}>{val}</strong>
          </div>
        ))}
      </div>
    )
  } else if (data.kind === 'steps' && run) {
    content = <StepFacts run={run} data={data} />
  } else if (data.kind === 'key-metrics') {
    const rows = (data.metrics as Record<string, unknown>[]) ?? []
    const warnUnavailable =
      data.source_states && Object.values(data.source_states as Record<string, { state: string }>).some(v => v.state === 'unavailable')
    // 核心关键指标少于等于 6 项时采用设计图中的横向 KPI 大数字排版；更多项时保留表格
    const topKpis = rows.slice(0, 6)
    content = (
      <>
        {warnUnavailable && <Alert type="warning" title="部分指标来源暂不可用；下表只包含已取得的数值" style={{ marginBottom: 6 }} />}
        {rows.length <= 6 ? (
          <div className="kpis report-table-screen">
            {topKpis.map((row, idx) => {
              const key = String(row.key ?? '')
              const val = typeof row.value === 'number' ? formatSci(row.value) : String(row.value ?? '—')
              const unit = row.unit ? ` ${row.unit}` : ''
              return (
                <div key={key + idx}>
                  <span>{KPI_LABEL_MAP[key] ?? key}</span>
                  <strong>{val}{unit}</strong>
                </div>
              )
            })}
          </div>
        ) : (
          <div className="tablewrap report-table-screen">
            <table>
              <thead>
                <tr>
                  <th>指标</th>
                  <th>值</th>
                  <th>单位</th>
                  <th>来源步骤</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((row, idx) => (
                  <tr key={idx}>
                    <td>{String(row.key ?? '')}</td>
                    <td>{typeof row.value === 'number' ? formatSci(row.value) : String(row.value ?? '—')}</td>
                    <td>{String(row.unit ?? '—')}</td>
                    <td>{String(row.call_path ?? '—')}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        <table className="report-table-print">
          <thead>
            <tr>
              {['指标', '值', '单位', '来源步骤', '来源'].map(name => <th key={name}>{name}</th>)}
            </tr>
          </thead>
          <tbody>
            {rows.map((row, index) => (
              <tr key={index}>
                {[row.key, row.value, row.unit, row.call_path, row.source === 'evaluation_artifact' ? '评估metrics.json' : 'MLflow最后值'].map((value, column) => (
                  <td key={column}>{String(value ?? '—')}</td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </>
    )
  } else if (data.kind === 'environment') {
    content = <EnvironmentFacts env={(data.environment ?? {}) as Record<string, unknown>} />
  } else if (data.kind === 'yaml') {
    const yaml = String((data.compilation as Record<string, unknown>)?.awf_yaml ?? '')
    const state = String((data.compilation as Record<string, unknown>)?.yaml_state ?? '')
    const errors: Record<string,string> = { invalid: 'YAML 无法安全解析', mismatch: '编译原文摘要不匹配', unverified: '缺少原文摘要，暂不展示' }
    // 旧快照把空字符串经 YAML 序列化为 null 和文档结束标记。
    content = yaml.trim() && !/^null\s*\.\.\.$/.test(yaml.trim())
      ? <>{state === 'verified' && <div className="env-note">编译原文摘要已核验 · 脱敏展示</div>}<pre className="report-code">{yaml}</pre></>
      : <div className="missing-fact"><strong>{errors[state] ?? '未保存 YAML 原文'}</strong><span>请选用保留编译文件的作业。</span></div>
  } else if (data.kind === 'workflow-canvas' || data.kind === 'parameters') {
    const nodes = (data.compilation as { document?: { nodes?: unknown[] } })?.document?.nodes
    const params = data.kind === 'parameters'
    content = Array.isArray(nodes) && nodes.length
      ? <StudioView view={params ? 'parameters' : 'workflow'} data={data.compilation} offlinePage={source.studioPage} />
      : <div className="missing-fact"><strong>{params ? '没有可展示的节点参数' : '未保存工作流节点'}</strong>
          <span>{params ? '参数表从固定工作流的节点读取。' : '该作业的工作流记录为空。请选用保留工作流的作业。'}</span></div>
  } else if (data.kind === 'table') {
    const columns = (data.columns ?? []) as string[]
    const rows = (data.rows ?? []) as unknown[][]
    content = (
      <>
        <Table
          className="report-table-screen"
          size="small"
          scroll={{ x: 'max-content' }}
          dataSource={rows.map((values, id) => ({ id, values }))}
          rowKey="id"
          columns={columns.map((title, index) => ({ title, key: String(index), render: (_, row) => String(row.values[index] ?? '—') }))}
          pagination={{ pageSize: 20, showSizeChanger: false, hideOnSinglePage: true }}
        />
        <table className="report-table-print">
          <thead>
            <tr>{columns.map((name, index) => <th key={index}>{name}</th>)}</tr>
          </thead>
          <tbody>
            {rows.map((row, index) => (
              <tr key={index}>{row.map((value, col) => <td key={col}>{String(value ?? '—')}</td>)}</tr>
            ))}
          </tbody>
        </table>
        {data.note && <small style={{ color: 'var(--muted)', fontSize: 11 }}>{String(data.note)}</small>}
      </>
    )
  } else if (data.kind === 'json-result' || data.kind === 'text-result') {
    content = <pre className="report-code">{data.kind === 'json-result' ? JSON.stringify(data.value, null, 2) : String(data.text)}</pre>
  } else if (Array.isArray(data.files) && data.files.length) {
    const file = data.files[0] as { name: string; media_type: string }
    const url = source.file(snapshot.id, file.name)
    content =
      data.kind === 'video' ? (
        <>
          <video
            className="report-video"
            controls
            preload="metadata"
            poster={data.poster ? source.file(snapshot.id, String(data.poster)) : undefined}
            loop={Boolean(settings.loop)}
            muted={Boolean(settings.muted)}
            onLoadedMetadata={event => {
              event.currentTarget.currentTime = Math.min(Number(settings.time ?? 0), event.currentTarget.duration || 0)
              event.currentTarget.volume = Math.max(0, Math.min(1, Number(settings.volume ?? 1)))
            }}
            onPause={event => onSettings?.({ ...settings, time: event.currentTarget.currentTime })}
            onSeeked={event => onSettings?.({ ...settings, time: event.currentTarget.currentTime })}
            onVolumeChange={event => onSettings?.({ ...settings, volume: event.currentTarget.volume, muted: event.currentTarget.muted })}
          >
            <source src={url} type={file.media_type} />
            当前浏览器无法播放此编码
          </video>
          {data.poster && <img className="report-video-poster" src={source.file(snapshot.id, String(data.poster))} alt="视频封面" />}
          <small style={{ color: 'var(--muted)', fontSize: 11 }}>
            视频 · {String((data.metadata as Record<string, unknown>)?.codec ?? file.media_type)}
            {(data.metadata as Record<string, unknown>)?.duration ? ` · ${Number((data.metadata as Record<string, unknown>).duration).toFixed(1)} 秒` : ''}
          </small>
        </>
      ) : data.sequence && data.files.length > 1 ? (
        <SequenceView
          snapshotId={snapshot.id}
          files={data.files as { name: string; media_type: string }[]}
          source={source}
          alt={String(settings.title ?? '科学可视化序列')}
        />
      ) : (
        <img className="report-image" src={url} alt={String(settings.title ?? '科学可视化结果')} draggable={false} />
      )
  } else {
    content = <Alert type="warning" title="当前版本不能显示此类快照，原始引用仍保留" />
  }

  return (
    <div className="report-element-content" data-snapshot-ready="true">
      {content}
      {showSource && <footer className="report-source">{sourceLine}</footer>}
    </div>
  )
}
