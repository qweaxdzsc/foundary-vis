/** 科学来源和每作业固化状态的文档操作，编辑、恢复与导出使用稳定身份。 */
import type { Element, SourceRef } from '../../api/types'

/** 默认值和可选空字段不改变逻辑身份，目录可用性不绑定已选择的图像步。 */
export function sourceIdentity(source: SourceRef, includeStep = true): string {
  return JSON.stringify([source.kind, source.step_id ?? null, source.call_path ?? null, source.case ?? null, source.attempt ?? 'latest', source.key ?? null, source.path ?? null, source.visualization_id ?? null, source.revision ?? null, includeStep ? source.step ?? null : null])
}

/** 兼容早期单操作文档；新文档按作业保存多个独立的固化身份。 */
export function pendingOperations(element: Element): Record<string, string> {
  const settings = element.settings ?? {}, result: Record<string, string> = {}
  if (settings.operation_ids && typeof settings.operation_ids === 'object') for (const [key, value] of Object.entries(settings.operation_ids)) if (typeof value === 'string') result[key] = value
  if (typeof settings.operation_id === 'string') result[String(settings.operation_job ?? element.jobs?.[0] ?? 'data')] = settings.operation_id
  return result
}

/** 替换单作业的在途操作，不覆盖其他作业或旧成功快照。 */
export function beginOperation(element: Element, job: string, operation: string): Element {
  const settings = { ...element.settings, operation_ids: { ...pendingOperations(element), [job]: operation } }
  delete (settings as Record<string, unknown>).operation_id
  delete (settings as Record<string, unknown>).operation_job
  return { ...element, settings }
}

/** 迟到结果只适用于仍被引用的同一次操作；撤销、换源和移除均不复活元素。 */
export function finishOperation(element: Element, job: string, operation: string, snapshot?: string): Element {
  const pending = pendingOperations(element)
  if (pending[job] !== operation) return element
  delete pending[job]
  const settings: Record<string, unknown> = { ...element.settings, operation_ids: pending }
  delete settings.operation_id; delete settings.operation_job
  return { ...element, settings, snapshots: snapshot ? { ...element.snapshots, [job]: snapshot } : element.snapshots }
}
