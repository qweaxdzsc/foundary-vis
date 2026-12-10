/** 跨版本作业加载器，过滤不会丢失已选项。 */
import { useEffect, useMemo, useState } from 'react'
import { Alert, Button, Checkbox, Empty, Input, Modal, Select, Space, Spin, Tag } from 'antd'
import type { JobDirectory, ReportApi } from '../../api/client'
import { identity, type Job } from '../../api/types'

const COLORS = ['#1677ff', '#18a57b', '#a75bd5', '#e07b28', '#d84c6f', '#19a6b8', '#6877d5', '#8c9d32']

/** 先选择来源，再把已加载作业追加到报告，保持当前作业不变。 */
export function JobLoader({ api, loaded, open, onClose, onLoad }: { api: ReportApi; loaded: Job[]; open: boolean; onClose: () => void; onLoad: (jobs: Job[]) => void }) {
  const [directory, setDirectory] = useState<JobDirectory | null>(null), [error, setError] = useState(''), [loading, setLoading] = useState(false)
  const [selected, setSelected] = useState<Set<string>>(new Set()), [search, setSearch] = useState(''), [status, setStatus] = useState(''), [epoch, setEpoch] = useState(0)
  const all = useMemo(() => directory?.versions.flatMap(version => version.jobs.map(job => ({ key: version.version_id + '/' + job.id, version, job }))) ?? [], [directory])
  const existing = new Set(loaded.map(job => job.version_id + '/' + job.run_id))
  useEffect(() => {
    if (!open) return
    const controller = new AbortController(); setLoading(true); setError('')
    void api.jobs(controller.signal).then(setDirectory, error => { if (!controller.signal.aborted) setError(error.message) }).finally(() => { if (!controller.signal.aborted) setLoading(false) })
    return () => controller.abort()
  }, [api, open, epoch])
  /** 只增删点击意图涉及的身份，不用过滤后的可见数组替换选择。 */
  const toggle = (keys: string[], checked: boolean) => setSelected(previous => { const next = new Set(previous); for (const key of keys) if (!existing.has(key)) { if (checked) next.add(key); else next.delete(key) } return next })
  /** 对所有已选项按目录顺序加载，新的颜色和身份在本报告内固定。 */
  const load = () => {
    const values = all.filter(item => selected.has(item.key) && !existing.has(item.key)).map((item, index): Job => ({ key: identity('j'), version_id: item.version.version_id, revision: item.job.revision ?? item.version.revision, run_id: item.job.id, version_name: item.version.name, display_name: '', color: COLORS[(loaded.length + index) % COLORS.length], status: item.job.status, created_at: item.job.created_at }))
    onLoad(values); setSelected(new Set()); onClose()
  }
  return <Modal title="加载作业" open={open} width={920} okText={`加载 ${selected.size} 个作业`} okButtonProps={{ disabled: !selected.size }} cancelText="取消" onOk={load} onCancel={onClose}>
    <div className="report-loader-query"><Input allowClear placeholder="搜索版本或作业编号" value={search} onChange={event => setSearch(event.target.value)}/><Select allowClear placeholder="全部状态" value={status || undefined} options={[...new Set(all.map(item => item.job.status))].map(value => ({ value, label: value }))} onChange={value => setStatus(value ?? '')}/></div>
    {directory?.truncated && <Alert type="warning" title={directory.reason ?? '作业目录达到上游返回上限'}/>}
    {error && <Alert type="error" title={error} action={<Button onClick={() => setEpoch(value => value + 1)}>重试</Button>}/>}
    <Spin spinning={loading}><div className="report-job-table"><div className="report-job-table-head"><span>版本 / 作业</span><span>状态</span><span>提交时间</span><span>用时</span></div>{directory?.versions.map(version => {
      const children = all.filter(item => item.version.version_id === version.version_id), available = children.filter(item => !existing.has(item.key)), picked = available.filter(item => selected.has(item.key)).length
      const visible = children.filter(item => (!status || item.job.status === status) && (!search || [version.name, version.version_id, item.job.id].some(value => value.toLowerCase().includes(search.toLowerCase()))))
      if (!visible.length) return null
      return <div key={version.version_id} className="report-version-jobs"><div className="report-version-heading"><Checkbox checked={available.length > 0 && picked === available.length} indeterminate={picked > 0 && picked < available.length} disabled={!available.length} onChange={event => toggle(available.map(item => item.key), event.target.checked)}>{version.name} <small>{version.version_id} · {children.length} 个作业</small></Checkbox></div>{visible.map(({ key, job }) => <div className="report-job-table-row" key={key}><Checkbox checked={existing.has(key) || selected.has(key)} disabled={existing.has(key)} onChange={event => toggle([key], event.target.checked)}>{job.id}{existing.has(key) && <Tag>已加载</Tag>}</Checkbox><Tag>{job.status}</Tag><span>{new Date(job.submitted_at ?? job.created_at).toLocaleString()}</span><span>{job.duration_seconds === null || job.duration_seconds === undefined ? '—' : job.duration_seconds.toFixed(1) + ' 秒'}</span></div>)}</div>
    })}{!loading && !all.length && !error && <Empty description="任务中没有可加载的作业"/>}</div></Spin>
    <div className="report-picked-jobs"><Space wrap><span>已选 {selected.size}</span>{all.filter(item => selected.has(item.key)).map(item => <Tag key={item.key} closable onClose={event => { event.preventDefault(); toggle([item.key], false) }}>{item.job.id}</Tag>)}{selected.size > 0 && <Button type="link" onClick={() => setSelected(new Set())}>清空</Button>}</Space></div>
  </Modal>
}
