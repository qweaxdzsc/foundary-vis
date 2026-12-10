/** 选择二至五个作业并明确基准；曲线只允许各作业都有的逻辑指标。 */
import { useEffect, useState } from 'react'
import { Alert, Modal, Select, Space, Typography } from 'antd'
import type { CatalogItem, ReportApi } from '../../api/client'
import type { Job, SourceRef } from '../../api/types'
import { sourceIdentity } from '../state/science'
import { elementDefinition } from '../../elements/registry'

/** 展示实际目录交集，失败时不把未知素材解释为空数据。 */
export function ComparePicker({ api, type, jobs, onClose, onAdd }: { api: ReportApi; type: string | null; jobs: Job[]; onClose(): void; onAdd(type: string, jobs: Job[], sources: SourceRef[]): void }) {
  const [keys, setKeys] = useState<string[]>([]), [base, setBase] = useState(''), [items, setItems] = useState<CatalogItem[]>([]), [metrics, setMetrics] = useState<string[]>([]), [loading, setLoading] = useState(false), [error, setError] = useState('')
  const maximum = type ? elementDefinition(type)?.jobMax ?? 5 : 5
  useEffect(() => { if (type) { setKeys(jobs.slice(0, Math.min(3, maximum)).map(job => job.key)); setBase(jobs[0]?.key ?? ''); setMetrics([]) } }, [type, maximum])
  useEffect(() => {
    if (type !== 'curve-overlay' || keys.length < 2) return
    const controller = new AbortController(); setLoading(true); setError(''); setItems([]); setMetrics([])
    void Promise.all(keys.map(key => api.catalog(jobs.find(job => job.key === key)!, 'metrics', controller.signal))).then(catalogs => {
      if (controller.signal.aborted) return
      if (catalogs.some(catalog => catalog.state === 'unavailable')) throw new Error('所选作业的指标目录暂不可用')
      setItems(catalogs[0].items.filter(item => catalogs.slice(1).every(catalog => catalog.items.some(other => sourceIdentity(other.source) === sourceIdentity(item.source)))))
    }).catch(error => { if (!controller.signal.aborted) setError(error.message) }).finally(() => { if (!controller.signal.aborted) setLoading(false) })
    return () => controller.abort()
  }, [api, type, keys.join('|')])
  const label = (job: Job) => `${job.version_name || job.version_id} · ${job.display_name || job.run_id}`
  return <Modal title="选择对比作业" open={Boolean(type)} onCancel={onClose} okText="加入报告" okButtonProps={{ disabled: keys.length < 2 || keys.length > maximum || !keys.includes(base) || type === 'curve-overlay' && (!metrics.length || loading || Boolean(error)) }} onOk={() => { if (type) onAdd(type, [base, ...keys.filter(key => key !== base)].map(key => jobs.find(job => job.key === key)!), items.filter(item => metrics.includes(item.id)).map(item => item.source)); onClose() }}>
    <Space orientation="vertical" style={{ width: '100%' }}><Typography.Text>对比作业（{maximum === 2 ? '2' : '2–5'}个）</Typography.Text><Select mode="multiple" aria-label="对比作业" style={{ width: '100%' }} maxCount={maximum} value={keys} options={jobs.map(job => ({ value: job.key, label: label(job) }))} onChange={value => { setKeys(value); if (!value.includes(base)) setBase(value[0] ?? '') }}/><Typography.Text>基准作业</Typography.Text><Select aria-label="基准作业" style={{ width: '100%' }} value={base} options={jobs.filter(job => keys.includes(job.key)).map(job => ({ value: job.key, label: label(job) }))} onChange={setBase}/>{type === 'curve-overlay' && <><Typography.Text>共有指标（最多共8条曲线）</Typography.Text><Select mode="multiple" aria-label="对比指标" style={{ width: '100%' }} loading={loading} maxCount={Math.floor(8 / Math.max(1, keys.length))} value={metrics} options={items.map(item => ({ value: item.id, label: `${item.group} · ${item.name}` }))} onChange={setMetrics}/>{!loading && !items.length && <Alert type="info" title="所选作业没有共同的逻辑指标"/>}</>}{error && <Alert type="error" title={error}/>}</Space>
  </Modal>
}
