/** 使用全部原始点绘制科学曲线（1:1 复刻设计图样式）；打印时由同一数据生成 SVG。 */
import { useEffect, useMemo, useRef, useState } from 'react'
import { Alert } from 'antd'
import uPlot from 'uplot'
import 'uplot/dist/uPlot.min.css'
import { identity } from '../../api/types'
import { JOB_COLORS, formatSci } from '../../theme/theme'
import { align, logTicks, smoothValues, seriesCsv, type Series } from './data'

export { align, logTicks, seriesCsv } from './data'
export type { Point, Series } from './data'
export interface CurveSettings {
  y?: 'linear' | 'log'
  smooth?: number
  range?: { x?: [number, number]; y?: [number, number] }
  zoom?: 'x' | 'y' | 'xy'
}

/** 导出原始 CSV，释放对象 URL 避免内存泄漏。 */
export function downloadSeriesCsv(title: string, series: Series[]) {
  const url = URL.createObjectURL(new Blob(['\uFEFF', seriesCsv(series)], { type: 'text/csv;charset=utf-8' }))
  const link = document.createElement('a')
  link.href = url
  link.download = `${(title || 'metrics').replaceAll('/', '_')}.csv`
  link.click()
  window.setTimeout(() => URL.revokeObjectURL(url), 1000)
}

/** 对数轴边界取整到一位有效数字。 */
function niceLogBound(v: number, fn: (n: number) => number): number {
  const exp = Math.floor(Math.log10(v))
  return Number(`${fn(Number((v / 10 ** exp).toFixed(6)))}e${exp}`)
}

/** 对数轴刻度：宽范围显示 1/2/5 幂次，极窄缩放范围自动切换线性等分，避免 uPlot 异常。 */
function displayLogTicks(a: number, b: number): number[] {
  if (!(a > 0 && b > a)) return logTicks(a, b)
  const span = Math.log10(b / a)
  const out: number[] = []
  if (span >= 1) {
    const lo = Math.floor(Math.log10(a))
    const hi = Math.ceil(Math.log10(b))
    const mults = span > 2.5 ? [1] : [1, 2, 5]
    for (let e = lo; e <= hi; e++) {
      for (const m of mults) {
        const v = Number(`${m}e${e}`)
        if (v >= a && v <= b) out.push(v)
      }
    }
    return out.length ? out : [a, b]
  }
  const raw = (b - a) / 5
  const p = 10 ** Math.floor(Math.log10(raw))
  const step = [1, 2, 5, 10].map(m => m * p).find(v => v >= raw) ?? raw
  if (!(step > 0)) return [a, b]
  for (let k = Math.ceil(a / step); k * step <= b && out.length < 12; k++) {
    out.push(Number((k * step).toPrecision(12)))
  }
  return out.length ? out : [a, b]
}

