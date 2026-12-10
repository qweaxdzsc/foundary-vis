/** 使用全部原始点绘制科学曲线；打印时由同一数据生成SVG。 */
import { identity } from '../../api/types'
import { useEffect, useMemo, useRef, useState } from 'react'
import { Alert, Button, Space } from 'antd'
import uPlot from 'uplot'
import 'uplot/dist/uPlot.min.css'

import { align, logTicks, smoothValues, seriesCsv, type Series } from './data'
export { align, logTicks, seriesCsv } from './data'
export type { Point, Series } from './data'
export interface CurveSettings { y?: 'linear' | 'log'; smooth?: number; range?: { x?: [number, number]; y?: [number, number] }; zoom?: 'x' | 'y' | 'xy' }

/** 导出浏览器文件，释放对象URL以免长时间编辑泄漏媒体内存。 */
function downloadCsv(series: Series[]) {
  const url = URL.createObjectURL(new Blob(['\uFEFF', seriesCsv(series)], { type: 'text/csv;charset=utf-8' }))
  const link = document.createElement('a'); link.href = url; link.download = 'metrics.csv'; link.click()
  window.setTimeout(() => URL.revokeObjectURL(url), 1000)
}

/** 曲线图支持连续框选、控制键滚轮和双击还原，范围随元素保存。 */
export function Curve({ series, settings: storedSettings, onChange: storeChange }: { series: Series[]; settings: CurveSettings; onChange?: (value: CurveSettings) => void }) {
  const [settings, setSettings] = useState(storedSettings)
  useEffect(() => setSettings(storedSettings), [storedSettings])
  /** 在线编辑保存范围，阅读和离线模式只改变当前阅读视图。 */
  const onChange = (value: CurveSettings) => { setSettings(value); storeChange?.(value) }
  const root = useRef<HTMLDivElement>(null), current = useRef({ settings, onChange }), [size, setSize] = useState({ width: 600, height: 260 })
  current.current = { settings, onChange }
  const smooth = Math.min(0.999, Math.max(0, Number(settings.smooth ?? 0)))
  const data = useMemo(() => align(series, smooth, settings.y === 'log'), [series, smooth, settings.y])
  const raw = useMemo(() => align(series, 0, settings.y === 'log'), [series, settings.y])
  const colors = ['#1677ff', '#18a57b', '#a75bd5', '#e07b28', '#d84c6f', '#19a6b8', '#6877d5', '#8c9d32']
  const total = series.reduce((count, line) => count + line.points.length, 0)
  const visible = series.reduce((count, line) => count + line.points.filter(point => (!settings.range?.x || point.step >= settings.range.x[0] && point.step <= settings.range.x[1]) && (!settings.range?.y || point.value !== null && point.value >= settings.range.y[0] && point.value <= settings.range.y[1])).length, 0)
  const invalidLog = settings.y === 'log' && series.some(line => line.points.some(point => point.value !== null && point.value <= 0))

  useEffect(() => {
    const element = root.current!
    const measure = () => { const next = { width: Math.max(200, element.clientWidth), height: Math.max(180, element.clientHeight || 260) }; setSize(previous => previous.width === next.width && previous.height === next.height ? previous : next) }
    const observer = new ResizeObserver(measure)
    observer.observe(element); measure()
    return () => observer.disconnect()
  }, [])

  useEffect(() => {
    if (!root.current || !data[0].length) return
    const plotData = smooth > 0 ? [data[0], ...raw.slice(1), ...data.slice(1)] : data
    const lines = smooth > 0 ? [...series.map((line, index) => ({ label: line.key + ' 原始', stroke: (line.color ?? colors[index % colors.length]) + '44', width: 1, spanGaps: true })), ...series.map((line, index) => ({ label: line.key, stroke: line.color ?? colors[index % colors.length], width: 1.5, spanGaps: true }))] : series.map((line, index) => ({ label: line.key, stroke: line.color ?? colors[index % colors.length], width: 1.5, spanGaps: true }))
    const options: uPlot.Options = {
      width: size.width, height: Math.max(130, size.height - 32), legend: { show: true }, series: [{}, ...lines],
      scales: { x: { time: false, ...(settings.range?.x ? { range: settings.range.x } : {}) }, y: { distr: settings.y === 'log' ? 3 : 1, ...(settings.range?.y && (settings.y !== 'log' || settings.range.y[0] > 0) ? { range: settings.range.y } : {}) } },
      axes: [{ label: 'Step' }, { ...(settings.y === 'log' ? { splits: (_plot, _axis, min, max) => logTicks(min, max), values: (_plot, values) => values.map(value => value.toExponential(1)) } : {}) }],
      cursor: { drag: { x: settings.zoom !== 'y', y: settings.zoom !== 'x', setScale: true } },
      hooks: { setSelect: [plot => {
        if (!current.current.onChange || plot.select.width < 2 && plot.select.height < 2) return
        requestAnimationFrame(() => {
          const x = [plot.scales.x.min, plot.scales.x.max] as [number, number], y = [plot.scales.y.min, plot.scales.y.max] as [number, number]
          if (x.every(Number.isFinite) && y.every(Number.isFinite)) current.current.onChange?.({ ...current.current.settings, range: { x, y } })
        })
      }] },
    }
    const plot = new uPlot(options, plotData as uPlot.AlignedData, root.current)
    /** 明确控制键才滚轮缩放，普通滚轮继续滚动报告。 */
    const wheel = (event: WheelEvent) => {
      if (!event.ctrlKey && !event.metaKey) return
      event.preventDefault()
      const rectangle = plot.over.getBoundingClientRect(), center = plot.posToVal(event.clientX - rectangle.left, 'x')
      const min = plot.scales.x.min!, max = plot.scales.x.max!, factor = event.deltaY > 0 ? 1.25 : 0.8
      const range: [number, number] = [center + (min - center) * factor, center + (max - center) * factor]
      if (range.every(Number.isFinite)) current.current.onChange?.({ ...current.current.settings, range: { ...current.current.settings.range, x: range } })
    }
    /** 还原后范围从设置删除，保留全部原始点。 */
    const restore = () => current.current.onChange?.({ ...current.current.settings, range: undefined })
    plot.over.addEventListener('wheel', wheel, { passive: false }); plot.over.addEventListener('dblclick', restore)
    return () => { plot.over.removeEventListener('wheel', wheel); plot.over.removeEventListener('dblclick', restore); plot.destroy() }
  }, [data, raw, series, size.width, size.height, smooth, settings.y, settings.zoom, JSON.stringify(settings.range)])

  return <div className="report-curve"><div className="report-curve-toolbar"><span>{visible.toLocaleString()} / {total.toLocaleString()} 点</span><Space><Button type="text" size="small" onClick={() => onChange?.({ ...settings, range: undefined })}>还原</Button><Button type="text" size="small" onClick={() => downloadCsv(series)}>原始CSV</Button></Space></div>{new Set(series.map(line => line.unit).filter(Boolean)).size > 1 && <Alert type="warning" title="这些指标的单位不同，请确认放在同一纵轴是否适合比较"/>}{invalidLog && <Alert type="info" title="非正值保留在原始数据中，对数轴不显示这些点"/>}<div className="report-curve-screen report-uplot" ref={root}/><CurveSvg series={series} settings={settings}/></div>
}

