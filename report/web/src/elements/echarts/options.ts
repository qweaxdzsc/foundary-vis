/** 只从 Report 固化快照构造 ECharts 原生数据集，不执行用户代码或加载外部资源。 */
import type { Snapshot } from '../../api/client'
import type { Series } from '../metric-curve/data'

import registry from '../../../../server/src/ai4e_report/modules/analysis/charts.json'
export type Preset = keyof typeof registry
export const charts = registry
export const presets = Object.fromEntries(Object.entries(charts).map(([k, v]) => [k, v.label])) as Record<Preset, string>
export type Settings = Record<string, unknown>
export const palette = ['#2176d2', '#ed792e', '#089576', '#8554cc', '#be4783', '#95731d', '#478090', '#718729']
export const categories = [
  'pie',
  'ring',
  'funnel',
  'treemap',
  'sunburst',
  'tree',
  'sankey',
  'radar',
  'heatmap',
  'parallel',
  'boxplot',
]
export const axisTypes = Object.keys(charts).filter((k) => charts[k as Preset].axes)
export const tableKinds = ['table', 'key-metrics', 'metric-comparison']
export const bindable = ['metric-curve', 'curve-overlay', ...tableKinds]
export interface Field {
  shortName?: string
  name: string
  unit?: string
  rows: [number | string, number | null][]
}
export interface ChartData {
  fields: Field[]
  columns: string[]
  categorical: boolean
  xLabel: string
}

/** 空字符串、布尔值、无穷大不作为零值。 */
export function numeric(v: unknown) {
  if (
    typeof v !== 'number' &&
    (typeof v !== 'string' || !/^[+-]?(?:[0-9]+(?:[.][0-9]*)?|[.][0-9]+)(?:[Ee][+-]?[0-9]+)?$/.test(v.trim()))
  )
    return null
  return Number.isFinite(Number(v)) ? Number(v) : null
}

/** 仅展开重名指标，旧快照使用序号兜底。工具目录沿用相同名称。 */
export function metricNames(lines: { key: string; call_path?: string; case?: string }[]) {
  const raw = lines.map((line) => line.key)
  const used = new Set(raw)
  return lines.map((line) => {
    if (raw.indexOf(line.key) === raw.lastIndexOf(line.key)) return line.key
    const base = [line.key, line.call_path, line.case].filter(Boolean).join(' · ')
    let name = base
    for (let i = 1; used.has(name); i++) name = base + ' (' + i + ')'
    used.add(name)
    return name
  })
}

/** 同步号的点按原始顺序保留，禁止以步号作为唯一键覆盖采样。 */
export function readData(snaps: Snapshot[], settings: Settings, names: string[] = []): ChartData {
  const columns = (snaps[0]?.data.columns as string[] | undefined) ?? []
  const x = typeof settings.columnX === 'number' ? settings.columnX : 0
  const xLabel = columns[x] ?? (snaps[0]?.data.series ? 'Step' : '指标')
  const fields: Field[] = []
  const unique = new Set<string>()
  /** 多作业使用不可混淆的图例，保留原始字段名。 */
  function add(f: Field, i: number) {
    const name = snaps.length > 1 ? (names[i] || '作业 ' + (i + 1)) + ' · ' + f.name : f.name
    let label = name
    for (let n = 2; unique.has(label); n++) label = name + ' (' + n + ')'
    unique.add(label)
    const shortName = snaps.length > 1 ? String.fromCharCode(65 + i) + ' · ' + f.name : undefined
    fields.push({ ...f, name: label, shortName })
  }
  snaps.forEach(({ data }, i) => {
    if (Array.isArray(data.series)) {
      const lines = data.series as Series[]
      const selectors = metricNames(lines)
      if (
        Array.isArray(settings.metrics) &&
        settings.metrics.some((key) => !selectors.includes(key) && !lines.some((line) => line.key === key))
      )
        throw Error('部分作业缺少所选指标，请检查来源')
      for (const [index, line] of lines.entries()) {
        if (
          Array.isArray(settings.metrics) &&
          !settings.metrics.includes(line.key) &&
          !settings.metrics.includes(selectors[index])
        )
          continue
        const range = settings.step_range
        const points = Array.isArray(range)
          ? line.points.filter((p) => p.step >= range[0] && p.step <= range[1])
          : line.points
        add(
          { name: selectors[index], unit: line.unit ?? undefined, rows: points.map((p) => [p.step, numeric(p.value)]) },
          i,
        )
      }
    } else if (Array.isArray(data.metrics)) {
      const rows: Field['rows'] = data.metrics.map((m) => [
        [m.call_path, m.case, m.key, m.unit].filter(Boolean).join(' / '),
        numeric(m.value),
      ])
      const units = new Set<string>(data.metrics.map((m) => m.unit).filter(Boolean))
      if (units.size > 1) throw Error('关键指标包含多种单位，请改用指标表或选择同单位的历史')
      add({ name: '指标值', unit: [...units][0], rows }, i)
    } else if (Array.isArray(data.rows) && columns.length) {
      const rows = data.rows as unknown[][]
      const ys = Array.isArray(settings.columnsY)
        ? settings.columnsY
        : columns
            .map((_, k) => k)
            .filter((k) => k !== x && rows.some((row) => numeric(row[k]) !== null))
            .slice(0, 8)
      for (const col of ys)
        if (Number.isInteger(col) && col !== x && columns[col]) {
          add(
            {
              name: columns[col],
              rows: rows
                .filter((row) => row[x] != null && String(row[x]).trim())
                .map((row) => [String(row[x]), numeric(row[col])]),
            },
            i,
          )
        }
    }
  })
  return { fields, columns, categorical: !!columns.length || !!snaps[0]?.data.metrics, xLabel }
}

