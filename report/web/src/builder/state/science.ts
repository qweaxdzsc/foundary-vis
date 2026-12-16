/** 科学来源和每作业固化状态的文档操作，编辑、恢复与导出使用稳定身份。 */
import { insertElement } from '../canvas/layout'
import type { Document, Element, SourceRef, Tile } from '../../api/types'

/** 默认值和可选空字段不改变逻辑身份，目录可用性不绑定已选择的图像步。 */
export function sourceIdentity(source: SourceRef, includeStep = true): string {
  return JSON.stringify([source.kind, source.step_id ?? null, source.call_path ?? null, source.case ?? null, source.attempt ?? 'latest', source.key ?? null, source.path ?? null, source.visualization_id ?? null, source.export_id ?? null, source.revision ?? null, includeStep ? source.step ?? null : null])
}

/** 兼容早期单操作文档；新文档按作业保存多个独立的固化身份。 */
export function pendingOperations(element: Element): Record<string, string> {
  const settings = element.settings ?? {}, result: Record<string, string> = {}
  if (settings.operation_ids && typeof settings.operation_ids === 'object') for (const [key, value] of Object.entries(settings.operation_ids)) if (typeof value === 'string') result[key] = value
  if (typeof settings.operation_id === 'string') result[String(settings.operation_job ?? element.jobs?.[0] ?? 'data')] = settings.operation_id
  return result
}

/** 替换单作业的在途操作，不覆盖其他作业或旧成功快照。 */
export function beginOperation(element: Element, job: string, operation: string, refresh?: SourceRef[]): Element {
  const settings: Record<string, unknown> = { ...element.settings, operation_ids: { ...pendingOperations(element), [job]: operation } }
  delete settings.operation_id
  delete settings.operation_job
  delete settings.refreshTarget
  // 仅记录候选来源。刷新中保存、关闭页面再回来，旧快照仍与旧修订配对。
  if (refresh) settings.refreshTarget = { operation, sources: refresh, previous: element.sources?.map(src => sourceIdentity(src)) }
  return { ...element, settings }
}

/** 迟到结果只适用于仍被引用的同一次操作；撤销、换源和移除均不复活元素。 */
export function finishOperation(element: Element, job: string, operation: string, snapshot?: string, missing = false): Element {
  const pending = pendingOperations(element)
  if (pending[job] !== operation) return element
  delete pending[job]
  const settings: Record<string, unknown> = { ...element.settings, operation_ids: pending }
  delete settings.operation_id; delete settings.operation_job
  const target = settings.refreshTarget as { operation: string; sources: SourceRef[]; previous: string[] } | undefined
  const change = target?.operation === operation
  if (change) delete settings.refreshTarget
  if (change && (!element.jobs?.includes(job) || !Array.isArray(target.sources) ||
    JSON.stringify(target.previous) !== JSON.stringify(element.sources?.map(src => sourceIdentity(src))))) {
    return { ...element, settings }
  }
  if (!snapshot || (missing && element.snapshots?.[job])) return { ...element, settings }
  // 只有未手动调整过的默认模块自动压缩；已有的有效快照不因上游缺数据而消失。
  const layout = element.layout
  const adjusted = missing && layout && layout.h === settings.defaultHeight
    ? { ...layout, h: element.type === 'workflow-canvas' ? 6 : 5 }
    : layout
  return { ...element, ...(change ? { sources: target.sources } : {}), layout: adjusted, settings, snapshots: { ...element.snapshots, [job]: snapshot } }
}

/** 点击导入的监控素材放到结果标题前。明确拖放、无分区或重排后的画布保留原有规则。 */
export function insertMaterial(elements: Element[], item: Element): Element[] {
  const kind = item.sources?.[0]?.kind
  const start = elements.find(el => el.type === 'heading' && el.settings?.section === 'monitor')?.layout
  const end = elements.find(el => el.type === 'heading' && el.settings?.section === 'results')?.layout
  if ((kind !== 'metric' && kind !== 'monitor-image') || !start || !end || start.w !== 12 || end.w !== 12 || start.y! >= end.y!) {
    return insertElement(elements, item)
  }
  // 按分区上半部末尾排版，让同批曲线共享一行，只向下平移后续行。
  const before = elements.filter(el => el.layout!.y! < end.y!)
  const positioned = insertElement(before, item).at(-1)!
  const offset = Math.max(0, positioned.layout!.y! + positioned.layout!.h! - end.y!)
  return [...elements.map(el => el.layout!.y! < end.y! ? el : {
    ...el, layout: { ...el.layout!, y: el.layout!.y! + offset },
  }), positioned]
}

/** 一次导入同时更新素材库和画布，后续元素按本批次已占用的位置排版。 */
export function importTiles(document: Required<Document>, tiles: Tile[], additions: Element[]): Document {
  const signature = (tile: Tile) =>
    `${tile.type}|${(tile.sources?.length ? tile.sources : [tile.source]).map(source => sourceIdentity(source, false)).join(',')}`
  const incoming = new Set(tiles.map(signature))
  return {
    ...document,
    tiles: [...document.tiles.filter(tile => !incoming.has(signature(tile))), ...tiles],
    elements: additions.reduce(insertMaterial, document.elements),
  }
}