/** 打印使用SVG路径，曲线与在线范围相同，不把Canvas位图冒充矢量。 */
export function CurveSvg({ series, settings }: { series: Series[]; settings: CurveSettings }) {
  const clipId = useMemo(() => identityForSvg(), [])
  const points = series.flatMap(line => line.points).filter(point => point.value !== null && Number.isFinite(point.value) && (settings.y !== 'log' || point.value! > 0))
  if (!points.length) return null
  const xs = points.map(point => point.step), ys = points.map(point => point.value!)
  const extent = (values: number[]): [number, number] => { let min = Infinity, max = -Infinity; for (const value of values) { min = Math.min(min, value); max = Math.max(max, value) } return min === max ? [min - (Math.abs(min) || 1) * 0.05, max + (Math.abs(max) || 1) * 0.05] : [min, max] }
  const [xmin, xmax] = settings.range?.x ?? extent(xs), [ymin, ymax] = settings.range?.y && (settings.y !== 'log' || settings.range.y[0] > 0) ? settings.range.y : extent(ys)
  const ymap = (value: number) => settings.y === 'log' ? Math.log10(value) : value
  const low = ymap(settings.y === 'log' ? Math.max(Number.MIN_VALUE, ymin) : ymin), high = ymap(ymax)
  const x = (value: number) => 55 + (value - xmin) / (xmax - xmin || 1) * 715, y = (value: number) => 245 - (ymap(value) - low) / (high - low || 1) * 220
  return <svg className="report-curve-print" viewBox="0 0 800 280" role="img" aria-label="指标曲线"><defs><clipPath id={clipId}><rect x="55" y="25" width="715" height="220"/></clipPath></defs><path d="M55 25V245H770" fill="none" stroke="#667085"/><text x="55" y="265" fontSize="11">{xmin}</text><text x="740" y="265" fontSize="11">{xmax}</text><text x="5" y="30" fontSize="11">{ymax.toPrecision(3)}</text><text x="5" y="245" fontSize="11">{ymin.toPrecision(3)}</text><g clipPath={`url(#${clipId})`}>{series.flatMap((line, index) => (Number(settings.smooth ?? 0) > 0 ? [0, Number(settings.smooth)] : [0]).map((amount, layer) => { let open = false; const values = smoothValues(line.points, amount); const path = line.points.map((point, offset) => { const value = values[offset]; if (value === null || settings.y === 'log' && value <= 0) { open = false; return '' } const result = `${open ? 'L' : 'M'}${x(point.step).toFixed(3)} ${y(value).toFixed(3)}`; open = true; return result }).join(''); return <path key={line.key + index + '-' + layer} d={path} fill="none" stroke={line.color ?? ['#1677ff', '#18a57b', '#a75bd5'][index % 3]} opacity={Number(settings.smooth ?? 0) > 0 && layer === 0 ? .25 : 1} strokeWidth={layer === 0 ? 1 : 1.3}/> }))}</g></svg>
}

/** 多个SVG共存时保持裁剪身份独立。 */
function identityForSvg(): string { return identity('curve') }
