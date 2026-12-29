/** 目录从当前报告标题自动派生，移动、改名、撤销和离线阅读保持一致。 */
import type { Element } from '../api/types'

/** 富文本只提取显式文本，目录不执行HTML或依赖编辑器DOM。 */
export function plain(value: unknown): string {
  if (!value || typeof value !== 'object') return ''
  const node = value as { text?: string; content?: unknown[] }
  return (node.text ?? '') + (node.content ?? []).map(plain).join('')
}

/** 目录遵循画布行、列阅读顺序，并引用稳定元素身份。 */
export function contents(elements: Element[]): { id: string; title: string }[] {
  return elements.filter(element => element.type === 'heading').slice().sort((a, b) => (a.layout?.y ?? 0) - (b.layout?.y ?? 0) || (a.layout?.x ?? 0) - (b.layout?.x ?? 0)).map(element => ({ id: element.id, title: plain(element.settings?.content) || String(element.settings?.title ?? '章节') }))
}

/** 画布与离线文件对标题开关、旧文档及内联正文使用相同规则。 */
export function elementTitle(element: Element, fallback?: string): string {
  if (element.settings?.showTitle === false || ['heading', 'text', 'conclusion', 'cover', 'page-break'].includes(element.type)) return ''
  return String(element.settings?.title || fallback || '')
}
