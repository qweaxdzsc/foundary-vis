/** 编辑与阅读共用的真实内容显示，不在渲染时请求上游科学数据。 */
import { lazy, Suspense, useEffect, useState } from 'react'
import { Alert, Empty, Spin, Table, Typography } from 'antd'
import type { ReportApi, Snapshot } from '../api/client'
import { pendingOperations } from '../builder/state/science'
import type { Element } from '../api/types'
import { Curve, type CurveSettings, type Series } from '../elements/metric-curve/Curve'
import { Text } from '../elements/text/Text'
import { StudioView } from '../studio-embed/StudioView'
import { elementDefinition } from '../elements/registry'

/** 三维依赖只在存在此类元素时才下载。 */
const Scene = lazy(() => import('../elements/scene3d/Scene').then(module => ({ default: module.Scene })))

export interface ReaderSource { load(id: string, signal?: AbortSignal): Promise<Snapshot>; file(snapshot: string, name: string): string; studioPage?: string }

/** 在线读取始终通过报告权限路径，离线阅读器可注入内嵌资源。 */
export function onlineSource(api: ReportApi, reportId: string): ReaderSource {
  return { load: (id, signal) => api.snapshotData(reportId, id, signal), file: (snapshot, name) => api.fileUrl(reportId, snapshot, name) }
}

