/** 实验分析只读取已授权的固定数据。预览、插入与导出使用相同的图表配置。 */
import type { ReportApi, Snapshot } from '../../api/client'
import { identity, type Job, type SourceRef } from '../../api/types'
import { makeOption, readData, type Settings, type Field } from './options'

/** 看实际存在的步号，重复采样全部保留。多条曲线必须在末段各有有效观测。 */
export function recentRange(fields: Field[], fraction = 0.25) {
  const steps = new Set<number>()
  for (const f of fields) for (const [x, y] of f.rows) if (typeof x === 'number' && y !== null) steps.add(x)
  const sorted = [...steps].sort((a, b) => a - b)
  const size = Math.max(2, Math.ceil(sorted.length * fraction))
  if (size >= sorted.length) return
  const lower = sorted[sorted.length - size]
  if (!fields.every((f) => f.rows.some(([x, y]) => typeof x === 'number' && x >= lower && y !== null))) return
  return [lower, sorted[sorted.length - 1]]
}

/** 统计末次有效采样与对应步号，缺失不计作零。 */
export function describe(field: Field) {
  let min: number | undefined,
    max: number | undefined,
    last: number | undefined,
    step: number | string | undefined,
    count = 0
  for (const [x, y] of field.rows) {
    if (y === null) continue
    count++
    min = min === undefined ? y : Math.min(min, y)
    max = max === undefined ? y : Math.max(max, y)
    last = y
    step = x
  }
  return {
    shortName: field.shortName,
    name: field.name,
    unit: field.unit,
    count,
    min,
    max,
    last,
    step,
    missing: field.rows.length - count,
  }
}

/** 仅在所有数值为正且跨两个数量级时自动采用对数轴。 */
export function experimentViews(snaps: Snapshot[], labels: string[], filters: Settings) {
  const data = readData(snaps, filters, labels)
  const stats = data.fields.map(describe)
  if (!stats.length || stats.some((s) => !s.count)) throw Error('所选区间没有完整的有效指标，请更换数据或范围')
  const lo = Math.min(...stats.map((s) => s.min!)),
    hi = Math.max(...stats.map((s) => s.max!))
  const y = lo > 0 && hi / lo >= 100 ? 'log' : 'linear'
  const range = recentRange(data.fields)
  const span = Array.isArray(filters.step_range) ? ' · ' + filters.step_range.join('–') + ' 步' : ''
  const views: Settings[] = [{ ...filters, preset: 'line', title: '变化趋势' + span, y }]
  if (range)
    views.push({
      ...filters,
      preset: 'area',
      title: '末段细节 · ' + range.join('–') + ' 步',
      step_range: range,
      y: 'linear',
      detail: true,
    })
  if (stats.every((s) => s.count >= 4)) views.push({ ...filters, preset: 'boxplot', title: '样本分布' + span, y })
  for (const view of views) makeOption(readData(snaps, view, labels), view, '', '')
  return views
}

/** 本次采集可取消，操作必须完整成功且来源匹配，才可出现在预览中。 */
export async function sampleJob(api: ReportApi, rid: string, job: Job, sources: SourceRef[], signal: AbortSignal) {
  signal.throwIfAborted()
  let op = await api.snapshot(rid, job, 'metric-curve', sources, identity())
  const deadline = Date.now() + 120000
  try {
    while (['running', 'queued'].includes(op.status)) {
      signal.throwIfAborted()
      if (Date.now() > deadline) throw Error('取数超时，请重试或减少作业')
      await new Promise((resolve) => setTimeout(resolve, 500))
      signal.throwIfAborted()
      op = await api.operation(rid, op.id)
    }
    signal.throwIfAborted()
    if (op.status !== 'succeeded' || !op.snapshot_id || op.progress.missing_input)
      throw Error('无法取得所选指标，请检查步骤和工况是否一致')
    return await api.snapshotData(rid, op.snapshot_id, signal)
  } finally {
    if (['running', 'queued'].includes(op.status)) void api.operationAction(rid, op.id, 'cancel').catch(() => {})
  }
}
