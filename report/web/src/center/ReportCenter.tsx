/** 任务报告中心：与 Studio 资源管理页（文件与资源 / 版本管理）保持一致的页头、搜索/筛选/排序栏与静默列表风格。 */
import { useEffect, useRef, useState } from 'react'
import { Alert, App as AntApp, Breadcrumb, Button, Dropdown, Empty, Input, Modal, Pagination, Segmented, Select, Table, Tag, Tooltip } from 'antd'
import type { ColumnsType } from 'antd/es/table'
import { ArrowLeft, ArrowUpDown, Copy, Ellipsis, FileBarChart2, ListFilter, Pencil, Plus, RefreshCw, RotateCcw, Search, Trash2 } from 'lucide-react'
import { ReportApi } from '../api/client'
import type { components } from '../api/generated'
import { identity } from '../api/types'
import { JOB_COLORS, formatJobTag, formatShortTime } from '../theme/theme'

type Item = components['schemas']['ReportListItem']
type SortField = 'name' | 'updated_at' | 'created_at'
type SortOrder = 'ascend' | 'descend'
type SortPreset = `${SortField}:${SortOrder}`

const SORT_OPTIONS: { value: SortPreset; label: string }[] = [
  { value: 'updated_at:descend', label: '最近修改' },
  { value: 'updated_at:ascend', label: '最早修改' },
  { value: 'created_at:descend', label: '最近创建' },
  { value: 'created_at:ascend', label: '最早创建' },
  { value: 'name:ascend', label: '名称 A–Z' },
  { value: 'name:descend', label: '名称 Z–A' },
]