/** 只在快照身份改变时加载；图表移动和纯显示设置不重新取数。 */
export function ElementView({ element, source, headings = [], editable = false, onSettings }: { element: Element; source: ReaderSource; headings?: { id: string; title: string }[]; editable?: boolean; onSettings?: (settings: Record<string, unknown>) => void }) {
  const [snapshots, setSnapshots] = useState<Snapshot[]>([]), [error, setError] = useState(''), [loading, setLoading] = useState(false)
  const orderedKeys = [...(element.jobs ?? []).filter(key => element.snapshots?.[key]), ...Object.keys(element.snapshots ?? {}).filter(key => !element.jobs?.includes(key))]
  const ids = orderedKeys.map(key => element.snapshots![key])
  useEffect(() => {
    const controller = new AbortController()
    setError(''); setSnapshots([]); setLoading(false)
    if (!ids.length) return () => controller.abort()
    setLoading(true)
    void Promise.all(ids.map(id => source.load(id, controller.signal))).then(values => { if (!controller.signal.aborted) setSnapshots(values) }, error => { if (!controller.signal.aborted) setError(error.message) }).finally(() => { if (!controller.signal.aborted) setLoading(false) })
    return () => controller.abort()
  }, [source, ids.join('|')])
  const settings = element.settings ?? {}, snapshot = snapshots[0], data = snapshot?.data
  const CustomView = elementDefinition(element.type)?.View
  if (CustomView) return <div className="report-element-content" data-snapshot-ready={!loading && !error && snapshots.length === ids.length ? 'true' : undefined}>{error ? <Alert type="error" title={error}/> : loading ? <Spin/> : <CustomView element={element} snapshots={snapshots} source={source} editable={editable} onSettings={onSettings}/>}</div>
  if (['heading', 'text', 'conclusion', 'cover'].includes(element.type)) return <div className={`report-content-${element.type}`} data-snapshot-ready={!ids.length || snapshots.length === ids.length ? 'true' : undefined}><Text content={settings.content} editable={editable} onChange={content => onSettings?.({ ...settings, content })}/>{Array.isArray(settings.citations) && <details><summary>科学证据（{settings.citations.length}）</summary><ul>{(settings.citations as { evidence_id: string; snapshot_id: string; pointer: string; value: unknown; unit?: string }[]).map((citation, index) => <li id={'evidence-' + citation.evidence_id} key={index}>{String(citation.value)} {citation.unit} · {String(snapshots.find(snapshot => snapshot.id === citation.snapshot_id)?.provenance.run_id ?? citation.snapshot_id)} · {citation.pointer}</li>)}</ul></details>}</div>
  if (element.type === 'page-break') return <div className="report-page-break"><span>分页</span></div>
  if (element.type === 'toc') return <nav className="report-toc"><Typography.Title level={4}>目录</Typography.Title>{headings.map(entry => <a key={entry.id} href={'#' + entry.id}>{entry.title}</a>)}</nav>
  if (loading) return <div className="report-element-loading"><Spin description="读取固化内容"/></div>
  if (error) return <Alert type="error" title={error}/>
  if (!data || !snapshot) return <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description={settings.template_missing_source ? '模板不携带原任务的媒体或可视化，请为目标作业重新选择素材或上传' :Object.keys(pendingOperations(element)).length ? '正在固化所选数据…' : '此元素尚未关联已完成的科学素材'}/>
  const run = data.run as Record<string, unknown> | undefined
  const provenance = snapshot.provenance
  const footer = <div className="report-source">{String(provenance.job_name || provenance.run_id || provenance.version_id || '')} · {String(provenance.version_id ?? '')}{provenance.status && !['succeeded', 'failed', 'canceled', 'completed', 'FINISHED'].includes(String(provenance.status)) ? ` · 数据截至 ${new Date(String(provenance.captured_at)).toLocaleString()}` : ''}</div>
  let content
  if (element.type === 'curve-overlay') {
    const labels = settings.job_labels as Record<string, string> ?? {}, colors = settings.job_colors as Record<string, string> ?? {}
    const series = snapshots.flatMap((snapshot, index) => (snapshot.data.series as Series[] ?? []).map(line => ({ ...line, key: `${labels[orderedKeys[index]] || orderedKeys[index]} · ${line.key}`, color: colors[orderedKeys[index]] })))
    content = <Curve series={series} settings={settings as CurveSettings} onChange={onSettings ? value => onSettings({ ...settings, ...value }) : undefined}/>
  }
  else if (['parameter-diff', 'workflow-diff', 'change-list', 'yaml-diff', 'metric-comparison'].includes(element.type)) content = <StudioView view={element.type} data={{ columns: snapshots.map((snapshot, index) => ({ id: orderedKeys[index], label: (settings.job_labels as Record<string, string>)?.[orderedKeys[index]] ?? orderedKeys[index], data: snapshot.data, provenance: snapshot.provenance })), settings }} offlinePage={source.studioPage}/>
  else if (data.kind === 'metric-curve') content = <Curve series={data.series as Series[]} settings={settings as CurveSettings} onChange={onSettings ? value => onSettings({ ...settings, ...value }) : undefined}/>
  else if (data.kind === 'scene3d') content = <Suspense fallback={<Spin/>}><Scene snapshot={snapshot} source={source} settings={settings} onChange={onSettings}/></Suspense>
  else if (data.kind === 'job-info' && run) content = <dl className="report-facts">{['id', 'status', 'phase', 'submitted_at', 'started_at', 'finished_at', 'duration_seconds'].filter(key => run[key] !== null && run[key] !== undefined).map(key => <div key={key}><dt>{{ id: '作业编号', status: '状态', phase: '阶段', submitted_at: '提交时间', started_at: '开始时间', finished_at: '结束时间', duration_seconds: '用时（秒）' }[key]}</dt><dd>{String(run[key])}</dd></div>)}</dl>
  else if (data.kind === 'steps' && run) content = <Table size="small" rowKey="step_id" dataSource={(run.steps ?? []) as Record<string, unknown>[]} columns={[{ title: '步骤', dataIndex: 'step_id' }, { title: '状态', dataIndex: 'status' }, { title: '开始', dataIndex: 'started_at' }, { title: '结束', dataIndex: 'finished_at' }]} pagination={false}/>
  else if (data.kind === 'key-metrics') content = <>{data.source_states && Object.values(data.source_states as Record<string, { state: string }>).some(value => value.state === 'unavailable') && <Alert type="warning" title="部分指标来源暂不可用；下表只包含已取得的数值"/>}<Table className="report-table-screen" size="small" rowKey={(_, index) => String(index)} dataSource={data.metrics as Record<string, unknown>[]} columns={[{ title: '指标', dataIndex: 'key' }, { title: '值', dataIndex: 'value', render: value => value === null ? '—' : String(value) }, { title: '单位', dataIndex: 'unit' }, { title: '来源步骤', dataIndex: 'call_path' }, { title: '来源', dataIndex: 'source', render: value => value === 'evaluation_artifact' ? '评估metrics.json' : 'MLflow最后值' }]} pagination={{ pageSize: 20, hideOnSinglePage: true }}/><table className="report-table-print"><thead><tr>{['指标', '值', '单位', '来源步骤', '来源'].map(name => <th key={name}>{name}</th>)}</tr></thead><tbody>{(data.metrics as Record<string, unknown>[]).map((row, index) => <tr key={index}>{[row.key, row.value, row.unit, row.call_path, row.source === 'evaluation_artifact' ? '评估metrics.json' : 'MLflow最后值'].map((value, column) => <td key={column}>{String(value ?? '—')}</td>)}</tr>)}</tbody></table></>
  else if (data.kind === 'environment') content = <pre className="report-code">{JSON.stringify(data.environment, null, 2)}</pre>
  else if (data.kind === 'yaml') content = <pre className="report-code">{String((data.compilation as Record<string, unknown>)?.awf_yaml ?? '未提供YAML')}</pre>
  else if (data.kind === 'workflow-canvas' || data.kind === 'parameters') content = <StudioView view={data.kind === 'parameters' ? 'parameters' : 'workflow'} data={data.compilation} offlinePage={source.studioPage}/>
  else if (data.kind === 'table') {
    const columns = (data.columns ?? []) as string[], rows = (data.rows ?? []) as unknown[][]
    content = <><Table className="report-table-screen" size="small" scroll={{ x: 'max-content' }} dataSource={rows.map((values, id) => ({ id, values }))} rowKey="id" columns={columns.map((title, index) => ({ title, key: String(index), render: (_, row) => String(row.values[index] ?? '—') }))} pagination={{ pageSize: 20, showSizeChanger: false, hideOnSinglePage: true }}/><table className="report-table-print"><thead><tr>{columns.map((name, index) => <th key={index}>{name}</th>)}</tr></thead><tbody>{rows.map((row, index) => <tr key={index}>{row.map((value, index) => <td key={index}>{String(value ?? '—')}</td>)}</tr>)}</tbody></table>{data.note && <small>{String(data.note)}</small>}</>
  } else if (data.kind === 'json-result' || data.kind === 'text-result') content = <pre className="report-code">{data.kind === 'json-result' ? JSON.stringify(data.value, null, 2) : String(data.text)}</pre>
  else if (Array.isArray(data.files) && data.files.length) {
    const file = data.files[0] as { name: string; media_type: string }, url = source.file(snapshot.id, file.name)
    content = data.kind === 'video' ? <><video className="report-video" controls preload="metadata" poster={data.poster ? source.file(snapshot.id, String(data.poster)) : undefined} loop={Boolean(settings.loop)} muted={Boolean(settings.muted)} onLoadedMetadata={event => { event.currentTarget.currentTime = Math.min(Number(settings.time ?? 0), event.currentTarget.duration || 0); event.currentTarget.volume = Math.max(0, Math.min(1, Number(settings.volume ?? 1))) }} onPause={event => onSettings?.({ ...settings, time: event.currentTarget.currentTime })} onSeeked={event => onSettings?.({ ...settings, time: event.currentTarget.currentTime })} onVolumeChange={event => onSettings?.({ ...settings, volume: event.currentTarget.volume, muted: event.currentTarget.muted })}><source src={url} type={file.media_type}/>当前浏览器无法播放此编码</video>{data.poster && <img className="report-video-poster" src={source.file(snapshot.id, String(data.poster))} alt="视频封面"/>}<small>视频 · {String((data.metadata as Record<string, unknown>)?.codec ?? file.media_type)}{(data.metadata as Record<string, unknown>)?.duration ? ` · ${Number((data.metadata as Record<string, unknown>).duration).toFixed(1)} 秒` : ''}</small></> : <img className="report-image" src={url} alt={String(settings.title ?? '科学可视化结果')}/>

  } else content = <Alert type="warning" title="当前版本不能显示此类快照，原始引用仍保留"/>
  return <div className="report-element-content" data-snapshot-ready="true">{content}{snapshots.length > 1 ? snapshots.map((item, index) => <div className="report-source" key={item.id}>{String((settings.job_labels as Record<string, string>)?.[orderedKeys[index]] ?? item.provenance.run_id ?? orderedKeys[index])} · 数据截至 {new Date(String(item.provenance.captured_at)).toLocaleString()}</div>) : footer}</div>
}
