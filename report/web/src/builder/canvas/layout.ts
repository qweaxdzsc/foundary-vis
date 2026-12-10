/** 十二列落点计算，和交互组件解耦以验证插入与原有内容让位。 */
import type { Element, Layout } from '../../api/types'

/** 找到末尾首个放得下的空位，优先与最后一行并排。 */
export function appendPosition(elements: Element[], width: number, height: number): Required<Layout> {
  const bottom = Math.max(0, ...elements.map(item => (item.layout?.y ?? 0) + (item.layout?.h ?? 8)))
  for (let y = Math.max(0, bottom - height); y <= bottom; y++) for (let x = 0; x + width <= 12; x++) {
    if (elements.every(item => { const r = item.layout!; return x + width <= r.x! || x >= r.x! + r.w! || y + height <= r.y! || y >= r.y! + r.h! })) return { x, y, w: width, h: height }
  }
  return { x: 0, y: bottom, w: width, h: height }
}

/** 上下半部插入时整行让位；中部合并由上层检查作业和素材种类。 */
export function insertElement(elements: Element[], next: Element, target?: string, after = false): Element[] {
  const anchor = elements.find(item => item.id === target)
  if (!anchor) return [...elements, { ...next, layout: appendPosition(elements, next.layout?.w ?? 6, next.layout?.h ?? 8) }]
  const y = anchor.layout!.y! + (after ? anchor.layout!.h! : 0), h = next.layout!.h!
  return [...elements.map(item => item.layout!.y! >= y ? { ...item, layout: { ...item.layout!, y: item.layout!.y! + h } } : item), { ...next, layout: { ...next.layout!, x: anchor.layout!.x, y, w: anchor.layout!.w } }]
}
