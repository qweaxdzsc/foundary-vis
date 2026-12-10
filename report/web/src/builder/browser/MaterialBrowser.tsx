/** 大量科学素材按目录、搜索和分页选择，再导入左侧或画布。 */
import { useEffect, useMemo, useRef, useState } from 'react'
import { Alert, Button, Checkbox, Empty, Input, Modal, Radio, Select, Slider, Space, Spin, Tag } from 'antd'
import type { Catalog, CatalogItem, ReportApi } from '../../api/client'
import type { Job } from '../../api/types'

/** 通配符只有*具有特殊含义，其他输入当作普通搜索字符。 */
export function wildcardMatch(pattern: string, value: string): boolean {
  const expression = pattern.split('*').map(part => part.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')).join('.*')
  return new RegExp(expression, 'i').test(value)
}

/** 只为实际可见的曲线加载预览，显示抽样事实而非推算原始点数。 */
function MiniCurve({ api, job, item }: { api: ReportApi; job: Job; item: CatalogItem }) {
  const root = useRef<HTMLDivElement>(null), [points, setPoints] = useState<{ step: number; value: number | null }[]>([])
  useEffect(() => {
    const controller = new AbortController()
    const observer = new IntersectionObserver(entries => { if (entries.some(entry => entry.isIntersecting)) { observer.disconnect(); void api.preview(job, item.source, controller.signal).then(value => setPoints((value as { points?: typeof points }).points ?? []), () => {}) } })
    observer.observe(root.current!)
    return () => { observer.disconnect(); controller.abort() }
  }, [api, job.run_id, item.id])
  const valid = points.filter(point => point.value !== null && Number.isFinite(point.value))
  let path = ''
  if (valid.length) {
    const xs = valid.map(point => point.step), ys = valid.map(point => point.value!), xmin = Math.min(...xs), xmax = Math.max(...xs), ymin = Math.min(...ys), ymax = Math.max(...ys)
    path = valid.map((point, index) => `${index ? 'L' : 'M'}${(point.step - xmin) / (xmax - xmin || 1) * 140} ${34 - (point.value! - ymin) / (ymax - ymin || 1) * 32}`).join('')
  }
  return <div className="report-mini-curve" ref={root}><svg viewBox="0 0 140 36" aria-label="抽样曲线"><path d={path} fill="none" stroke="#1677ff" strokeWidth="1.2"/></svg><small>{points.length ? `${points.length} 个预览点` : '抽样预览'}</small></div>
}

/** 图像仅在进入可见区域时读取当前步预览；换步不改已固化报告。 */
function MiniImage({ api, job, item, step, onStep }: { api: ReportApi; job: Job; item: CatalogItem; step?: number; onStep(step: number): void }) {
  const root = useRef<HTMLDivElement>(null), [thumbnail, setThumbnail] = useState(''), [error, setError] = useState(''), [visible, setVisible] = useState(false)
  useEffect(() => { const observer = new IntersectionObserver(entries => { if (entries.some(entry => entry.isIntersecting)) { setVisible(true); observer.disconnect() } }); observer.observe(root.current!); return () => observer.disconnect() }, [])
  useEffect(() => {
    if (!visible) return
    const controller = new AbortController(); setThumbnail(''); setError('')
    void api.preview(job, { ...item.source, ...(step === undefined ? {} : { step }) }, controller.signal).then(value => { if (!controller.signal.aborted) setThumbnail((value as { thumbnail?: string }).thumbnail ?? '') }, error => { if (!controller.signal.aborted) setError(error.message) })
    return () => controller.abort()
  }, [api, job.key, item.id, visible, step])
  return <div className="report-mini-image" ref={root} onClick={event => event.stopPropagation()}>{thumbnail ? <img src={thumbnail} alt={item.name}/> : <small>{error || '读取缩略图…'}</small>}{Boolean(item.steps?.length) && <><Slider aria-label={item.name + '图像步'} min={0} max={item.steps!.length - 1} value={Math.max(0, item.steps!.indexOf(step ?? item.step ?? item.steps!.at(-1)!))} onChange={index => onStep(item.steps![index])}/><small>Step {step ?? item.step ?? item.steps!.at(-1)}</small></>}</div>
}

/** 搜索、目录切换和翻页都不清空已经勾选的素材。 */
export function MaterialBrowser({ api, job, source, onClose, onImport }: { api: ReportApi; job: Job; source: string | null; onClose: () => void; onImport: (items: CatalogItem[], place: boolean, combine: boolean) => void }) {
  const [catalog, setCatalog] = useState<Catalog | null>(null), [error, setError] = useState(''), [loading, setLoading] = useState(false)
  const [search, setSearch] = useState(''), [group, setGroup] = useState(''), [kind, setKind] = useState(''), [page, setPage] = useState(1), [combine, setCombine] = useState(false), [steps, setSteps] = useState<Record<string, number>>({})
  const [selected, setSelected] = useState<Set<string>>(new Set()), last = useRef<number | null>(null)
  useEffect(() => {
    if (!source) return
    const controller = new AbortController(); setLoading(true); setError(''); setCatalog(null); setSteps({}); setSelected(new Set()); setPage(1); setGroup(''); setSearch(''); setKind('')
    void api.catalog(job, source, controller.signal).then(setCatalog, error => { if (!controller.signal.aborted) setError(error.message) }).finally(() => { if (!controller.signal.aborted) setLoading(false) })
    return () => controller.abort()
  }, [api, job.run_id, source])
  const filtered = useMemo(() => (catalog?.items ?? []).filter(item => (!search || wildcardMatch(search, item.name)) && (!group || item.group === group) && (!kind || item.type === kind)), [catalog, search, group, kind])
  const visible = filtered.slice((page - 1) * 20, page * 20), picked = (catalog?.items ?? []).filter(item => selected.has(item.id))
  /** Shift按当前结果顺序连选，不能使其他目录已选项丢失。 */
  const toggle = (item: CatalogItem, index: number, checked: boolean, shift: boolean) => {
    setSelected(previous => { const next = new Set(previous), targets = shift && last.current !== null ? filtered.slice(Math.min(last.current, index), Math.max(last.current, index) + 1) : [item]; for (const target of targets) { if (checked) next.add(target.id); else next.delete(target.id) } return next })
    last.current = index
  }
  const finish = (place: boolean) => { onImport(picked.map(item => steps[item.id] === undefined ? item : { ...item, source: { ...item.source, step: steps[item.id] } }), place, combine); onClose() }
  return <Modal title={source === 'metrics' ? '选择过程监控指标' : source === 'visualizations' ? '选择已保存的可视化' : source === 'images' ? '选择监控图像' : '选择可视化结果'} open={Boolean(source)} width={1080} onCancel={onClose} footer={<div className="report-browser-footer"><span>已选 {selected.size} 项</span><Space>{source === 'metrics' && <Radio.Group value={combine} onChange={event => setCombine(event.target.value)} options={[{ value: false, label: '每项一张图' }, { value: true, label: '合成一张图（最多8项）' }]}/>}<Button onClick={onClose}>取消</Button><Button disabled={!picked.length} onClick={() => finish(false)}>导入到左侧</Button><Button type="primary" disabled={!picked.length} onClick={() => finish(true)}>导入并放入报告</Button></Space></div>}>
    <div className="report-browser-query"><Input allowClear placeholder="按名称搜索，支持 *" value={search} onChange={event => { setSearch(event.target.value); setPage(1); last.current = null }}/><Select allowClear placeholder="全部类型" value={kind || undefined} onChange={value => { setKind(value ?? ''); setPage(1) }} options={[...new Set(catalog?.items.map(item => item.type) ?? [])].map(value => ({ value, label: { image: '图片', table: '表格', video: '视频', visualization: '已保存可视化', 'metric-curve': '曲线' }[value] ?? value }))}/></div>
    {catalog?.reason && <Alert type="info" title={catalog.reason}/>} {catalog?.truncated && <Alert type="warning" title="上游目录达到查询上限，当前显示可读取的部分"/>}{(error || catalog?.state === 'unavailable') && <Alert type="warning" title={error || catalog?.reason || '此来源暂不可用'}/>}
    <Spin spinning={loading}><div className="report-browser-content"><nav className="report-browser-groups"><button className={!group ? 'active' : ''} onClick={() => { setGroup(''); setPage(1) }}>全部素材 <small>{catalog?.items.length ?? 0}</small></button>{[...new Set(catalog?.items.map(item => item.group || '其他') ?? [])].map(name => <button key={name} className={group === name ? 'active' : ''} onClick={() => { setGroup(name); setPage(1) }}>{name}</button>)}</nav><div className="report-browser-results"><div className="report-browser-select-all"><Checkbox checked={filtered.length > 0 && filtered.every(item => selected.has(item.id))} indeterminate={filtered.some(item => selected.has(item.id)) && !filtered.every(item => selected.has(item.id))} onChange={event => setSelected(previous => { const next = new Set(previous); for (const item of filtered) if (event.target.checked) next.add(item.id); else next.delete(item.id); return next })}>全选当前结果（{filtered.length}）</Checkbox><Button type="link" disabled={!selected.size} onClick={() => setSelected(new Set())}>清空已选</Button></div>{visible.map((item, offset) => <div key={item.id} className={'report-material-row' + (selected.has(item.id) ? ' selected' : '')} onClick={event => toggle(item, (page - 1) * 20 + offset, !selected.has(item.id), event.shiftKey)}><Checkbox checked={selected.has(item.id)} onClick={event => event.stopPropagation()} onChange={event => toggle(item, (page - 1) * 20 + offset, event.target.checked, false)}/><div className="report-material-info"><strong>{item.name}</strong><small>{item.group}</small></div>{item.type === 'metric-curve' ? <><MiniCurve api={api} job={job} item={item}/><span className="report-last-value">{item.last_value === null || item.last_value === undefined ? '—' : item.last_value.toPrecision(5)} {item.unit}</span></> : item.source.kind === 'monitor-image' ? <MiniImage api={api} job={job} item={item} step={steps[item.id]} onStep={step => setSteps(previous => ({ ...previous, [item.id]: step }))}/> : <Tag>{item.type}</Tag>}</div>)}{!loading && !filtered.length && <Empty description="没有匹配素材"/>}<div className="report-browser-pages"><Button disabled={page === 1} onClick={() => setPage(value => value - 1)}>上一页</Button><span>{page} / {Math.max(1, Math.ceil(filtered.length / 20))}</span><Button disabled={page * 20 >= filtered.length} onClick={() => setPage(value => value + 1)}>下一页</Button></div></div></div></Spin>
  </Modal>
}