/** 曲线图支持连续框选、Ctrl/⌘ 滚轮缩放、悬浮数值提示和双击还原，范围随元素保存。 */
export function Curve({
  series,
  settings: storedSettings,
  overlayMetric,
  onChange: storeChange,
}: {
  series: Series[]
  settings: CurveSettings
  overlayMetric?: string
  onChange?: (value: CurveSettings) => void
}) {
  const [settings, setSettings] = useState(storedSettings)
  useEffect(() => setSettings(storedSettings), [storedSettings])

  const onChange = (value: CurveSettings) => {
    setSettings(value)
    storeChange?.(value)
  }

  const root = useRef<HTMLDivElement>(null)
  const plotRef = useRef<uPlot | null>(null)
  const current = useRef({ settings, onChange })
  current.current = { settings, onChange }

  const [size, setSize] = useState({ width: 520, height: 220 })
  const [tip, setTip] = useState<{ x: number; y: number; step: number; values: (number | null)[] } | null>(null)

  const useLog = settings.y !== 'linear'
  const smooth = Math.min(0.999, Math.max(0, Number(settings.smooth ?? 0)))
  const data = useMemo(() => align(series, smooth, useLog), [series, smooth, useLog])
  const raw = useMemo(() => align(series, 0, useLog), [series, useLog])

  const total = useMemo(() => series.reduce((count, line) => count + line.points.length, 0), [series])
  const [liveVisible, setLiveVisible] = useState<number | null>(null)
  const visible = useMemo(() => {
    if (liveVisible !== null) return liveVisible
    if (!settings.range?.x && !settings.range?.y) return total
    return series.reduce(
      (count, line) =>
        count +
        line.points.filter(
          point =>
            (!settings.range?.x || (point.step >= settings.range.x[0] && point.step <= settings.range.x[1])) &&
            (!settings.range?.y || (point.value !== null && point.value >= settings.range.y[0] && point.value <= settings.range.y[1])),
        ).length,
      0,
    )
  }, [liveVisible, series, settings.range, total])

  const invalidLog = useLog && series.some(line => line.points.some(point => point.value !== null && point.value <= 0))
  const zoomed = Boolean(settings.range?.x || settings.range?.y)

  useEffect(() => {
    const element = root.current
    if (!element) return
    const measure = () => {
      const next = { width: Math.max(180, element.clientWidth), height: Math.max(140, element.clientHeight || 220) }
      setSize(prev => (prev.width === next.width && prev.height === next.height ? prev : next))
    }
    const observer = new ResizeObserver(measure)
    observer.observe(element)
    measure()
    return () => observer.disconnect()
  }, [])

  useEffect(() => {
    const el = root.current
    if (!el || !data[0].length) return

    const plotData: (number | null)[][] = [data[0]]
    const uSeries: uPlot.Series[] = [{}]
    series.forEach((line, idx) => {
      const color = line.color ?? JOB_COLORS[idx % JOB_COLORS.length]
      if (smooth > 0) {
        plotData.push(raw[idx + 1])
        uSeries.push({ stroke: color + '3d', width: 1, points: { show: false }, spanGaps: true })
        plotData.push(data[idx + 1])
        uSeries.push({ stroke: color, width: 2, spanGaps: true, points: { size: 5, fill: '#fff' } })
      } else {
        plotData.push(data[idx + 1])
        uSeries.push({ stroke: color, width: 2, spanGaps: true, points: { size: 5, fill: '#fff' } })
      }
    })

    const axisStyle = {
      stroke: '#5b6670',
      font: '11px Inter, sans-serif',
      grid: { stroke: '#e6e9ed', width: 1 },
      ticks: { show: false },
    }

    const options: uPlot.Options = {
      width: el.clientWidth || size.width,
      height: el.clientHeight || size.height,
      legend: { show: false },
      series: uSeries,
      scales: {
        x: { time: false },
        y: useLog
          ? {
              distr: 3,
              range: (_u, a, b) => (a > 0 && b >= a ? [niceLogBound(a, Math.floor), niceLogBound(b, Math.ceil)] : [1e-4, 1]),
            }
          : { distr: 1 },
      },
      axes: [
        {
          ...axisStyle,
          size: 26,
          values: (_u, vals) => vals.map(v => (v == null ? '' : Math.round(v).toLocaleString('en-US'))),
        },
        {
          ...axisStyle,
          size: 52,
          ...(useLog
            ? {
                splits: (_u, _axisIdx, min, max) => displayLogTicks(min, max),
                filter: (_u, vals) => vals,
                grid: { stroke: '#e6e9ed', width: 1, filter: (_u: uPlot, vals: number[]) => vals },
              }
            : {}),
          values: (_u, vals) =>
            vals.map(v => {
              if (v == null) return ''
              if (useLog) return Number(v.toPrecision(4)).toExponential().replace('e+', 'e')
              return formatSci(v)
            }),
        },
      ],
      cursor: {
        drag: { x: settings.zoom !== 'y', y: settings.zoom !== 'x', uni: 10, setScale: true },
        points: {
          size: 7,
          fill: (u, i) => {
            const stroke = u.series[i]?.stroke
            return typeof stroke === 'function' ? String(stroke(u, i)) : String(stroke ?? '#2a78d6')
          },
        },
      },
      hooks: {
        setCursor: [
          u => {
            const idx = u.cursor.idx
            if (idx == null || (u.cursor.left ?? -1) < 0) {
              setTip(null)
              return
            }
            const stepVal = u.data[0][idx]
            const values = series.map((_, k) => {
              const col = u.data[smooth > 0 ? 2 * k + 2 : k + 1]
              const val = col?.[idx]
              return typeof val === 'number' && Number.isFinite(val) ? val : null
            })
            setTip({ x: u.cursor.left ?? 0, y: u.cursor.top ?? 0, step: stepVal, values })
          },
        ],
        setScale: [
          (u, key) => {
            if (key !== 'x') return
            const min = u.scales.x.min
            const max = u.scales.x.max
            if (min == null || max == null) return
            let count = 0
            for (const line of series) {
              for (const point of line.points) {
                if (point.step >= min && point.step <= max) count++
              }
            }
            setLiveVisible(count)
          },
        ],
      },
    }

    const plot = new uPlot(options, plotData as uPlot.AlignedData, el)
    plotRef.current = plot

    const readRange = () => {
      const x = [plot.scales.x.min, plot.scales.x.max] as [number, number]
      const y = [plot.scales.y.min, plot.scales.y.max] as [number, number]
      if (!x.every(Number.isFinite)) return null
      return y.every(Number.isFinite) ? { x, y } : { x }
    }

    let down = false
    let selectTimer: number | undefined
    let wheelTimer: number | undefined
    const onDown = () => {
      down = true
    }
    const onUp = () => {
      if (down && plot.select.width + plot.select.height > 4) {
        window.clearTimeout(selectTimer)
        selectTimer = window.setTimeout(() => {
          const nextRange = readRange()
          if (nextRange) current.current.onChange?.({ ...current.current.settings, range: nextRange })
        }, 30)
      }
      down = false
    }
    const wheel = (event: WheelEvent) => {
      if (!event.ctrlKey && !event.metaKey) return
      event.preventDefault()
      const rect = plot.over.getBoundingClientRect()
      const center = plot.posToVal(event.clientX - rect.left, 'x')
      const min = plot.scales.x.min!
      const max = plot.scales.x.max!
      const all = plot.data[0]
      const factor = event.deltaY < 0 ? 0.8 : 1.25
      const nextMin = Math.max(all[0], center - (center - min) * factor)
      const nextMax = Math.min(all[all.length - 1], center + (max - center) * factor)
      if (Number.isFinite(nextMin) && Number.isFinite(nextMax) && nextMax > nextMin) {
        plot.setScale('x', { min: nextMin, max: nextMax })
        window.clearTimeout(wheelTimer)
        wheelTimer = window.setTimeout(() => {
          const nextRange = readRange()
          if (nextRange) current.current.onChange?.({ ...current.current.settings, range: nextRange })
        }, 250)
      }
    }

    const restore = () => current.current.onChange?.({ ...current.current.settings, range: undefined })
    plot.over.addEventListener('mousedown', onDown)
    window.addEventListener('mouseup', onUp, true)
    plot.over.addEventListener('wheel', wheel, { passive: false })
    plot.over.addEventListener('dblclick', restore)

    return () => {
      window.clearTimeout(selectTimer)
      window.clearTimeout(wheelTimer)
      plot.over.removeEventListener('mousedown', onDown)
      window.removeEventListener('mouseup', onUp, true)
      plot.over.removeEventListener('wheel', wheel)
      plot.over.removeEventListener('dblclick', restore)
      plotRef.current = null
      plot.destroy()
    }
  }, [data, raw, series, smooth, useLog, settings.zoom])

  useEffect(() => {
    const plot = plotRef.current
    if (!plot) return
    plot.setSize({ width: size.width, height: size.height })
  }, [size.width, size.height])

  const rangeKey = JSON.stringify(settings.range ?? null)
  useEffect(() => {
    const plot = plotRef.current
    if (!plot) return
    if (settings.range?.x || settings.range?.y) {
      plot.batch(() => {
        if (settings.range?.x) plot.setScale('x', { min: settings.range.x[0], max: settings.range.x[1] })
        if (settings.range?.y && (!useLog || settings.range.y[0] > 0)) {
          plot.setScale('y', { min: settings.range.y[0], max: settings.range.y[1] })
        }
      })
    } else {
      setLiveVisible(null)
      plot.setData(plot.data, true)
    }
  }, [data, rangeKey, useLog])

  const countText =
    zoomed && visible !== total
      ? `${visible.toLocaleString('en-US')} / ${total.toLocaleString('en-US')} 个点`
      : `${total.toLocaleString('en-US')} 个点`

  return (
    <div className="chart">
      <div className="legend2">
        {series.map((line, idx) => (
          <span key={line.key + idx}>
            <i className="dot" style={{ background: line.color ?? JOB_COLORS[idx % JOB_COLORS.length] }} />
            {line.key}
          </span>
        ))}
        <em>
          {overlayMetric ? `${overlayMetric} · ` : ''}
          {countText}
        </em>
        {zoomed && (
          <button type="button" onClick={() => onChange({ ...settings, range: undefined })}>
            还原
          </button>
        )}
      </div>
      {new Set(series.map(line => line.unit).filter(Boolean)).size > 1 && (
        <Alert type="warning" title="这些指标的单位不同，请确认放在同一纵轴是否适合比较" style={{ marginBottom: 4 }} />
      )}
      {invalidLog && (
        <Alert type="info" title="非正值保留在原始数据中，对数轴不显示这些点" style={{ marginBottom: 4 }} />
      )}
      <div className="uwrap report-curve-screen" ref={root}>
        {tip && (
          <div
            className="tip"
            style={{
              left: Math.min(tip.x + 64, Math.max(8, size.width - 196)),
              top: Math.max(4, Math.min(tip.y, Math.max(4, size.height - 56 - series.length * 18))),
            }}
          >
            <div>步 {Math.round(tip.step).toLocaleString('en-US')}</div>
            {series.map((line, idx) => (
              <div key={line.key + idx}>
                <i className="dot" style={{ background: line.color ?? JOB_COLORS[idx % JOB_COLORS.length] }} />
                {line.key} {formatSci(tip.values[idx])}
              </div>
            ))}
          </div>
        )}
      </div>
      <CurveSvg series={series} settings={settings} />
    </div>
  )
}

