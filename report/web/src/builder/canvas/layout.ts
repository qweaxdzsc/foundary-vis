/** 十二列落点计算与垂直紧缩，对齐设计方案 3.5 节的拖放规则。 */
import { verticalCompactor } from 'react-grid-layout'
import type { Element, Layout } from '../../api/types'

/** 找到末尾首个放得下的空位，优先与最后一行并排。 */
export function appendPosition(elements: Element[], width: number, height: number): Required<Layout> {
  const bottom = Math.max(0, ...elements.map(item => (item.layout?.y ?? 0) + (item.layout?.h ?? 8)))
  for (let y = Math.max(0, bottom - height); y <= bottom; y++) {
    for (let x = 0; x + width <= 12; x++) {
      if (
        elements.every(item => {
          const r = item.layout!
          return x + width <= r.x! || x >= r.x! + r.w! || y + height <= r.y! || y >= r.y! + r.h!
        })
      ) {
        return { x, y, w: width, h: height }
      }
    }
  }
  return { x: 0, y: bottom, w: width, h: height }
}

/** 垂直紧缩布局，消除插入/删除后的空行。 */
export function compactElements(elements: Element[]): Element[] {
  if (!elements.length) return elements
  const compacted = verticalCompactor.compact(
    elements.map(item => ({
      i: item.id,
      x: item.layout?.x ?? 0,
      y: item.layout?.y ?? 0,
      w: item.layout?.w ?? 6,
      h: item.layout?.h ?? 8,
    })),
    12,
  )
  const map = new Map(compacted.map(item => [item.i, item]))
  return elements.map(item => {
    const pos = map.get(item.id)
    return pos ? { ...item, layout: { x: pos.x, y: pos.y, w: pos.w, h: pos.h } } : item
  })
}

/** 实时落点计算：空位贴合空位宽度；压在元素上半部插前面，下半部插后面。 */
export function dropTarget(elements: Element[], col: number, row: number, size: { w: number; h: number }): Required<Layout> {
  const { w, h } = size
  const at = (c: number) =>
    elements.find(item => {
      const r = item.layout
      if (!r) return false
      return c >= r.x! && c < r.x! + r.w! && row >= r.y! && row < r.y! + r.h!
    })
  const hit = at(col)
  if (hit && hit.layout) {
    const r = hit.layout
    return {
      x: w === r.w! ? r.x! : col < 6 ? 0 : 12 - w,
      y: row < r.y! + r.h! / 2 ? r.y! : r.y! + r.h!,
      w,
      h,
    }
  }
  let left = col
  let right = col + 1
  while (left > 0 && !at(left - 1)) left--
  while (right < 12 && !at(right)) right++
  const span = right - left
  const fit = span < 3 ? w : Math.min(w, span)
  return {
    x: span < 3 ? (col < 6 ? 0 : 12 - w) : col < (left + right) / 2 ? left : right - fit,
    y: row,
    w: fit,
    h,
  }
}

/** 按指定落点插入并推开下方元素，随后垂直紧缩。 */
export function insertAtLayout(elements: Element[], next: Element, pos: Required<Layout>): Element[] {
  const shifted = elements.map(item =>
    (item.layout?.y ?? 0) >= pos.y ? { ...item, layout: { ...item.layout!, y: (item.layout?.y ?? 0) + pos.h } } : item,
  )
  return compactElements([...shifted, { ...next, layout: pos }])
}

/** 上下半部插入时整行让位；中部合并由上层检查作业和素材种类。 */
export function insertElement(elements: Element[], next: Element, target?: string, after = false): Element[] {
  const anchor = elements.find(item => item.id === target)
  if (!anchor) return [...elements, { ...next, layout: appendPosition(elements, next.layout?.w ?? 6, next.layout?.h ?? 8) }]
  const y = anchor.layout!.y! + (after ? anchor.layout!.h! : 0)
  const h = next.layout!.h!
  return [
    ...elements.map(item => (item.layout!.y! >= y ? { ...item, layout: { ...item.layout!, y: item.layout!.y! + h } } : item)),
    { ...next, layout: { ...next.layout!, x: anchor.layout!.x, y, w: anchor.layout!.w } },
  ]
}
