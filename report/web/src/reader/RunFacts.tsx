/** 运行事实按来源分开展示，未知时长不参与计算，标识只用于追溯。 */
import { formatDuration, normalizeJobStatus } from '../theme/theme'

type Facts = Record<string, unknown>

/** 只使用记录自己的持续时间或一对有效时间戳。 */
function elapsed(record: Facts): number | null {
  const seconds = record.duration_seconds
  if (typeof seconds === 'number' && Number.isFinite(seconds) && seconds >= 0) return seconds
  const start = Date.parse(String(record.started_at ?? record.start_time ?? ''))
  const end = Date.parse(String(record.finished_at ?? record.end_time ?? ''))
  return Number.isFinite(end - start) && end >= start ? (end - start) / 1000 : null
}

/** 短记录保留秒级差异，避免并行工况相加或四舍五入成整分钟。 */
function duration(value: number | null): string {
  if (value === null) return '未记录'
  if (value < 60) return (value > 0 && value < 0.01 ? '< 0.01' : Math.round(value * 100) / 100) + ' 秒'
  const seconds = Math.round(value)
  return Math.floor(seconds / 60) + ' 分 ' + String(seconds % 60).padStart(2, '0') + ' 秒'
}

/** 每条横线使用同一时间轴，监控记录单独显示。 */
export function StepFacts({ run, data }: { run: Facts; data: Facts }) {
  const steps: Facts[] = Array.isArray(run.steps) ? run.steps : []
  const tracking: Facts[] = Array.isArray(data.tracking_runs) ? data.tracking_runs : []
  const records = steps.length ? steps : tracking
  const rows = records.map(record => {
    const start = Date.parse(String(record.started_at ?? record.start_time ?? ''))
    const end = Date.parse(String(record.finished_at ?? record.end_time ?? ''))
    return {
      name: String(record.name || record.call_path || record.step_id || '未命名') +
        (record.attempt_number ? ' · 第 ' + record.attempt_number + ' 次' : ''),
      status: normalizeJobStatus(String(record.status ?? '')),
      seconds: elapsed(record), start, end, timed: Number.isFinite(end - start) && end >= start,
    }
  })
  const timed = rows.filter(row => row.timed)
  const first = Math.min(...timed.map(r => r.start)), last = Math.max(...timed.map(r => r.end))
  const span = last - first
  const stamp = (time: number) => new Date(time).toISOString().slice(0, 19).replace('T', ' ')
  const verified = steps.length && run.compute_access !== 'legacy_unknown' && run.time_verified !== false
  return (
    <div className="run-facts">
      <div className="run-summary">作业用时 <strong>{verified ? duration(elapsed(run)) : '未核实'}</strong> · {normalizeJobStatus(String(run.status ?? '')).label}</div>
      {Boolean(run.steps_warning) && <div className="env-note">{String(run.steps_warning)}</div>}
      {!steps.length && <div className="env-note">Control 未记录分步用时。{tracking.length
        ? '下方为 MLflow 监控记录，可能并行或跨时段。'
        : data.monitoring_state === 'truncated' ? '监控目录不完整。' : ''}</div>}
      {rows.length > 0 && <>
        <strong>{steps.length ? '工作流步骤' : 'MLflow 监控记录'} · {rows.length}</strong>
        {timed.length > 0 && <div className="env-note">{stamp(first)} — {stamp(last)} UTC{!steps.length && ' · 监控时间独立于作业'}</div>}
        <div className="steps">
          {rows.map(({ name, status, seconds, start, end, timed }, idx) => (
            <div key={idx}>
              <span title={name}>{name}</span>
              <span className={'step-state ' + status.kind}>{status.label}</span>
              <i title={timed ? stamp(start) + ' — ' + stamp(end) + ' UTC' : '缺少起止时间'}>
                {timed && end > start && span > 0 && <b className={status.kind} style={{ left: 100 * (start - first) / span + '%', width: 100 * (end - start) / span + '%' }} />}
              </i>
              <em>{duration(seconds)}</em>
            </div>
          ))}
        </div>
      </>}
    </div>
  )
}

const fields: Record<string, string> = {
  device: '实际设备', requested_device: '请求设备', cpus: 'CPU 核数', gpus: 'GPU 数量', scipy: 'SciPy', numpy: 'NumPy',
  python: 'Python', python_version: 'Python', cuda: 'CUDA', cuda_version: 'CUDA', torch: 'PyTorch',
  pytorch: 'PyTorch', pytorch_version: 'PyTorch', gpu: 'GPU', gpu_model: 'GPU 型号', cpu: 'CPU',
  os: '操作系统', platform: '系统平台', driver_version: '驱动版本', framework: '框架', memory: '内存',
  cpu_cores: 'CPU 核数', gpu_count: 'GPU 数量', memory_gib: '内存 (GiB)', image: '运行镜像',
}

