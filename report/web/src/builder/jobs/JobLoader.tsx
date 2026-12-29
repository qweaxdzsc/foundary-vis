/** 跨版本作业加载弹窗：父子两级表格、跨版本多选、半选、搜索不丢已选，1:1 对齐设计图。 */
import { useEffect, useMemo, useState } from 'react'
import { Alert, Button, Checkbox, Input, Modal, Select, Spin, Table, Tag } from 'antd'
import { ChevronRight, Search } from 'lucide-react'
import type { JobDirectory, ReportApi } from '../../api/client'
import { identity, type Job } from '../../api/types'
import { JOB_COLORS, formatDuration, formatShortTime, normalizeJobStatus } from '../../theme/theme'

interface JobRow {
  key: string
  kind: 'job'
  jobKey: string
  versionId: string
  versionName: string
  revision: number
  id: string
  displayName?: string
  status: string
  submittedAt: string
  createdAt: string
  durationSeconds?: number | null
}

interface VersionRow {
  key: string
  kind: 'version'
  versionId: string
  versionName: string
  versionDesc: string
  children: JobRow[]
}

type LoaderRow = VersionRow | JobRow

/** 先选择来源，再把已加载作业追加到报告，保持当前作业不变。 */
export function JobLoader({
  api,
  loaded,
  open,
  onClose,
  onLoad,
  offerLayout,
}: {
  api: ReportApi
  loaded: Job[]
  open: boolean
  onClose: () => void
  offerLayout?: boolean
  onLoad: (jobs: Job[], useLayout: boolean) => void
}) {
  const [useLayout, setUseLayout] = useState(true)
  const [directory, setDirectory] = useState<JobDirectory | null>(null)
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(false)
  const [selected, setSelected] = useState<string[]>([])
  const [query, setQuery] = useState('')
  const [statusFilter, setStatusFilter] = useState<'ok' | 'run' | 'fail' | undefined>(undefined)
  const [shut, setShut] = useState<string[]>([])
  const [epoch, setEpoch] = useState(0)

  useEffect(() => {
    if (!open) return
    const controller = new AbortController()
    setLoading(true)
    setError('')
    void api
      .jobs(controller.signal)
      .then(setDirectory, err => {
        if (!controller.signal.aborted) setError(err instanceof Error ? err.message : '读取作业目录失败')
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false)
      })
    return () => controller.abort()
  }, [api, open, epoch])

  const loadedByKey = useMemo(() => {
    const map = new Map<string, Job>()
    for (const job of loaded) map.set(`${job.version_id}/${job.run_id}`, job)
    return map
  }, [loaded])

  const allJobRows = useMemo<JobRow[]>(() => {
    if (!directory) return []
    return directory.versions.flatMap(ver =>
      ver.jobs.map(job => {
        const jobKey = `${ver.version_id}/${job.id}`
        return {
          key: jobKey,
          kind: 'job' as const,
          jobKey,
          versionId: ver.version_id,
          versionName: ver.name || ver.version_id,
          revision: job.revision ?? ver.revision ?? 1,
          id: job.id,
          displayName: loadedByKey.get(jobKey)?.display_name || undefined,
          status: job.status,
          submittedAt: job.submitted_at ?? job.created_at,
          createdAt: job.created_at,
          durationSeconds: job.duration_seconds,
        }
      }),
    )
  }, [directory, loadedByKey])

  const rows = useMemo<VersionRow[]>(() => {
    if (!directory) return []
    const q = query.trim().toLowerCase()
    return directory.versions
      .slice()
      .reverse()
      .map(ver => {
        const desc = ver.description || (ver.name && ver.name !== ver.version_id ? ver.name : '')
        const children = ver.jobs
          .slice()
          .sort((a, b) => String(b.submitted_at ?? b.created_at).localeCompare(String(a.submitted_at ?? a.created_at)))
          .map<JobRow>(job => {
            const jobKey = `${ver.version_id}/${job.id}`
            return {
              key: jobKey,
              kind: 'job',
              jobKey,
              versionId: ver.version_id,
              versionName: ver.name || ver.version_id,
              revision: job.revision ?? ver.revision ?? 1,
              id: job.id,
              displayName: loadedByKey.get(jobKey)?.display_name || undefined,
              status: job.status,
              submittedAt: job.submitted_at ?? job.created_at,
              createdAt: job.created_at,
              durationSeconds: job.duration_seconds,
            }
          })
          .filter(child => {
            const st = normalizeJobStatus(child.status)
            if (statusFilter && st.kind !== statusFilter) return false
            if (!q) return true
            return `${child.id} ${child.displayName ?? ''} ${ver.version_id} ${ver.name ?? ''} ${desc}`.toLowerCase().includes(q)
          })
        return {
          key: `v:${ver.version_id}`,
          kind: 'version' as const,
          versionId: ver.version_id,
          versionName: ver.name || ver.version_id,
          versionDesc: desc,
          children,
        }
      })
      .filter(v => v.children.length > 0)
  }, [directory, query, statusFilter, loadedByKey])

  const isLoaded = (jobKey: string) => loadedByKey.has(jobKey)
  const isOn = (jobKey: string) => isLoaded(jobKey) || selected.includes(jobKey)
  const freeKeys = (row: LoaderRow) =>
    (row.kind === 'version' ? row.children.map(c => c.jobKey) : [row.jobKey]).filter(k => !isLoaded(k))
  const isFull = (row: VersionRow) => row.children.length > 0 && row.children.every(c => isOn(c.jobKey))

  const flip = (ids: string[]) => {
    if (!ids.length) return
    setSelected(prev =>
      ids.every(x => prev.includes(x)) ? prev.filter(x => !ids.includes(x)) : [...prev, ...ids.filter(x => !prev.includes(x))],
    )
  }

  const toggleFold = (versionId: string) => {
    setShut(prev => (prev.includes(versionId) ? prev.filter(x => x !== versionId) : [...prev, versionId]))
  }

  const expandedRowKeys = rows.filter(r => Boolean(query.trim() || statusFilter) || !shut.includes(r.versionId)).map(r => r.key)

  const handleLoad = () => {
    const picked = selectedItems.filter(item => !isLoaded(item.jobKey))
    const nextJobs: Job[] = picked.map((item, idx) => ({
      key: identity('j'),
      version_id: item.versionId,
      revision: item.revision,
      run_id: item.id,
      version_name: item.versionName,
      display_name: '',
      color: JOB_COLORS[(loaded.length + idx) % JOB_COLORS.length],
      status: item.status,
      created_at: item.submittedAt || item.createdAt,
    }))
    onLoad(nextJobs, Boolean(offerLayout && useLayout))
    setSelected([])
    onClose()
  }

  const selectedItems = selected
    .map(k => allJobRows.find(r => r.jobKey === k))
    .filter((item): item is JobRow => Boolean(item))

  return (
    <Modal
      className="loader"
      open={open}
      centered
      width={960}
      title="加载作业"
      okText={selected.length ? `加载 ${selected.length} 个作业` : '加载'}
      cancelText="取消"
      okButtonProps={{ disabled: !selected.length }}
      onCancel={onClose}
      onOk={handleLoad}
    >
      {directory?.truncated && (
        <div style={{ marginBottom: 10 }}>
          <Alert type="warning" title={directory.reason ?? '作业目录达到上游返回上限'} />
        </div>
      )}
      {error && (
        <div style={{ marginBottom: 10 }}>
          <Alert type="error" title={error} action={<Button size="small" onClick={() => setEpoch(v => v + 1)}>重试</Button>} />
        </div>
      )}
      {offerLayout && (
        <Checkbox checked={useLayout} onChange={e => setUseLayout(e.target.checked)} style={{ marginBottom: 12 }}>
          使用默认排版（首个作业的画布、参数表、YAML 原文，以及监控和结果标题）
        </Checkbox>
      )}
      <div className="lbox">
        <div className="filters">
          <Input
            allowClear
            prefix={<Search size={15} />}
            placeholder="搜索版本或作业"
            aria-label="搜索版本或作业"
            value={query}
            onChange={event => setQuery(event.target.value)}
          />
          <Select
            allowClear
            placeholder="全部状态"
            aria-label="状态"
            value={statusFilter}
            onChange={setStatusFilter}
            options={[
              { value: 'ok', label: '成功' },
              { value: 'run', label: '运行中' },
              { value: 'fail', label: '失败' },
            ]}
          />
        </div>

        <Spin spinning={loading}>
          <Table<LoaderRow>
            size="middle"
            pagination={false}
            scroll={{ y: 480 }}
            dataSource={rows}
            indentSize={0}
            locale={{ emptyText: query || statusFilter ? '没有匹配的作业' : '任务中没有可加载的作业' }}
            rowClassName={record => (record.kind === 'version' ? 'vr' : 'jr')}
            onRow={record => ({
              onClick: () => {
                if (record.kind === 'version') toggleFold(record.versionId)
                else flip(freeKeys(record))
              },
            })}
            expandable={{ expandedRowKeys, showExpandColumn: false }}
            rowSelection={{
              checkStrictly: true,
              hideSelectAll: true,
              columnWidth: 48,
              selectedRowKeys: [...loadedByKey.keys(), ...selected, ...rows.filter(isFull).map(r => r.key)],
              renderCell: (_checked, record) => {
                const isVer = record.kind === 'version'
                const checked = isVer ? isFull(record) : isOn(record.jobKey)
                const indeterminate = isVer && !checked && record.children.some(c => isOn(c.jobKey))
                const disabled = freeKeys(record).length === 0
                return (
                  <Checkbox
                    checked={checked}
                    indeterminate={indeterminate}
                    disabled={disabled}
                    aria-label={isVer ? `${record.versionId} 全部作业` : record.id}
                    onClick={event => event.stopPropagation()}
                    onChange={() => flip(freeKeys(record))}
                  />
                )
              },
            }}
            columns={[
              {
                title: '版本',
                width: 280,
                render: (_v, record) =>
                  record.kind === 'version' ? (
                    <span className="lv">
                      <ChevronRight
                        size={14}
                        className={shut.includes(record.versionId) && !query.trim() && !statusFilter ? '' : 'open'}
                      />
                      <b>{record.versionId}</b>
                      {record.versionDesc && <span>{record.versionDesc}</span>}
                    </span>
                  ) : null,
              },
              {
                title: '作业',
                render: (_v, record) =>
                  record.kind === 'version' ? (
                    <span className="cnt">{record.children.length} 个</span>
                  ) : (
                    <span className="lj">
                      <span className="mono">{record.id}</span>
                      {record.displayName && <span>{record.displayName}</span>}
                      {isLoaded(record.jobKey) && <Tag>已加载</Tag>}
                    </span>
                  ),
              },
              {
                title: '状态',
                width: 96,
                render: (_v, record) => {
                  if (record.kind !== 'job') return null
                  const st = normalizeJobStatus(record.status)
                  return <Tag color={st.color}>{st.label}</Tag>
                },
              },
              {
                title: '提交时间',
                width: 124,
                render: (_v, record) => (record.kind === 'job' ? formatShortTime(record.submittedAt) : null),
              },
              {
                title: '用时',
                width: 124,
                render: (_v, record) => (record.kind === 'job' ? formatDuration(record.durationSeconds) : null),
              },
            ]}
          />
        </Spin>

        <div className="chosen">
          {selectedItems.length ? (
            <>
              {selectedItems.slice(0, 5).map(item => (
                <Tag
                  key={item.jobKey}
                  closable
                  onClose={event => {
                    event.preventDefault()
                    setSelected(prev => prev.filter(x => x !== item.jobKey))
                  }}
                >
                  {item.versionId} · {item.displayName || item.id}
                </Tag>
              ))}
              {selectedItems.length > 5 && <span>等 {selectedItems.length} 个</span>}
              <Button type="link" size="small" onClick={() => setSelected([])}>
                清空
              </Button>
            </>
          ) : (
            <span>未选择</span>
          )}
        </div>
      </div>
    </Modal>
  )
}