/** 打印使用 SVG 路径，曲线与在线范围相同，不把 Canvas 位图冒充矢量。 */
export function CurveSvg({ series, settings }: { series: Series[]; settings: CurveSettings }) {
  const clipId = useMemo(() => identity('curve'), [])
  const useLog = settings.y !== 'linear'
  const points = series
    .flatMap(line => line.points)
    .filter(point => point.value !== null && Number.isFinite(point.value) && (!useLog || point.value! > 0))
  if (!points.length) return null
  const xs = points.map(point => point.step)
  const ys = points.map(point => point.value!)
  const extent = (values: number[]): [number, number] => {
    let min = Infinity
    let max = -Infinity
    for (const value of values) {
      min = Math.min(min, value)
      max = Math.max(max, value)
    }
    return min === max ? [min - (Math.abs(min) || 1) * 0.05, max + (Math.abs(max) || 1) * 0.05] : [min, max]
  }
  const [xmin, xmax] = settings.range?.x ?? extent(xs)
  const [ymin, ymax] = settings.range?.y && (!useLog || settings.range.y[0] > 0) ? settings.range.y : extent(ys)
  const ymap = (value: number) => (useLog ? Math.log10(value) : value)
  const low = ymap(useLog ? Math.max(Number.MIN_VALUE, ymin) : ymin)
  const high = ymap(ymax)
  const x = (value: number) => 104 + ((value - xmin) / (xmax - xmin || 1)) * 652
  const y = (value: number) => 310 - ((ymap(value) - low) / (high - low || 1)) * 276
  /** 少量易读刻度使用真实数据域，非正值不伪装成接近零的对数。 */
  const label = (v: number) => (Math.abs(v) > 99999 || (v !== 0 && Math.abs(v) < 0.001))
    ? v.toExponential(2) : String(Number(v.toPrecision(4)))
  const ticks = Array.from({ length: 5 }, (_, i) => i / 4)
  const step = (xmax - xmin) / 4
  const xsTicks = [...new Set(ticks.map(t => {
    const v = xmin + t * (xmax - xmin)
    return Number.isInteger(xmin) && Number.isInteger(xmax) && step >= 1 ? Math.round(v) : v
  }))]
  const ysTicks = ticks.map(t => useLog ? 10 ** (low + (high - low) * t) : ymin + (ymax - ymin) * t)

  return (
    <svg className="report-curve-print" viewBox="0 0 800 368" role="img" aria-label="指标曲线">
      <defs>
        <clipPath id={clipId}>
          <rect x="101" y="31" width="658" height="282" />
        </clipPath>
      </defs>
      <g fontSize="18" fill="#42576b" fontFamily="Arial, sans-serif">
        {ysTicks.map((v, i) => (
          <g key={i}>
            <path d={`M104 ${y(v)}H756`} fill="none" stroke="#dce5ec" strokeWidth="1.5" />
            <text x="94" y={y(v) + 6} textAnchor="end">{label(v)}</text>
          </g>
        ))}
        {xsTicks.map((v, i) => <text key={i} x={x(v)} y="339" textAnchor="middle">{label(v)}</text>)}
        <text x="430" y="364" textAnchor="middle">Step</text>
        {useLog && <text x="104" y="21">log₁₀</text>}
      </g>
      <path d="M104 34V310H756" fill="none" stroke="#8a9caf" strokeWidth="1.5" />
      <g clipPath={`url(#${clipId})`}>
        {series.flatMap((line, index) =>
          (Number(settings.smooth ?? 0) > 0 ? [0, Number(settings.smooth)] : [0]).map((amount, layer) => {
            let open = false
            const values = smoothValues(line.points, amount)
            const path = line.points
              .map((point, offset) => {
                const value = values[offset]
                if (value === null || (useLog && value <= 0)) {
                  open = false
                  return ''
                }
                const result = `${open ? 'L' : 'M'}${x(point.step).toFixed(3)} ${y(value).toFixed(3)}${open ? '' : 'l0 0'}`
                open = true
                return result
              })
              .join('')
            return (
              <path
                key={line.key + index + '-' + layer}
                d={path}
                fill="none"
                stroke={line.color ?? JOB_COLORS[index % JOB_COLORS.length]}
                opacity={Number(settings.smooth ?? 0) > 0 && layer === 0 ? 0.25 : 1}
                strokeWidth={layer === 0 ? 2.8 : 3.2}
                strokeLinecap="round"
              />
            )
          }),
        )}
      </g>
    </svg>
  )
}