/** 展示资源配置、实际运行版本和可用性，原始标识放入折叠区。 */
export function EnvironmentFacts({ env }: { env: Facts }) {
  const details = (env.details ?? {}) as Facts
  const tags = (env.runtime_tags ?? {}) as Facts
  const meta = (env.details_meta ?? {}) as Facts
  const states = (env.source_states ?? {}) as Record<string, { state?: string; reason?: string; source?: string }>
  const source = states.details?.source
  const groups = new Map<string, string[]>()
  for (const row of (Array.isArray(details.attempts) ? details.attempts : []) as Facts[]) {
    const key = JSON.stringify(Object.fromEntries(Object.entries(row).filter(([k]) => fields[k]).sort()))
    const attempts = groups.get(key) ?? []
    attempts.push(String(row.step_id) + ' · ' + String(row.attempt_id))
    groups.set(key, attempts)
  }
  const sections: [string, Facts][] = []
  for (const [title, exec] of [['资源申请', env.execution], ['实际分配', env.resolved_execution]] as const) {
    if (!exec) continue
    const info = exec as Facts
    const alloc = (info.allocation ?? {}) as Facts
    sections.push([title, { ...alloc, profile: info.profile }])
  }
  const sourceLabel = source === 'snapshot' ? 'Control 留存' : source === 'combined' ? '留存与同修订补查' : '运行实测'
  sections.push([sourceLabel, { ...details, ...(details.runtime as Facts), ...(details.resources as Facts), ...(details.software as Facts) }])
  sections.push(['MLflow 标签', tags])
  const grid = (values: Facts) => {
    const rows = new Map<string,string>()
    for (const [key, value] of Object.entries(values)) {
      const name = key.replace(/^awf\.(runtime|resource|instance)\./, '').toLowerCase()
      const label = name === 'profile' ? '执行配置' : name === 'walltime_seconds' ? '最长运行时间' : fields[name]
      if (!label || (typeof value !== 'number' && typeof value !== 'string') || value === '') continue
      rows.set(label, name === 'walltime_seconds' && typeof value === 'number' ? formatDuration(value) :
        String(value) + (name === 'cpu_cores' ? ' 核' : name === 'gpu_count' ? ' 卡' : ''))
    }
    return rows.size ? <div className="env-grid">
      {Array.from(rows, ([label, value]) => <div key={label} className="env-row"><span>{label}</span><strong title={value}>{value}</strong></div>)}
    </div> : null
  }
  const visible = sections.map(([title, data]) => [title, grid(data)] as const).filter(([, rows]) => rows)
  const refs = [
    ['工作流修订', env.revision != null ? 'r' + env.revision : null],
    ['算力来源', env.compute_origin],
    ...Object.entries(tags).filter(([key]) => !fields[key.replace(/^awf\.(runtime|resource|instance)\./, '').toLowerCase()]),
  ].filter(([, value]) => typeof value === 'string' && value)
  return (
    <div className="env-view">
      {visible.map(([title, rows]) => <section key={title}><strong>{title}</strong>{rows}</section>)}
      {!visible.length && !groups.size && <strong>未取得硬件配置和软件版本</strong>}
      {groups.size > 0 && <section>
        <strong>{sourceLabel} · {groups.size} 种配置</strong>
        <div className="env-note">{meta.captured_at ? '采集于 ' + String(meta.captured_at) : ''} · 查询修订 {String(meta.query_revision ?? meta.revision ?? '未知')}</div>
        {Array.from(groups, ([key, names]) => <div key={key} className="env-attempt">
          <strong>{Array.from(new Set(names.map(n => n.split(' · ')[0]))).join('、')} · {names.length} 次执行</strong>
          {grid(JSON.parse(key)) ?? <span>缺少设备和软件版本</span>}
          <details><summary>查看执行标识</summary>{names.map(name => <div key={name}>{name}</div>)}</details>
        </div>)}
      </section>}
      {Object.entries(states).map(([key, state]) => state?.reason && state.state !== 'ready'
        ? <div key={key} className="env-note">{state.reason}</div> : null)}
      {(refs.length > 0 || Object.keys(details).length > 0) && <details>
        <summary>查看来源与环境明细</summary>
        {refs.map(([key, value]) => <div key={String(key)}>{String(key)} · {String(value)}</div>)}
        {Object.keys(details).length > 0 && <pre className="report-code">{JSON.stringify(details, null, 2)}</pre>}
      </details>}
    </div>
  )
}