/** JSON 覆盖仅允许表现参数，不能引入数据、函数、HTML、网络资源或原型键。 */
const allowed = {
  legend: ['show', 'top', 'bottom', 'left', 'right', 'orient', 'type', 'itemGap', 'itemWidth', 'itemHeight'],
  grid: ['top', 'bottom', 'left', 'right', 'containLabel'],
  tooltip: ['show', 'trigger', 'confine'],
  xAxis: ['show', 'name', 'nameGap', 'inverse', 'min', 'max', 'splitNumber'],
  yAxis: ['show', 'name', 'nameGap', 'inverse', 'min', 'max', 'splitNumber', 'type', 'scale'],
  series: ['smooth', 'showSymbol', 'symbolSize', 'symbol', 'barWidth', 'step', 'lineStyle', 'itemStyle', 'label'],
  lineStyle: ['width', 'color', 'type', 'opacity'],
  itemStyle: ['color', 'opacity', 'borderWidth', 'borderColor'],
  label: ['show', 'position', 'color', 'fontSize', 'rotate'],
}
const enums: Record<string, string[]> = {
  orient: ['vertical', 'horizontal'],
  trigger: ['axis', 'item', 'none'],
  symbol: ['circle', 'rect', 'roundRect', 'triangle', 'diamond', 'none'],
  type: ['value', 'log', 'plain', 'scroll', 'solid', 'dashed', 'dotted'],
  step: ['start', 'middle', 'end'],
  position: ['top', 'bottom', 'left', 'right', 'inside', 'outside', 'center', 'insideTop', 'insideBottom'],
}
/** 严格限制传入 setOption 的键、值和嵌套深度，保存、预览、离线均复查。 */
export function validateOption(value: unknown): asserts value is Settings {
  if (!value || typeof value !== 'object' || Array.isArray(value) || JSON.stringify(value).length > 16384)
    throw Error('请输入不超过 16 KB 的 Option JSON 对象')
  function check(section: keyof typeof allowed, obj: unknown) {
    if (!obj || typeof obj !== 'object' || Array.isArray(obj)) throw Error(section + ' 必须是对象')
    for (const [key, v] of Object.entries(obj)) {
      if (!allowed[section].includes(key)) throw Error('不支持 ' + section + '.' + key)
      if (key === 'lineStyle' || key === 'itemStyle' || key === 'label') {
        check(key, v)
        continue
      }
      let valid = false
      if (['show', 'containLabel', 'confine', 'inverse', 'smooth', 'showSymbol', 'scale'].includes(key))
        valid = typeof v === 'boolean'
      else if (key === 'type')
        valid =
          (section === 'yAxis'
            ? ['log', 'value']
            : section === 'legend'
              ? ['plain', 'scroll']
              : ['solid', 'dashed', 'dotted']
          ).includes(String(v)) && typeof v === 'string'
      else if (enums[key]) valid = typeof v === 'string' && enums[key].includes(v)
      else if (key === 'name') valid = typeof v === 'string' && v.length <= 80 && !/[<>{}]/.test(v)
      else if (/color/i.test(key)) valid = typeof v === 'string' && /^#[a-f0-9]{6}$/i.test(v)
      else if (typeof v === 'string' && /^(top|left|right|bottom|barWidth)$/.test(key))
        valid = /^(?:\d{1,2}%|100%|center|top|left|right|bottom)$/.test(v)
      else if (typeof v === 'number' && Number.isFinite(v))
        valid =
          key === 'max' ||
          key === 'min' ||
          (v >= (key === 'rotate' ? -360 : 0) && v <= (key === 'opacity' ? 1 : key === 'splitNumber' ? 30 : 500))
      if (!valid) throw Error(section + '.' + key + ' 的值不受支持')
    }
  }
  for (const [key, v] of Object.entries(value)) {
    if (key === 'series' && Array.isArray(v) && v.length <= 40) v.forEach((item) => check('series', item))
    else if (key === 'legend' || key === 'grid' || key === 'tooltip' || key === 'xAxis' || key === 'yAxis') check(key, v)
    else throw Error('不支持 ' + key + '，数据、系列类型与交互由面板管理')
  }
}

