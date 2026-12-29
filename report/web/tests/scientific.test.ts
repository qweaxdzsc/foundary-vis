/** 数值原始点、通配符和网格插入的行为验证。 */
import { describe, expect, it } from 'vitest'
import { align, logTicks, seriesCsv } from '../src/elements/metric-curve/data'
import { wildcardMatch } from '../src/builder/browser/MaterialBrowser'
import { appendPosition, insertElement } from '../src/builder/canvas/layout'
import type { Element } from '../src/api/types'

/** 只提供布局必需的实际元素声明。 */
function element(id: string, x: number, y: number, w: number, h: number): Element { return { id, type: 'text', version: 1, layout: { x, y, w, h } } }

describe('科学数据与排版', () => {
  it('保留重复step及不同时间，CSV不受平滑和可见范围影响', () => {
    const series = [{ key: 'train/loss', points: [{ step: 1, timestamp: 10, value: 4 }, { step: 1, timestamp: 11, value: 2 }, { step: 2, timestamp: 12, value: 0 }] }]
    expect(align(series, 0, false)[0]).toEqual([1, 1, 2])
    expect(align(series, .5, false)[1]).toEqual([4, 3, 1.5])
    expect(align(series, 0, true)[1]).toEqual([4, 2, null])
    expect(seriesCsv(series).split('\r\n')).toHaveLength(4)
    expect(seriesCsv(series)).toContain('"train/loss",1,11,2')
  })
  it('极窄对数范围始终产生有限刻度，无效范围不生成数字', () => {
    expect(logTicks(1.21e-12, 1.22e-12)).toEqual([1.21e-12, 1.22e-12])
    expect(logTicks(-1, 2)).toEqual([])
    expect(logTicks(1e-300, 1e300).every(Number.isFinite)).toBe(true)
  })
  it('搜索只解释星号，其余正则符号按字面匹配', () => {
    expect(wildcardMatch('case-09*/rel_l2', 'case-090/rel_l2')).toBe(true)
    expect(wildcardMatch('a.b', 'axb')).toBe(false)
    expect(wildcardMatch('[x]', 'a[x]b')).toBe(true)
  })
  it('并排填空与上下插入不覆盖原有内容', () => {
    const first = element('a', 0, 0, 6, 5)
    expect(appendPosition([first], 6, 5)).toEqual({ x: 6, y: 0, w: 6, h: 5 })
    const inserted = insertElement([first, element('b', 0, 5, 12, 5)], element('c', 0, 0, 6, 3), 'a', true)
    expect(inserted.find(item => item.id === 'b')?.layout?.y).toBe(8)
    expect(inserted.find(item => item.id === 'c')?.layout).toEqual({ x: 0, y: 5, w: 6, h: 3 })
  })
})
