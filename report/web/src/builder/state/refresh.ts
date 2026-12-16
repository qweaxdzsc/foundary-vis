/** 根据作业和逻辑来源解析刷新目标。旧报告缺少稳定身份时不猜测同名素材。 */
import type { Catalog, CatalogItem } from '../../api/client'
import type { Element, SourceRef } from '../../api/types'
import { sourceIdentity } from './science'

/** 作业产物和工作区成品是两个目录，不能只按元素类型选择目录。 */
export function assetGroup(source: SourceRef) {
  switch (source.kind) {
    case 'metric': return 'metrics'
    case 'monitor-image': return 'images'
    case 'geometry':
    case 'visualization': return 'visualizations'
    case 'artifact': return 'artifacts'
  }
}

/** 原图和缩略图分开获取，仅对提供预览的类型请求缩略图。 */
export function hasThumbnail(source: SourceRef, type: string, format?: string) {
  return source.kind === 'monitor-image' || (source.kind === 'artifact' && type === 'image') ||
    (source.kind === 'visualization' && (format === 'png' || format === 'png_sequence'))
}

/** 关键指标及对比表也从监控采集，文档、上传和工作流元素没有资产刷新入口。 */
export function isAsset(element: Element) {
  return Boolean(element.jobs?.length && element.sources?.length &&
    (element.sources.some(source => assetGroup(source)) || ['key-metrics', 'metric-comparison'].includes(element.type)))
}

/** 数据表与媒体的序号只在当前修订有效，跨修订使用 VIS 提供的稳定标识。 */
function matches(source: SourceRef, next: SourceRef) {
  if (source.kind !== next.kind) return false
  if (source.kind !== 'visualization' && source.kind !== 'geometry') {
    return sourceIdentity(source, false) === sourceIdentity(next, false)
  }
  if (!source.visualization_id || source.visualization_id !== next.visualization_id ||
      !next.revision || next.revision < (source.revision ?? 0)) return false
  if (source.kind === 'geometry') return source.key === next.key
  if (source.visualization_id === 'workspace' && source.key?.startsWith('data:')) {
    const [, index, stable] = source.key.split(':')
    const [kind, newIndex, newStable] = next.key?.split(':') ?? []
    return kind === 'data' && (stable ? stable === newStable : source.revision === next.revision && index === newIndex)
  }
  return (source.key ?? 'png') === (next.key ?? 'png')
}

/** 同一修订有多份同格式导出时只认原成品，不以列表顺序代替用户选择。 */
export function resolveAsset(catalog: Catalog, source: SourceRef, type: string): CatalogItem {
  if (catalog.state === 'unavailable' || catalog.state === 'disabled') {
    throw new Error(catalog.reason || '素材来源暂不可用')
  }
  const candidates = catalog.items.filter(item => item.type === type && matches(source, item.source))
  const revision = candidates.reduce((max, item) => Math.max(max, item.source.revision ?? 0), 0)
  const latest = candidates.filter(item => (item.source.revision ?? 0) === revision)
  const exact = latest.find(item => source.export_id && source.export_id === item.source.export_id)
  const requireExact = source.export_id && revision === source.revision
  const selected = exact ?? (!requireExact && latest.length === 1 ? latest[0] : undefined)
  if (!selected || !['ready', 'partial'].includes(selected.read_state)) {
    throw new Error(latest.length > 1 ? '存在多份匹配的素材，请重新选择' : '找不到可确认的同一素材，请重新选择')
  }
  // 显式选择过的监控图像步不能在刷新中悄悄跳到另一个训练步。
  if (source.kind === 'monitor-image' && source.step != null) {
    if (selected.steps?.length && !selected.steps.includes(source.step)) throw new Error('所选监控图像步已不可用')
    return { ...selected, source: { ...selected.source, step: source.step } }
  }
  return selected
}
