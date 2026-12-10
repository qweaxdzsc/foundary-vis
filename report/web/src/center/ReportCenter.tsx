/** 任务报告中心：固定查询区、填满的列表与生命周期操作。 */
import { useEffect, useState } from 'react'
import { Alert, Button, Empty, Flex, Input, Modal, Pagination, Select, Space, Table, Tag, Typography, message } from 'antd'
import { Plus, Search, Trash2, Copy, RotateCcw, FileText } from 'lucide-react'
import type { ColumnsType } from 'antd/es/table'
import { ReportApi } from '../api/client'
import type { components } from '../api/generated'
import { identity } from '../api/types'

type Item = components['schemas']['ReportListItem']

/** 用户操作只改变当前任务报告；每次写入仍由服务器核验。 */
export function ReportCenter({ api, onOpen, canEdit }: { api: ReportApi; canEdit: boolean; onOpen: (id: string | 'new') => void }) {
  const [items, setItems] = useState<Item[]>([]), [total, setTotal] = useState(0), [page, setPage] = useState(1)
  const [q, setQ] = useState(''), [deleted, setDeleted] = useState(false), [version, setVersion] = useState<string[]>([])
  const [updater, setUpdater] = useState(''), [sort, setSort] = useState('updated_at'), [direction, setDirection] = useState('desc')
  const [loading, setLoading] = useState(false), [error, setError] = useState(''), [epoch, setEpoch] = useState(0)
  const [renaming, setRenaming] = useState<Item | null>(null), [name, setName] = useState('')
  const [toast, holder] = message.useMessage()

  useEffect(() => {
    const controller = new AbortController()
    setLoading(true); setError('')
    const timer = window.setTimeout(() => {
      void api.list({ q, version, updater, deleted, sort, direction, page }, controller.signal).then(value => { setItems(value.items); setTotal(value.total) }, error => { if (!controller.signal.aborted) setError(error.message) }).finally(() => { if (!controller.signal.aborted) setLoading(false) })
    }, 200)
    return () => { window.clearTimeout(timer); controller.abort() }
  }, [api, q, version, updater, deleted, sort, direction, page, epoch])

  /** 成功后刷新列表，错误由发起操作的用户看到。 */
  const command = async (item: Item, action: 'duplicate' | 'restore' | 'delete' | 'rename', nextName?: string) => {
    try { await api.command(item.id, action, item.revision, identity(), nextName); setEpoch(value => value + 1); setRenaming(null) }
    catch (error) { void toast.error(error instanceof Error ? error.message : '操作失败') }
  }
  const [versions, setVersions] = useState<string[]>([]), [updaters, setUpdaters] = useState<string[]>([])
  useEffect(() => { const controller = new AbortController(); void api.context(controller.signal).then(value => { setVersions(value.versions); setUpdaters(value.updaters) }, () => {}); return () => controller.abort() }, [api, epoch])
  const filtered = q || version.length || updater || deleted
  const columns: ColumnsType<Item> = [
    { title: '名称', dataIndex: 'name', key: 'name', sorter: true, render: (_, item) => <button className="report-name-link" onClick={() => onOpen(item.id)}><FileText size={17}/>{item.name}</button> },
    { title: '作业', key: 'jobs', render: (_, item) => <Space size={[4, 4]} wrap>{item.jobs.map(job => <Tag key={job.key}>{job.display_name || job.run_id || job.version_id}</Tag>)}</Space> },
    { title: '修改人', dataIndex: 'updated_by', width: 130 },
    { title: '修改时间', dataIndex: 'updated_at', key: 'updated_at', width: 190, sorter: true, render: value => new Date(value).toLocaleString() },
    { title: '创建时间', dataIndex: 'created_at', key: 'created_at', width: 190, sorter: true, render: value => new Date(value).toLocaleString() },
    { title: '操作', width: 220, render: (_, item) => !canEdit ? <Button type="link" onClick={() => onOpen(item.id)}>阅读</Button> : <Space>{deleted ? <Button type="text" icon={<RotateCcw size={15}/>} onClick={() => void command(item, 'restore')}>恢复</Button> : <><Button type="text" onClick={() => { setRenaming(item); setName(item.name) }}>重命名</Button><Button type="text" aria-label={`复制${item.name}`} icon={<Copy size={15}/>} onClick={() => void command(item, 'duplicate')}/><Button type="text" danger aria-label={`删除${item.name}`} icon={<Trash2 size={15}/>} onClick={() => Modal.confirm({ title: `删除“${item.name}”？`, content: '删除后30天内可以恢复。', okText: '删除', cancelText: '取消', onOk: () => command(item, 'delete') })}/></>}</Space> },
  ]
  return <section className="report-center">{holder}
    <div className="report-page-heading"><div><Typography.Title level={3}>报告中心</Typography.Title><Typography.Text type="secondary">汇集任务中的运行事实、科学结果与结论</Typography.Text></div>{canEdit && <Button type="primary" icon={<Plus size={17}/>} onClick={() => onOpen('new')}>新建报告</Button>}</div>
    <div className="report-list-shell"><div className="report-query"><Input allowClear prefix={<Search size={16}/>} placeholder="搜索报告名称、作业编号或显示名" value={q} onChange={event => { setQ(event.target.value); setPage(1) }}/><Select mode="multiple" placeholder="版本" value={version} options={versions.map(value => ({ value, label: value }))} onChange={value => { setVersion(value); setPage(1) }}/><Select allowClear placeholder="修改人" value={updater || undefined} options={updaters.map(value => ({ value, label: value }))} onChange={value => { setUpdater(value ?? ''); setPage(1) }}/><Select value={deleted} options={[{ value: false, label: '使用中' }, { value: true, label: '已删除' }]} onChange={value => { setDeleted(value); setPage(1) }}/>{Boolean(filtered) && <Button type="link" onClick={() => { setQ(''); setVersion([]); setUpdater(''); setDeleted(false); setPage(1) }}>清除筛选</Button>}</div>
      {error && <Alert type="error" showIcon title={error} action={<Button onClick={() => setEpoch(value => value + 1)}>重试</Button>}/>}
      <div className="report-table-region"><Table rowKey="id" columns={columns} dataSource={items} loading={loading} pagination={false} locale={{ emptyText: <Empty description={deleted ? '没有已删除报告' : '还没有报告'}/> }} onChange={(_, __, sorter) => { const selected = Array.isArray(sorter) ? sorter[0] : sorter; if (selected.columnKey) { setSort(String(selected.columnKey)); setDirection(selected.order === 'ascend' ? 'asc' : 'desc') } }}/></div>
      <div className="report-pagination"><Typography.Text type="secondary">共 {total} 份报告</Typography.Text><Pagination current={page} total={total} pageSize={20} showSizeChanger={false} onChange={setPage}/></div>
    </div>
    <Modal title="重命名报告" open={Boolean(renaming)} okText="保存" cancelText="取消" onCancel={() => setRenaming(null)} onOk={() => renaming && command(renaming, 'rename', name)}><Input autoFocus maxLength={200} value={name} onChange={event => setName(event.target.value)} onPressEnter={() => renaming && void command(renaming, 'rename', name)}/></Modal>
  </section>
}
