/** 训练历史的实测预览。所有分析共用同一组快照，关闭时不改动画布。 */
import { useEffect, useMemo, useState, useRef } from 'react'
import { Alert, Button, Modal, Select, Spin, Switch } from 'antd'
import { ChartNoAxesCombined, Plus } from 'lucide-react'
import type { ReportApi, Snapshot } from '../../api/client'
import type { Job, Element } from '../../api/types'
import { formatJobTag } from '../../theme/theme'
import { EChartsElement } from './EChartsElement'
import type { Binding } from './ChartPicker'
import { describe, experimentViews, sampleJob } from './analysis'
import { palette, readData, type Settings } from './options'

export interface ExperimentProps {
  api: ReportApi
  jobs: Job[]
  current?: Job
  persist: () => Promise<{ id: string }>
  insert: (origin: Element, settings: Settings[], count: number) => boolean
}
interface Sample {
  origin: Element
  labels: string[]
  snaps: Snapshot[]
  views: Settings[]
}

/** 显示小量级损失时保留有效数字。 */
function numberLabel(v?: number) {
  if (v === undefined) return '—'
  return String(Number(v.toPrecision(5)))
}

/** 实际各系列的取值与缺失量。显示的步号取自当前预览范围。 */
function Summary({ sample, settings }: { sample: Sample; settings: Settings }) {
  const stats = useMemo(() => readData(sample.snaps, settings, sample.labels).fields.map(describe), [sample, settings])
  return (
    <div className="experiment-summary">
      <table>
        <thead>
          <tr>
            <th>作业与指标</th>
            <th>有效点</th>
            <th>缺失</th>
            <th>最小值</th>
            <th>最大值</th>
            <th>末次有效值</th>
            <th>对应步号</th>
          </tr>
        </thead>
        <tbody>
          {stats.map((s, i) => (
            <tr key={s.name}>
              <td>
                <i style={{ background: palette[i % palette.length] }} />
                {s.shortName ? s.shortName.split(' · ')[0] + ' · ' : ''}
                {s.name}
                {s.unit ? ' (' + s.unit + ')' : ''}
              </td>
              <td>{s.count}</td>
              <td>{s.missing}</td>
              {[s.min, s.max, s.last].map((n, j) => (
                <td key={j} title={String(n)}>
                  {numberLabel(n)}
                </td>
              ))}
              <td>{s.step}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

/** 取数前确认作业。再次预览同一指标时复用已完成的本次请求。 */
export function Experiment({
  api,
  jobs,
  current,
  persist,
  insert,
  binding,
  close,
}: ExperimentProps & { binding: Binding; close: () => void }) {
  const { existing, sources } = binding
  const [keys, setKeys] = useState(existing?.jobs ?? (current ? [current.key] : []))
  const [sample, setSample] = useState<Sample>()
  const [index, setIndex] = useState(0)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  const request = useRef<AbortController | null>(null)
  const cache = useRef(new Map<string, Snapshot>())
  const view = sample?.views[index]
  const settings = view ?? {}
  const log = view?.y === 'log'
  /** 按视图保存刻度，切换选项卡不丢配置。 */
  function setLog(enabled: boolean) {
    if (sample)
      setSample({
        ...sample,
        views: sample.views.map((v, i) => (i === index ? { ...v, y: enabled ? 'log' : 'linear' } : v)),
      })
  }
  /** 激活一个分析视图。 */
  function select(next: number) {
    setIndex(next)
  }
  /** 旧请求或取消后的回包不得写入新预览。 */
  async function load() {
    request.current?.abort()
    const token = new AbortController()
    request.current = token
    setBusy(true)
    setError('')
    setSample(undefined)
    try {
      const { id } = await persist()
      token.signal.throwIfAborted()
      const labels = keys.map((k) => {
        const j = jobs.find((j) => j.key === k)
        return j ? formatJobTag(j) : String((existing?.settings?.job_labels as Record<string, string>)?.[k] || k)
      })
      const snaps = await Promise.all(
        keys.map(async (k, i) => {
          const cached = cache.current.get(k)
          if (cached) return cached
          try {
            const snap = existing
              ? await api.snapshotData(id, existing.snapshots![k], token.signal)
              : await sampleJob(
                  api,
                  id,
                  jobs.find((j) => j.key === k)!,
                  sources,
                  token.signal,
                )
            token.signal.throwIfAborted()
            cache.current.set(k, snap)
            return snap
          } catch (e) {
            throw Error(labels[i] + ' · ' + (e as Error).message)
          }
        }),
      )
      token.signal.throwIfAborted()
      const filters = { metrics: existing?.settings?.metrics, step_range: existing?.settings?.step_range }
      const origin: Element = {
        type: 'echarts',
        id: 'preview',
        version: 1,
        jobs: keys,
        sources,
        settings: { binding: binding.binding, job_labels: Object.fromEntries(keys.map((k, i) => [k, labels[i]])) },
        snapshots: Object.fromEntries(keys.map((k, i) => [k, snaps[i].id])),
      }
      const next = { origin, snaps, labels, views: experimentViews(snaps, labels, filters) }
      setSample(next)
      select(0)
    } catch (e) {
      if (!token.signal.aborted) {
        setError((e as Error).message)
        token.abort()
      }
    } finally {
      if (request.current === token) setBusy(false)
    }
  }
  useEffect(() => {
    if (existing) void load()
    return () => {
      request.current?.abort()
      request.current = null
    }
  }, [])
  const positive = useMemo(
    () => sample && view && readData(sample.snaps, view).fields.every((f) => f.rows.every(([, v]) => v === null || v > 0)),
    [sample, view],
  )
  /** 整组提交只产生一次撤销记录。 */
  function add(all: boolean) {
    if (!sample) return
    const count = readData(sample.snaps, settings).fields.length
    if (insert(sample.origin, all ? sample.views : [settings], count)) close()
  }
  return (
    <Modal
      open
      width={1020}
      title={
        <span className="experiment-title">
          <ChartNoAxesCombined size={20} /> 实验分析
        </span>
      }
      onCancel={close}
      footer={
        <div className="experiment-footer">
          <small>同组图表共用固定快照，可单独编辑或整组撤销</small>
          <Button onClick={close}>取消</Button>
          <Button disabled={!sample} onClick={() => add(false)}>
            仅添加当前图
          </Button>
          <Button type="primary" icon={<Plus size={14} />} disabled={!sample} onClick={() => add(true)}>
            整组加入报告{sample ? ' · ' + sample.views.length + ' 张' : ''}
          </Button>
        </div>
      }
    >
      <div className="experiment">
        <div className="experiment-source">
          <strong>{existing ? '画布快照' : 'MLflow 历史'}</strong>
          <span title={binding.title}>{binding.title}</span>
          {!existing && (
            <>
              <Select
                aria-label="参与对比的作业"
                disabled={busy}
                mode="multiple"
                maxCount={5}
                maxTagCount={2}
                placeholder="选择 1–5 个作业"
                value={keys}
                onChange={(v) => {
                  setKeys(v)
                  setSample(undefined)
                  setError('')
                }}
                options={jobs.map((j) => ({ value: j.key, label: formatJobTag(j) }))}
              />
              <Button
                type={sample ? 'default' : 'primary'}
                disabled={!keys.length || busy || !!sample}
                onClick={() => void load()}
              >
                取数并预览
              </Button>
            </>
          )}
        </div>
        {error && (
          <Alert
            type="error"
            title={error}
            action={existing ? <Button onClick={() => void load()}>重试</Button> : undefined}
          />
        )}
        {busy ? (
          <div className="experiment-empty">
            <Spin />
            正在读取 {keys.length} 个作业的数据…
          </div>
        ) : !sample && !error ? (
          <div className="experiment-empty">
            <ChartNoAxesCombined size={38} />
            <strong>全程趋势 · 末段细节 · 样本分布</strong>
            <span>可选择最多 5 个作业对比同一组指标。取数会生成固定快照，确认后才写入画布。</span>
          </div>
        ) : null}
        {sample && view && (
          <>
            <div className="experiment-tabs">
              {sample.views.map((v, i) => (
                <button key={i} aria-pressed={index === i} onClick={() => select(i)}>
                  {String(v.title)}
                </button>
              ))}

              <label>
                对数轴 <Switch size="small" aria-label="预览对数轴" disabled={!positive} checked={log} onChange={setLog} />
              </label>
            </div>
            <div className="experiment-plot">
              <EChartsElement snapshots={sample.snaps} labels={sample.labels} settings={settings} />
            </div>
            <Summary sample={sample} settings={settings} />
            <small>
              {view.preset === 'boxplot'
                ? '箱体为第 25–75 百分位，箱须取 1.5 倍四分位距内的实际观测值，散点为离群值。'
                : view.detail
                  ? '按当前所选区间最后四分之一的不同步号取样，至少 2 步。重复步号全部保留。'
                  : '保留快照中的所有采样，表中统计不随临时缩放改变。'}
            </small>
          </>
        )}
      </div>
    </Modal>
  )
}
