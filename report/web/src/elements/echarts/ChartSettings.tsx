/** 图表属性与安全的原生 Option 覆盖，所有修改复用画布撤销和保存。 */
import { useState, useEffect, useMemo } from 'react'
import { recentRange } from './analysis'
import { Button, Input, InputNumber, Modal, Select, Slider, Switch } from 'antd'
import {
  axisTypes,
  makeOption,
  metricNames,
  numeric,
  readData,
  palette,
  presets,
  validateOption,
  type Settings,
} from './options'
import type { ReaderSource } from '../../reader/ElementView'
import type { Snapshot } from '../../api/client'
import type { Element } from '../../api/types'

/** 控制样式覆盖，不把数据源或回调暴露给 JSON 编辑器。 */
export function ChartSettings({
  element,
  source,
  onChange,
}: {
  element: Element
  source: ReaderSource
  onChange: (s: Settings) => void
}) {
  const s = element.settings ?? {}
  const preset = String(s.preset ?? 'line')
  const [draft, setDraft] = useState<string | null>(null)
  const [error, setError] = useState('')
  const [keys, setKeys] = useState<string[]>([])
  const [columns, setColumns] = useState<string[]>([])
  const [defaults, setDefaults] = useState<number[]>([])
  const [snaps, setSnaps] = useState<Snapshot[]>([])
  const [warning, setWarning] = useState('')
  const [range, setRange] = useState<(number | null)[]>([])
  const ids = (element.jobs ?? []).map((job) => element.snapshots?.[job]).filter((id): id is string => !!id)
  const snapshotKey = JSON.stringify(ids)
  useEffect(() => {
    setRange(Array.isArray(s.step_range) ? s.step_range : [])
  }, [JSON.stringify(s.step_range), snapshotKey])
  useEffect(() => {
    setColumns([])
    setKeys([])
    setSnaps([])
    setWarning('')
    if (!ids.length) return
    const signal = new AbortController()
    void Promise.all(ids.map((id) => source.load(id, signal.signal)))
      .then((values) => {
        if (signal.signal.aborted) return
        setSnaps(values)
        const { data } = values[0]
        const groups = values.map(({ data }) => new Set<string>(Array.isArray(data.series) ? metricNames(data.series) : []))
        setKeys([...groups[0]].filter((key) => groups.every((group) => group.has(key))))
        if (!Array.isArray(data.columns)) return
        const rows = (data.rows ?? []) as unknown[][]
        setColumns(data.columns)
        setDefaults(data.columns.map((_, i) => i).filter((i) => rows.some((row) => numeric(row[i]) !== null)))
      })
      .catch(() => {
        if (!signal.signal.aborted) setWarning('快照读取失败，请重新选择图表')
      })
    return () => signal.abort()
  }, [source, snapshotKey, s.binding])
  /** 只在数据映射或坐标变化时试绘，避免把无法显示的配置自动保存。 */
  function patch(p: Settings) {
    const next = { ...s, ...p }
    if (
      'step_range' in p &&
      s.detail &&
      s.title === '末段细节 · ' + (Array.isArray(s.step_range) ? s.step_range.join('–') : '') + ' 步'
    ) {
      next.title = Array.isArray(p.step_range) ? '末段细节 · ' + p.step_range.join('–') + ' 步' : '变化趋势'
    }
    if (
      Object.keys(p).some((key) => ['preset', 'metrics', 'columnX', 'columnsY', 'option', 'y', 'step_range'].includes(key))
    ) {
      try {
        if (snaps.length !== element.jobs?.length) throw Error('请等待作业快照加载完成')
        makeOption(readData(snaps, next), next, '', '')
      } catch (err) {
        setWarning((err as Error).message)
        return false
      }
    }
    setWarning('')
    onChange(next)
    return true
  }
  const logEnabled = useMemo(() => {
    if (s.y !== 'auto') return s.y === 'log'
    try {
      return readData(snaps, s).fields.every((f) => f.rows.every(([, y]) => y === null || y > 0))
    } catch {
      return false
    }
  }, [snaps, s])
  const shortcuts = useMemo(() => {
    if (!keys.length) return []
    try {
      const data = readData(snaps, { metrics: s.metrics })
      return [10, 25, 50].map((size) => ({ size, range: recentRange(data.fields, size / 100) }))
    } catch {
      return []
    }
  }, [snaps, keys, s.metrics])
  const x = Number(s.columnX ?? 0)
  const cartesian = axisTypes.includes(preset)
  const colorList = Array.isArray(s.colors) ? s.colors : palette
  const toggle = (text: string, key: string, enabled: boolean) => (
    <div className="row">
      <span>{text}</span>
      <Switch
        size="small"
        checked={enabled}
        aria-label={text}
        onChange={(value) => patch(key === 'yLog' ? { y: value ? 'log' : 'linear' } : { [key]: value })}
      />
    </div>
  )
  return (
    <div className="ec-settings">
      {warning && (
        <small role="alert" style={{ color: 'var(--danger)' }}>
          {warning}
        </small>
      )}
      <label>
        图表类型
        <Select
          aria-label="图表类型"
          virtual={false}
          value={preset}
          options={Object.entries(presets).map(([value, label]) => ({ value, label }))}
          onChange={(value) =>
            patch({ preset: value, extent: undefined, ...(value.startsWith('stacked') ? { y: 'linear' } : {}) })
          }
        />
      </label>
      {keys.length > 0 && (
        <label>
          快照指标
          <Select
            aria-label="快照指标"
            mode="multiple"
            value={Array.isArray(s.metrics) ? s.metrics : keys}
            options={keys.map((value) => ({ value, label: value }))}
            onChange={(v) => {
              if (v.length) patch({ metrics: v.length === keys.length ? undefined : v, extent: undefined })
            }}
          />
        </label>
      )}
      {keys.length > 0 && (
        <>
          <span>步号范围（含两端）</span>
          <div className="ec-ranges">
            {shortcuts.map((item) => (
              <Button
                key={item.size}
                size="small"
                type={item.range && JSON.stringify(item.range) === JSON.stringify(s.step_range) ? 'primary' : 'default'}
                disabled={!item.range}
                title={item.range?.join(' – ') || '样本不足或部分系列缺失'}
                onClick={() => patch({ step_range: item.range, extent: undefined })}
              >
                末 {item.size}%
              </Button>
            ))}
          </div>
          <div className="row">
            {['起始步', '结束步'].map((label, i) => (
              <InputNumber
                key={label}
                aria-label={label}
                placeholder={label}
                precision={0}
                value={range[i] ?? null}
                style={{ width: '36%' }}
                onChange={(value) => setRange((old) => (i === 0 ? [value, old[1]] : [old[0], value]))}
              />
            ))}
            <Button
              size="small"
              disabled={range[0] == null || range[1] == null}
              onClick={() =>
                range[0]! > range[1]! ? setWarning('起始步不能超过结束步') : patch({ step_range: range, extent: undefined })
              }
            >
              应用
            </Button>
          </div>
        </>
      )}
      {Array.isArray(s.step_range) && (
        <Button size="small" onClick={() => patch({ step_range: undefined, extent: undefined })}>
          还原全部步数 · 当前 {s.step_range.join(' – ')}
        </Button>
      )}
      {columns.length > 0 && (
        <>
          <label>
            分类列
            <Select
              value={x}
              options={columns.map((label, value) => ({ label, value }))}
              onChange={(v) => patch({ columnX: v, columnsY: undefined, extent: undefined })}
            />
          </label>
          <label>
            数值列
            <Select
              mode="multiple"
              maxCount={8}
              value={Array.isArray(s.columnsY) ? s.columnsY : defaults.filter((i) => i !== x).slice(0, 8)}
              options={columns.map((label, value) => ({
                label,
                value,
                disabled: value === x || !defaults.includes(value),
              }))}
              onChange={(v) => patch({ columnsY: v })}
            />
          </label>
        </>
      )}
      {['pie', 'ring', 'funnel', 'treemap', 'tree', 'sankey', 'sunburst', 'radar'].includes(preset) && (
        <small>单列表格逐行展示，历史曲线取各系列最后一个值。构成图仅适用于同单位、可相加的数据。</small>
      )}
      <div className="ec-colors">
        {palette.map((c, i) => (
          <input
            type="color"
            key={i}
            value={colorList[i] ?? c}
            aria-label={'颜色 ' + (i + 1)}
            onChange={(e) => {
              const colors = [...colorList]
              colors[i] = e.target.value
              patch({ colors })
            }}
          />
        ))}
      </div>
      {preset === 'boxplot' && toggle('对数轴', 'yLog', logEnabled)}
      {preset !== 'boxplot' && toggle('显示图例', 'legend', s.legend !== false)}
      {cartesian && (
        <>
          {toggle('网格线', 'grid', s.grid !== false)}
          {!preset.startsWith('stacked') && (
            <div className="row">
              <span>对数轴</span>
              <Switch
                aria-label="对数轴"
                size="small"
                checked={logEnabled}
                onChange={(v) => patch({ y: v ? 'log' : 'linear' })}
              />
            </div>
          )}
          {['line', 'area', 'combo', 'stackedArea'].includes(preset) && toggle('平滑曲线', 'smooth', s.smooth === true)}
          {!['bar', 'horizontal', 'stacked'].includes(preset) && (
            <div className="row">
              <span>{preset === 'scatter' ? '点大小' : '线宽'}</span>
              <Slider
                style={{ width: 125 }}
                min={1}
                max={6}
                value={Number(s.weight ?? 2)}
                onChange={(weight) => patch({ weight })}
              />
            </div>
          )}
          {toggle('联动同向坐标图', 'linkZoom', s.linkZoom === true)}
          <small>Ctrl + 滚轮缩放，拖动平移。图内工具可框选、还原或保存视野。</small>
          {Array.isArray(s.extent) && (
            <Button size="small" onClick={() => patch({ extent: undefined })}>
              清除保存视野 · {s.extent.map((v) => Math.round(v) + '%').join(' – ')}
            </Button>
          )}
        </>
      )}
      <Button
        block
        onClick={() => {
          setError('')
          setDraft(JSON.stringify(s.option ?? { legend: { top: 2 } }, null, 2))
        }}
      >
        高级配置 · Option
      </Button>
      <Modal
        open={draft !== null}
        title="ECharts Option · 样式覆盖"
        okText="应用配置"
        cancelText="取消"
        onCancel={() => setDraft(null)}
        onOk={() => {
          try {
            const value = JSON.parse(draft!)
            validateOption(value)
            if (patch({ option: value })) setDraft(null)
            else setError('此配置与当前数据不兼容，请检查坐标轴和数据范围')
          } catch (err) {
            setError(err instanceof Error ? err.message : 'JSON 格式错误')
          }
        }}
      >
        <p>
          覆盖普通设置，输入空对象可还原。支持 legend、grid、tooltip、xAxis、yAxis 和 series 样式数组。不接受脚本、URL
          或原始数据。
        </p>
        <Input.TextArea
          aria-label="Option JSON"
          rows={12}
          value={draft ?? ''}
          spellCheck={false}
          style={{ fontFamily: 'monospace' }}
          onChange={(e) => setDraft(e.target.value)}
        />
        {error && (
          <p role="alert" style={{ color: 'var(--danger)' }}>
            {error}
          </p>
        )}
      </Modal>
    </div>
  )
}