/** 用户操作只改变当前任务报告；每次写入仍由服务器核验。 */
export function ReportCenter({
  api,
  onOpen,
  scope,
  preparing,
  projectName,
  taskName,
}: {
  api: ReportApi
  preparing?: boolean
  scope: Awaited<ReturnType<ReportApi['context']>> | null
  projectName: string
  taskName: string
  onOpen: (id: string | 'new') => void
}) {
  const { modal, message } = AntApp.useApp()
  const [items, setItems] = useState<Item[]>([])
  const [total, setTotal] = useState(0)
  const [page, setPage] = useState(1)
  const [q, setQ] = useState('')
  const [view, setView] = useState<'live' | 'gone'>('live')
  const [version, setVersion] = useState<string[]>([])
  const [updater, setUpdater] = useState<string | undefined>(undefined)
  const [sort, setSort] = useState<{ field: SortField; order: SortOrder }>({ field: 'updated_at', order: 'descend' })
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const [epoch, setEpoch] = useState(0)
  const [renaming, setRenaming] = useState<Item | null>(null)
  const [name, setName] = useState('')
  const [versions, setVersions] = useState<string[]>([])
  const [updaters, setUpdaters] = useState<string[]>([])

  const prepared = useRef(preparing)
  const canEdit = !!scope?.capabilities.edit
  const live = view === 'live'
  const deleted = !live

  useEffect(() => {
    const controller = new AbortController()
    // 首次展现保留已授权列表，静默复核，不遮挡搜索和导航。
    if (!prepared.current || preparing) setLoading(true)
    prepared.current = preparing
    setError('')
    const read = () => {
      void api
        .list(
          {
            q,
            version,
            updater: updater ?? '',
            deleted,
            sort: sort.field,
            direction: sort.order === 'ascend' ? 'asc' : 'desc',
            page,
          },
          controller.signal,
        )
        .then(
          value => {
            setItems(value.items)
            setTotal(value.total)
          },
          err => {
            if (!controller.signal.aborted) setError(err instanceof Error ? err.message : '读取列表失败')
          },
        )
        .finally(() => {
          if (!controller.signal.aborted) setLoading(false)
        })
    }
    const timer = q.trim() ? window.setTimeout(read, 150) : undefined
    if (timer === undefined) read()
    return () => {
      window.clearTimeout(timer)
      controller.abort()
    }
  }, [api, q, version, updater, deleted, sort.field, sort.order, page, epoch, preparing])

  useEffect(() => {
    const controller = new AbortController()
    if (epoch === 0) {
      setVersions(scope?.versions ?? [])
      setUpdaters(scope?.updaters ?? [])
      return
    }
    void api.context(controller.signal).then(
      value => {
        setVersions(value.versions)
        setUpdaters(value.updaters)
      },
      () => {},
    )
    return () => controller.abort()
  }, [api, epoch, scope])

  const command = async (item: Item, action: 'duplicate' | 'restore' | 'delete' | 'rename', nextName?: string) => {
    try {
      await api.command(item.id, action, item.revision, identity(), nextName)
      setEpoch(value => value + 1)
      setRenaming(null)
    } catch (err) {
      void message.error(err instanceof Error ? err.message : '操作失败')
    }
  }

  const submitRename = () => {
    const trimmed = name.trim()
    if (renaming && trimmed) void command(renaming, 'rename', trimmed)
  }

  const filtered = Boolean(q.trim() || version.length || updater)
  const sortPreset: SortPreset = `${sort.field}:${sort.order}`

  const clearFilters = () => {
    setQ('')
    setVersion([])
    setUpdater(undefined)
    setPage(1)
  }

  const rowMenu = (item: Item) => ({
    items: [
      { key: 'rename', label: '重命名', icon: <Pencil size={14} /> },
      { key: 'copy', label: '复制', icon: <Copy size={14} /> },
      { type: 'divider' as const },
      { key: 'del', label: '删除', danger: true, icon: <Trash2 size={14} /> },
    ],
    onClick: ({ key, domEvent }: { key: string; domEvent: { stopPropagation: () => void } }) => {
      domEvent.stopPropagation()
      if (key === 'rename') {
        setRenaming(item)
        setName(item.name)
      } else if (key === 'copy') {
        void command(item, 'duplicate')
      } else {
        modal.confirm({
          title: `删除“${item.name}”？`,
          content: '30 天内可以在“已删除”中恢复。',
          okText: '删除',
          cancelText: '取消',
          okButtonProps: { danger: true },
          onOk: () => command(item, 'delete'),
        })
      }
    },
  })

  const sortableCol = (title: string, field: SortField, extra: ColumnsType<Item>[number]) => ({
    title,
    dataIndex: field,
    key: field,
    sorter: true,
    sortOrder: sort.field === field ? sort.order : null,
    sortDirections: ['descend', 'ascend', 'descend'] as ('descend' | 'ascend')[],
    showSorterTooltip: false,
    ...extra,
  })

  const columns: ColumnsType<Item> = [
    sortableCol('名称', 'name', {
      width: '28%',
      ellipsis: true,
      render: (_value, item) => (
        <button
          type="button"
          className="name"
          title={item.name}
          onClick={event => {
            event.stopPropagation()
            if (live) onOpen(item.id)
          }}
        >
          {item.name}
        </button>
      ),
    }),
    {
      title: '关联作业',
      dataIndex: 'jobs',
      key: 'jobs',
      render: (_value, item) => {
        if (!item.jobs.length) return <span className="rc-empty-cell">—</span>
        const allLabel = item.jobs.map(job => formatJobTag(job)).join(' · ')
        return (
          <div className="jt" title={allLabel}>
            {item.jobs.slice(0, 3).map((job, idx) => (
              <span key={job.key || idx} className="jt-chip">
                <i className="dot" style={{ background: job.color || JOB_COLORS[idx % JOB_COLORS.length] }} />
                <span className="jt-label">{formatJobTag(job)}</span>
              </span>
            ))}
            {item.jobs.length > 3 && <span className="jt-more">+{item.jobs.length - 3}</span>}
          </div>
        )
      },
    },
    {
      title: '修改人',
      dataIndex: 'updated_by',
      key: 'updated_by',
      width: 96,
      ellipsis: true,
      render: (value: string) => <span className="rc-meta-cell">{value || '—'}</span>,
    },
    sortableCol('修改时间', 'updated_at', {
      width: 132,
      render: (value: string) => (
        <span className="rc-time-cell" title={new Date(value).toLocaleString()}>
          {formatShortTime(value)}
        </span>
      ),
    }),
    sortableCol('创建时间', 'created_at', {
      width: 132,
      render: (value: string) => (
        <span className="rc-time-cell" title={new Date(value).toLocaleString()}>
          {formatShortTime(value)}
        </span>
      ),
    }),
    {
      title: '操作',
      key: 'actions',
      width: 96,
      align: 'right',
      render: (_value, item) => (
        <span className="ops" onClick={event => event.stopPropagation()}>
          {!canEdit ? (
            live ? (
              <Button type="link" size="small" onClick={() => onOpen(item.id)}>
                阅读
              </Button>
            ) : null
          ) : live ? (
            <>
              <Button type="link" size="small" onClick={() => onOpen(item.id)}>
                编辑
              </Button>
              <Dropdown trigger={['click']} menu={rowMenu(item)}>
                <Button type="text" size="small" aria-label={`${item.name} 更多操作`} icon={<Ellipsis size={16} />} />
              </Dropdown>
            </>
          ) : (
            <Button type="link" size="small" icon={<RotateCcw size={13} />} onClick={() => void command(item, 'restore')}>
              恢复
            </Button>
          )}
        </span>
      ),
    },
  ]

  return (
    <section className="task-workspace">
      <header className="task-context">
        <div className="task-context-path">
          <Button type="text" className="task-context-control" aria-label="返回" icon={<ArrowLeft size={16} />} />
          <span className="task-context-divider" />
          <Breadcrumb
            items={[
              { title: <a>{projectName}</a> },
              { title: <h1 className="task-context-name"><a>{taskName}</a></h1> },
            ]}
          />
        </div>
      </header>

      <div className="rbody">
        <main className="center">
          <div className="center-shell">
            <header className="chead">
              <div className="chead-title">
                <FileBarChart2 size={18} strokeWidth={1.85} aria-hidden="true" />
                <h2>报告中心</h2>
                <Tag variant="filled">{total}</Tag>
              </div>
              <Input
                type="search"
                className="chead-search"
                allowClear
                prefix={<Search size={14} aria-hidden="true" />}
                placeholder="搜索报告名称或作业"
                aria-label="搜索报告名称或作业"
                value={q}
                onChange={event => {
                  setQ(event.target.value)
                  setPage(1)
                }}
              />
              <Segmented<'live' | 'gone'>
                className="chead-seg"
                aria-label="状态"
                value={view}
                onChange={value => {
                  setView(value)
                  setPage(1)
                }}
                options={[
                  { value: 'live', label: '使用中' },
                  { value: 'gone', label: '已删除' },
                ]}
              />
              {canEdit && (
                <Button type="primary" className="chead-create" icon={<Plus size={16} />} onClick={() => onOpen('new')}>
                  新建报告
                </Button>
              )}
            </header>

            {error && (
              <Alert
                type="error"
                showIcon
                title={error}
                action={
                  <Button size="small" onClick={() => setEpoch(v => v + 1)}>
                    重试
                  </Button>
                }
              />
            )}

            <div className="cpanel">
              <div className="bar2">
                <div className="bar2-filters">
                  <span className="bar2-label">
                    <ListFilter size={13} aria-hidden="true" />
                    筛选
                  </span>
                  <Select
                    className="bar2-version"
                    mode="multiple"
                    allowClear
                    maxTagCount="responsive"
                    placeholder="全部版本"
                    aria-label="版本"
                    value={version}
                    options={versions.map(value => ({ value, label: value }))}
                    onChange={value => {
                      setVersion(value)
                      setPage(1)
                    }}
                  />
                  <Select
                    className="bar2-updater"
                    allowClear
                    placeholder="全部修改人"
                    aria-label="修改人"
                    value={updater}
                    options={updaters.map(value => ({ value, label: value }))}
                    onChange={value => {
                      setUpdater(value)
                      setPage(1)
                    }}
                  />
                  {filtered && (
                    <Button type="link" size="small" className="bar2-reset" onClick={clearFilters}>
                      重置筛选
                    </Button>
                  )}
                </div>

                <div className="bar2-sort">
                  <span className="bar2-label">
                    <ArrowUpDown size={13} aria-hidden="true" />
                    排序
                  </span>
                  <Select<SortPreset>
                    aria-label="排序方式"
                    value={sortPreset}
                    options={SORT_OPTIONS}
                    onChange={value => {
                      const [field, order] = value.split(':') as [SortField, SortOrder]
                      setSort({ field, order })
                      setPage(1)
                    }}
                  />
                  <Tooltip title="刷新列表">
                    <Button
                      type="text"
                      size="small"
                      className="bar2-refresh"
                      aria-label="刷新列表"
                      icon={<RefreshCw size={14} />}
                      loading={loading}
                      onClick={() => setEpoch(v => v + 1)}
                    />
                  </Tooltip>
                </div>
              </div>

              <div className="ctable">
                <Table<Item>
                  className="quiet-table"
                  rowKey="id"
                  size="middle"
                  tableLayout="fixed"
                  loading={loading}
                  pagination={false}
                  dataSource={items}
                  columns={columns}
                  locale={{
                    emptyText: (
                      <Empty
                        image={Empty.PRESENTED_IMAGE_SIMPLE}
                        description={filtered ? '没有符合条件的报告' : live ? '还没有报告' : '没有已删除的报告'}
                      >
                        {filtered ? (
                          <Button type="link" onClick={clearFilters}>
                            重置筛选
                          </Button>
                        ) : live && canEdit ? (
                          <Button type="primary" icon={<Plus size={15} />} onClick={() => onOpen('new')}>
                            新建报告
                          </Button>
                        ) : null}
                      </Empty>
                    ),
                  }}
                  onChange={(_pagination, _filters, sorter) => {
                    const selected = Array.isArray(sorter) ? sorter[0] : sorter
                    if (selected?.columnKey) {
                      setSort({
                        field: String(selected.columnKey) as SortField,
                        order: selected.order === 'ascend' ? 'ascend' : 'descend',
                      })
                      setPage(1)
                    }
                  }}
                  onRow={record => ({
                    onClick: () => {
                      if (live) onOpen(record.id)
                    },
                  })}
                />
              </div>

              <footer className="cfoot">
                <Pagination
                  current={page}
                  pageSize={20}
                  total={total}
                  showSizeChanger={false}
                  showTotal={count => `共 ${count} 份`}
                  onChange={setPage}
                />
              </footer>
            </div>
          </div>
        </main>
      </div>

      <Modal
        open={Boolean(renaming)}
        title="重命名报告"
        okText="保存"
        cancelText="取消"
        onCancel={() => setRenaming(null)}
        onOk={submitRename}
        okButtonProps={{ disabled: !name.trim() }}
      >
        <Input
          autoFocus
          aria-label="名称"
          maxLength={200}
          value={name}
          onChange={event => setName(event.target.value)}
          onPressEnter={submitRename}
        />
      </Modal>
    </section>
  )
}
