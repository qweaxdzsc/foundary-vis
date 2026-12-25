// @vitest-environment node
/** 真正的 ECharts SVG 渲染，保留统计与未对齐输入的失败边界。 */
import { describe, expect, it } from 'vitest'
import { describe as summarize, experimentViews, recentRange } from '../src/elements/echarts/analysis'
import { init } from 'echarts'
import type { Snapshot } from '../src/api/client'
import { makeOption, presets, readData, validateOption } from '../src/elements/echarts/options'

const snapshot: Snapshot = {
  id: 's',
  kind: 'metric-curve',
  provenance: {},
  created_at: '',
  data: {
    series: ['train', 'val', 'test'].map((key, i) => ({
      key,
      points: [1, 2, 2, 3, 4, 5].map((step, j) => ({ step, value: (i + 1) / (j + 1) })),
    })),
  },
}
const data = readData([snapshot], {})
const settings = (preset: string) =>
  makeOption(
    preset === 'combo' ? { ...data, fields: data.fields.slice(0, 2) } : data,
    { preset },
    '#222222',
    '#dddddd',
    true,
  )
describe('冻结图表', () => {
  it.each(Object.keys(presets))('绘制 %s', (preset) => {
    const chart = init(null, undefined, { renderer: 'svg', ssr: true, width: 580, height: 330 })
    try {
      chart.setOption(settings(preset))
      const svg = chart.renderToSVGString()
      expect(svg).toContain('<path')
      expect(svg).not.toMatch(/NaN|Infinity|<script/)
    } finally {
      chart.dispose()
    }
  })
  it('保留重复采样和多个作业身份，不对齐时拒绝堆叠', () => {
    const two = readData([snapshot, snapshot], {}, ['A', 'B'])
    expect(two.fields[3].name).toBe('B · train')
    expect(two.fields[0].rows.map((r) => r[0])).toEqual([1, 2, 2, 3, 4, 5])
    two.fields[3].rows.shift()
    expect(() => makeOption(two, { preset: 'stacked' }, '', '')).toThrow('对齐')
  })
  it('保留表格分类，不把空值填零，不对负数绘制对数轴', () => {
    const table = readData(
      [
        {
          ...snapshot,
          data: {
            columns: ['name', 'p', 'q'],
            rows: [
              ['a', '3', ''],
              ['b', '4', '-3'],
            ],
          },
        },
      ],
      { columnsY: [2] },
    )
    expect(table.fields[0].rows).toEqual([
      ['a', null],
      ['b', -3],
    ])
    expect(() => makeOption(table, { y: 'log' }, '', '')).toThrow('非正值')
  })
  it('拒绝外部资源、原型键、函数和注入数据', () => {
    for (const v of [
      { dataset: {} },
      { series: [{ data: [1] }] },
      { series: [{ symbol: 'image://https://example.com' }] },
      { tooltip: { formatter: '() => 1' } },
      { legend: { left: 'url(javascript:foo)' } },
      JSON.parse('{"__proto__":{}}'),
    ]) {
      expect(() => validateOption(v)).toThrow()
    }
    expect(() => validateOption({ series: [{ lineStyle: { type: 'dashed', width: 3 } }] })).not.toThrow()
  })
})

it('工具的步号过滤在编辑、阅读与导出时保留重复采样和源快照', () => {
  const subset = readData([snapshot], { metrics: ['val'], step_range: [2, 3] })
  expect(subset.fields.map((f) => f.name)).toEqual(['val'])
  expect(subset.fields[0].rows.map((row) => row[0])).toEqual([2, 2, 3])
  const bounded = makeOption(subset, { preset: 'line', step_range: [2, 3] }, '', '')
  expect(bounded).toMatchObject({ xAxis: { min: 2, max: 3 } })
  expect(readData([snapshot], {})).toEqual(data)
})

it('多作业缺少同一指标时不能只绘制部分作业', () => {
  const partial = { ...snapshot, data: { series: [{ key: 'train', points: [] }] } }
  expect(() => readData([snapshot, partial], { metrics: ['val'] })).toThrow('缺少')
})

it('按工况独立选择同名历史，旧引用仍包含全部同名系列', () => {
  const snap = {
    ...snapshot,
    data: {
      series: ['A', 'B'].map((name, i) => ({
        key: 'loss',
        call_path: 'Train',
        case: name,
        points: [{ step: 1, value: i }],
      })),
    },
  }
  expect(readData([snap], { metrics: ['loss'] }).fields).toHaveLength(2)
  expect(readData([snap], { metrics: ['loss · Train · B'] }).fields[0].rows).toEqual([[1, 1]])
})

it('实验分析按实际不同步号取末段，各作业有有效记录才生成', () => {
  const views = experimentViews([snapshot], [], {})
  expect(views.map((v) => v.preset)).toEqual(['line', 'area', 'boxplot'])
  expect(views[1].step_range).toEqual([4, 5])
  expect(summarize(data.fields[0])).toMatchObject({ count: 6, step: 5, min: 1 / 6, max: 1 })
  expect(recentRange([...data.fields, { name: 'absent', rows: [[1, 3]] }])).toBeUndefined()
  expect(experimentViews([snapshot], [], { step_range: [2, 2] })).toHaveLength(1)
})

it('跨数量级的箱线图保留原始统计，遇零自动刻度改用线性', () => {
  const snap = {
    ...snapshot,
    data: { series: [{ key: 'val/loss', points: [1, 0.1, 0.002, 0.001, 0.0002].map((value, step) => ({ value, step })) }] },
  }
  const views = experimentViews([snap], ['A'], {})
  expect(views.at(-1)).toMatchObject({ preset: 'boxplot', y: 'log' })
  const fields = readData([snap], {})
  expect(makeOption(fields, views.at(-1)!, '', '')).toMatchObject({ yAxis: { type: 'log' } })
  fields.fields[0].rows.push([5, 0])
  expect(() => makeOption(fields, views.at(-1)!, '', '')).toThrow('大于零')
  expect(makeOption(fields, { preset: 'line', y: 'auto' }, '', '')).toMatchObject({ yAxis: { type: 'value' } })
})

it('选定作业数据不可混用不同单位的标量', () => {
  const snap = {
    ...snapshot,
    data: {
      metrics: [
        { key: 'duration', value: 3, unit: 's' },
        { key: 'length', value: 9, unit: 'm' },
      ],
    },
  }
  expect(() => readData([snap], {})).toThrow('多种单位')
})
