/** 网页只保留展示差异与快照类型映射，刷新候选由服务端生成。 */
import type { Element } from '../../api/types'

export type Change = {
  element: string
  job: string
  source: string
  before: string
  after: string
  changed: boolean
}

/** 对比仅组合既有单作业快照，不产生第二种上游取数方式。 */
export function snapshotKind(type: string, element?: Element): string {
  if (type === 'echarts') {
    const binding = element?.settings?.binding
    if (binding === 'table') return 'table'
    if (binding === 'key-metrics' || binding === 'metric-comparison') return 'key-metrics'
    return 'metric-curve'
  }
  return (
    (
      {
        'curve-overlay': 'metric-curve',
        'parameter-diff': 'parameters',
        'workflow-diff': 'workflow-canvas',
        'change-list': 'workflow-canvas',
        'yaml-diff': 'yaml',
        'metric-comparison': 'key-metrics',
      } as Record<string, string>
    )[type] ?? type
  )
}