/** 百分位采用线性插值，箱须取 1.5 IQR 范围内的实际观测点。 */
function box(values: number[]) {
  const sorted = [...values].sort((a, b) => a - b)
  const q = (p: number) => {
    const x = (sorted.length - 1) * p
    return sorted[Math.floor(x)] + (sorted[Math.ceil(x)] - sorted[Math.floor(x)]) * (x % 1)
  }
  const a = q(0.25),
    b = q(0.75),
    limit = 1.5 * (b - a)
  const inner = sorted.filter((x) => x >= a - limit && x <= b + limit)
  return [inner[0], a, q(0.5), b, inner.at(-1)!]
}

/** 重复的分类有独立序号。多系列仅在相同采样位置上堆叠，禁止按行号错配。 */
export function makeOption(data: ChartData, s: Settings, ink: string, edge: string, printing = false) {
  const { fields, categorical, xLabel } = data
  const kind = String(s.preset ?? 'line')
  if (!Object.hasOwn(presets, kind)) throw Error('未知图表类型')
  const opt = s.option ?? {}
  validateOption(opt)
  const values = fields.map((f) => f.rows.flatMap(([, y]) => (y === null ? [] : [y])))
  if (!fields.length || values.some((v) => !v.length)) throw Error('没有可用数值，请检查指标或表格数值列')
  const names = fields.map((f) => f.name)
  if (kind !== 'combo' && kind !== 'parallel' && new Set(fields.map((f) => f.unit).filter(Boolean)).size > 1)
    throw Error('系列单位不一致，可改用双轴或平行坐标')
  if (kind === 'combo' && fields.length !== 2) throw Error('双轴组合图需要恰好两个系列')
  const colors = palette.map((v, i) =>
    Array.isArray(s.colors) && typeof s.colors[i] === 'string' && /^#[a-f0-9]{6}$/i.test(s.colors[i]) ? s.colors[i] : v,
  )
  const log = (opt.yAxis as Settings)?.type
    ? (opt.yAxis as Settings).type === 'log'
    : s.y === 'log' || (s.y === 'auto' && values.every((v) => v.every((y) => y > 0)))
  const compact = !printing && s.showSource !== false
  const shortNames = new Map(fields.map((f) => [f.name, (compact && f.shortName) || f.name]))
  const legend = {
    formatter: (name: string) => shortNames.get(name) ?? name,
    show: s.legend !== false,
    type: printing ? 'plain' : 'scroll',
    top: 2,
    left: 'center',
    textStyle: { color: ink, fontSize: 11 },
    ...(opt.legend as Settings),
  }
  const base = {
    color: colors,
    animation: false,
    backgroundColor: 'transparent',
    textStyle: { color: ink, fontFamily: 'Arial, sans-serif' },
    legend,
    tooltip: {
      trigger: 'item',
      ...(opt.tooltip as Settings),
      renderMode: 'richText',
      confine: true,
      show: !printing && (opt.tooltip as Settings)?.show !== false,
    },
    grid: {
      top: legend.show ? 45 : 20,
      left: 57,
      right: kind === 'combo' ? 56 : 23,
      bottom: 42,
      ...(opt.grid as Settings),
    },
  }
  const style = (i: number): Settings => (Array.isArray(opt.series) ? (opt.series[i] ?? {}) : {})
  const axis = {
    axisLine: { lineStyle: { color: edge } },
    axisLabel: { color: ink, hideOverlap: true },
    nameTextStyle: { color: ink },
    splitLine: { show: s.grid !== false, lineStyle: { color: edge, type: 'dashed' } },
  }
  const labels = fields[0].rows.map(([x]) => String(x))
  const aligned = fields.every((f) => f.rows.length === labels.length && f.rows.every(([x], i) => String(x) === labels[i]))
  if (kind === 'boxplot') {
    if (log && values.some((v) => v.some((y) => y <= 0))) throw Error('对数轴要求所有观测值大于零')
    const boxes = values.map(box)
    const outliers = values.flatMap((v, j) =>
      v
        .filter((y) => y < boxes[j][0] || y > boxes[j][4])
        .map((y) => ({ value: [j, y], itemStyle: { color: colors[j % colors.length] } })),
    )
    return {
      ...base,
      grid: { ...base.grid, top: 20, bottom: 54 },
      xAxis: {
        ...axis,
        type: 'category',
        data: names,
        axisLabel: {
          ...axis.axisLabel,
          formatter: (name: string) => shortNames.get(name) ?? name,
          width: 146,
          overflow: 'truncate',
          rotate: names.length > 5 ? 18 : 0,
        },
      },
      yAxis: { ...axis, type: log ? 'log' : 'value', scale: true },
      series: [
        {
          type: kind,
          data: boxes.map((value, i) => ({
            value,
            itemStyle: { borderColor: colors[i % colors.length], color: colors[i % colors.length] + '30' },
          })),
          ...style(0),
        },
        { type: 'scatter', data: outliers },
      ],
    }
  }
  if (kind === 'heatmap') {
    if (!aligned) throw Error('矩阵要求各系列横轴完全对齐')
    const points = fields.flatMap((f, j) => f.rows.flatMap(([, y], i) => (y === null ? [] : [[i, j, y]])))
    const high = points.reduce((a, p) => Math.max(p[2], a), -Infinity),
      low = points.reduce((a, p) => Math.min(p[2], a), Infinity)
    return {
      ...base,
      grid: { ...base.grid, bottom: 80, left: 12, containLabel: true },
      xAxis: { ...axis, type: 'category', data: labels },
      yAxis: { ...axis, type: 'category', data: names },
      visualMap: {
        min: low,
        max: high,
        orient: 'horizontal',
        bottom: 0,
        left: 'center',
        textStyle: { color: ink },
        inRange: { color: ['#e5f3ff', colors[0]] },
      },
      series: [{ type: 'heatmap', data: points, ...style(0) }],
    }
  }
  if (kind === 'parallel') {
    if (!aligned || fields.length < 2) throw Error('平行坐标需要至少两个横轴一致的系列')
    const rows = labels.map((_, i) => fields.map((f) => f.rows[i][1])).filter((row) => !row.includes(null))
    if (!rows.length) throw Error('没有完整的平行坐标样本')
    return {
      ...base,
      parallel: { left: '14%', right: '14%', top: 55, bottom: 32 },
      parallelAxis: names.map((name, dim) => ({ ...axis, name, dim, type: 'value' })),
      series: [{ type: kind, data: rows, ...style(0) }],
    }
  }
  if (!axisTypes.includes(kind)) {
    // 历史曲线仅取各系列末次实测值。分类表按所选数值列逐行展示。
    const rows =
      categorical && fields.length === 1
        ? fields[0].rows.map(([k, v]) => ({ name: String(k), value: v }))
        : fields.map((f) => ({ name: f.name, value: f.rows.at(-1)?.[1] }))
    if (categorical && fields.length !== 1) throw Error('请为分类图选择一个数值列')
    if (rows.some((r) => r.value == null || r.value < 0) || !rows.some((r) => r.value! > 0))
      throw Error('此图需非负、非空且总和大于零的数值')
    if (new Set(rows.map((v) => v.name)).size !== rows.length) throw Error('分类名称重复，请更换分类列')
    if (rows.length > 80) throw Error('分类超过 80 项，请换用坐标图')
    const max = Math.max(...rows.map((r) => r.value!))
    if (kind === 'radar') {
      if (rows.length < 3) throw Error('雷达图至少需要三个维度')
      return {
        ...base,
        radar: { indicator: rows.map((r) => ({ name: r.name, max })), radius: '60%', axisName: { color: ink } },
        series: [{ type: kind, data: [{ value: rows.map((r) => r.value) }], ...style(0) }],
      }
    }
    const root = { name: '全部', children: rows }
    const series =
      kind === 'sankey'
        ? {
            type: kind,
            data: [{ name: '总量' }, ...rows],
            links: rows.map((r) => ({ source: '总量', target: r.name, value: r.value })),
          }
        : kind === 'tree'
          ? { type: kind, data: [root], right: '30%' }
          : kind === 'treemap'
            ? { type: kind, data: rows, roam: !printing, breadcrumb: { show: false } }
            : kind === 'sunburst'
              ? { type: kind, data: rows }
              : kind === 'funnel'
                ? { type: kind, data: rows, max, top: 45, bottom: 18 }
                : {
                    type: 'pie',
                    data: rows,
                    center: ['50%', '55%'],
                    radius: kind === 'ring' ? ['36%', '66%'] : '66%',
                    avoidLabelOverlap: true,
                  }
    if (kind === 'sankey' && rows.some((r) => r.name === '总量')) throw Error('请更换与根节点“总量”重名的分类')
    return { ...base, series: [{ ...series, ...style(0) }] }
  }
  const horizontal = kind === 'horizontal',
    stacked = kind.startsWith('stacked'),
    combo = kind === 'combo'
  if (stacked && !aligned) throw Error('堆叠图要求各系列横轴完全对齐')
  if (log && (stacked || values.some((v) => v.some((y) => y <= 0)))) throw Error('对数轴不支持堆叠或非正值，请切换线性轴')
  const category = categorical || horizontal || kind === 'bar' || kind === 'stacked' || combo
  if (category && !aligned) throw Error('分类轴需要一致的采样点，请改用折线或散点图')
  const xAxis = {
    ...axis,
    name: xLabel,
    nameLocation: 'center',
    nameGap: 26,
    splitLine: { show: false },
    ...(!category && fields.some((f) => f.rows.some((r) => r[0] !== f.rows[0][0]))
      ? { min: 'dataMin', max: 'dataMax' }
      : {}),
    ...(!category && Array.isArray(s.step_range) && s.step_range[0] < s.step_range[1]
      ? { min: s.step_range[0], max: s.step_range[1], minInterval: 1 }
      : {}),
    ...(opt.xAxis as Settings),
    type: category ? 'category' : 'value',
    ...(category ? { data: labels } : { scale: true, minInterval: 1 }),
  }
  const yAxis = { ...axis, type: log ? 'log' : 'value', ...(opt.yAxis as Settings) }
  const series = fields.map((f, i) => {
    const bar = kind === 'bar' || kind === 'stacked' || horizontal || (combo && i === 0)
    const scatter = kind === 'scatter'
    const width = typeof s.weight === 'number' ? Math.max(1, Math.min(6, s.weight)) : 2
    return {
      type: bar ? 'bar' : scatter ? 'scatter' : 'line',
      name: f.name,
      datasetIndex: i,
      encode: horizontal ? { x: 1, y: 0 } : { x: 0, y: 1 },
      ...(combo ? { yAxisIndex: i } : {}),
      ...(stacked ? { stack: 'values' } : {}),
      ...(kind === 'area' || kind === 'stackedArea' ? { areaStyle: { opacity: 0.16 } } : {}),
      ...(kind === 'step' ? { step: 'end' } : {}),
      smooth: s.smooth === true,
      symbolSize: width + 3,
      showSymbol: f.rows.length < 24,
      lineStyle: { width },
      ...style(i),
    }
  })
  const extent =
    Array.isArray(s.extent) &&
    s.extent.length === 2 &&
    s.extent.every((x) => typeof x === 'number' && x >= 0 && x <= 100) &&
    s.extent[0] < s.extent[1]
      ? s.extent
      : [0, 100]
  return {
    ...base,
    tooltip: { ...base.tooltip, trigger: (opt.tooltip as Settings)?.trigger ?? (kind === 'scatter' ? 'item' : 'axis') },
    dataset: fields.map((f) => ({
      sourceHeader: false,
      dimensions: ['X', 'Y'],
      source: f.rows.map(([x, y], index) => [category ? index : x, y]),
    })),
    xAxis: horizontal ? yAxis : xAxis,
    yAxis: horizontal ? xAxis : combo ? [yAxis, { ...yAxis, position: 'right' }] : yAxis,
    dataZoom: [
      {
        type: 'inside',
        ...(horizontal ? { yAxisIndex: 0 } : { xAxisIndex: 0 }),
        start: extent[0],
        end: extent[1],
        zoomOnMouseWheel: 'ctrl',
        moveOnMouseMove: !printing,
        disabled: printing,
      },
    ],
    toolbox: {
      show: !printing,
      left: -1000,
      feature: { dataZoom: horizontal ? { xAxisIndex: false } : { yAxisIndex: false } },
    },
    brush: { toolbox: [], brushMode: 'single', ...(horizontal ? { yAxisIndex: 0 } : { xAxisIndex: 0 }) },
    series,
  }
}
