/** 编辑器、放大窗口与离线阅读器使用相同的 SVG 实例和视野。 */
import { useEffect, useRef, useState } from 'react'
import * as ec from 'echarts'
import { Maximize, ScanLine, LassoSelect, Save, Download } from 'lucide-react'
import type { Snapshot } from '../../api/client'
import { axisTypes, makeOption, readData, type Settings } from './options'
import './chart.css'

/** 静态文件和离线包不能依赖网络、Canvas 截图或用户脚本。 */
export function EChartsElement({
  snapshots,
  settings,
  labels,
  change,
}: {
  snapshots: Snapshot[]
  settings: Settings
  labels: string[]
  change?: (settings: Settings) => void
}) {
  const ref = useRef<HTMLDivElement>(null)
  const instance = useRef<ec.ECharts | null>(null)
  const [err, setErr] = useState('')
  const [tool, setTool] = useState('')
  const printing = Boolean((window as Window & { __REPORT_EXPORT__?: boolean }).__REPORT_EXPORT__)
  const cartesian = axisTypes.includes(String(settings.preset ?? 'line'))
  const horizontal = settings.preset === 'horizontal'
  const link = settings.linkZoom === true && cartesian && !printing
  const key = JSON.stringify([settings, labels])
  useEffect(() => {
    const el = ref.current!
    setErr('')
    setTool('')
    const chart = ec.init(el, undefined, { renderer: 'svg' })
    instance.current = chart
    let observer: ResizeObserver | undefined
    try {
      const css = getComputedStyle(el)
      const option = makeOption(
        readData(snapshots, settings, labels),
        settings,
        printing ? '#26384b' : css.getPropertyValue('--ink').trim() || '#26384b',
        printing ? '#cedae5' : css.getPropertyValue('--line').trim() || '#cedae5',
        printing,
      )
      chart.setOption(option, { notMerge: true })
      if (link) {
        chart.group = 'report-' + (horizontal ? 'y' : 'x')
        ec.connect(chart.group)
      }
      observer = new ResizeObserver(() => {
        if (el.clientWidth && el.clientHeight && !chart.isDisposed()) chart.resize({ silent: true })
      })
      observer.observe(el)
      el.dataset.chartReady = 'true'
    } catch (e) {
      setErr(e instanceof Error ? e.message : '图表配置无效')
      el.dataset.chartReady = 'error'
    }
    return () => {
      observer?.disconnect()
      instance.current = null
      chart.dispose()
      delete el.dataset.chartReady
    }
  }, [snapshots, key, link, horizontal, printing])

  /** 框选、平移互斥；交互视野默认不写入编辑历史。 */
  function activate(name: string) {
    const chart = instance.current
    if (!chart) return
    const active = tool === name ? '' : name
    setTool(active)
    chart.dispatchAction({ type: 'takeGlobalCursor', key: 'dataZoomSelect', dataZoomSelectActive: active === 'zoom' })
    if (active === 'brush')
      chart.dispatchAction({
        type: 'takeGlobalCursor',
        key: 'brush',
        brushOption: { brushType: horizontal ? 'lineY' : 'lineX', brushMode: 'single' },
      })
    else chart.dispatchAction({ type: 'brush', areas: [] })
  }
  /** 仅持久化当前横轴百分比，数据与快照不变。 */
  function saveRange() {
    const zoom = instance.current?.getOption().dataZoom as { start: number; end: number }[] | undefined
    if (zoom?.length) change?.({ ...settings, extent: [zoom[0].start, zoom[0].end] })
  }
  /** 直接保存图形，不带编辑按钮。 */
  function download() {
    const chart = instance.current
    if (!chart) return
    const a = document.createElement('a')
    a.href = chart.getDataURL({ type: 'svg' })
    a.download = String(settings.title || 'chart') + '.svg'
    a.click()
  }
  return (
    <div className="ec-widget">
      {!printing && !err && (
        <div className="ec-actions">
          {cartesian && (
            <>
              <button title="框选放大" aria-pressed={tool === 'zoom'} onClick={() => activate('zoom')}>
                <ScanLine size={14} />
              </button>
              <button title="框选高亮" aria-pressed={tool === 'brush'} onClick={() => activate('brush')}>
                <LassoSelect size={14} />
              </button>
              <button
                title="还原全部范围"
                onClick={() => {
                  activate('')
                  instance.current?.dispatchAction({ type: 'dataZoom', start: 0, end: 100 })
                }}
              >
                <Maximize size={14} />
              </button>
              {change && (
                <button title="保存当前视野" onClick={saveRange}>
                  <Save size={14} />
                </button>
              )}
            </>
          )}
          <button title="下载 SVG" onClick={download}>
            <Download size={14} />
          </button>
        </div>
      )}
      {err && (
        <div className="ec-error" role="alert">
          {err}
        </div>
      )}
      <div className="ec-plot" ref={ref} hidden={!!err} />
    </div>
  )
}
