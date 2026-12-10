/** 指标优劣仅修改展示设置，科学值继续由固定快照和Studio共享计算读取。 */
import { useEffect, useState } from 'react'
import { Select } from 'antd'
import type { Element } from '../../api/types'
import type { ReaderSource } from '../../reader/ElementView'

/** 展示快照中的完整指标身份，避免同名工况、单位或来源混淆。 */
export function MetricDirections({ element, source, onChange }: { element: Element; source: ReaderSource; onChange(settings: Record<string, unknown>): void }) {
  const [keys, setKeys] = useState<string[]>([])
  const ids = Object.values(element.snapshots ?? {})
  useEffect(() => {
    let active = true
    void Promise.all(ids.map(id => source.load(id))).then(snapshots => {
      if (active) setKeys([...new Set(snapshots.flatMap(snapshot => Array.isArray(snapshot.data.metrics) ? snapshot.data.metrics.map((metric: Record<string, unknown>) => [metric.source, metric.call_path, metric.case, metric.key, metric.unit].filter(value => value !== undefined && value !== null && value !== '').join(' / ')) : []))])
    }, () => { if (active) setKeys([]) })
    return () => { active = false }
  }, [source, ids.join('|')])
  const directions = (element.settings?.directions ?? {}) as Record<string, string>
  return <>{keys.map(key => <label key={key}>{key}<Select aria-label={key + '优劣方向'} value={directions[key] ?? 'none'} options={[{ value: 'none', label: '不评价优劣' }, { value: 'down', label: '越小越好' }, { value: 'up', label: '越大越好' }]} onChange={value => onChange({ ...element.settings, directions: { ...directions, [key]: value } })}/></label>)}</>
}
