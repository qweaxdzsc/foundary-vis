/** 团队结构模板在目标任务重新绑定作业，不复制来源任务快照。 */
import { useEffect, useState } from 'react'
import { Alert, Button, Input, List, Modal, Select, Space } from 'antd'
import { ReportApi } from '../api/client'
import type { Document, Job } from '../api/types'
interface Template { id: string; name: string; revision: number; can_edit: boolean }

/** 模板更新以当前报告修订为来源；应用前明确选择目标作业。 */
export function TemplatesPanel({ api, open, jobs, flush, onApply, onClose }: { api: ReportApi; open: boolean; jobs: Job[]; flush: () => Promise<{ id: string; revision: number }>; onApply: (document: Document) => void; onClose: () => void }) {
  const [items, setItems] = useState<Template[]>([]), [name, setName] = useState(''), [selected, setSelected] = useState<string[]>([]), [error, setError] = useState(''), [busy, setBusy] = useState(false)
  /** 同一任务上下文的模板目录来自服务器验证的团队。 */
  const refresh = async () => setItems(await api.request<Template[]>('templates'))
  useEffect(() => { if (open) { setSelected(jobs.slice(0, 5).map(job => job.key)); void refresh().catch(error => setError(error.message)) } }, [open, api])
  /** 保存和应用失败不改变当前草稿；应用结果作为一条撤销命令。 */
  const act = async (action: () => Promise<void>) => { setBusy(true); setError(''); try { await action() } catch (error) { setError(error instanceof Error ? error.message : '模板操作失败') } finally { setBusy(false) } }
  return <Modal title="团队模板" open={open} width={720} onCancel={onClose} footer={<Button onClick={onClose}>关闭</Button>}>
    {error && <Alert type="error" title={error}/>}<Space style={{ margin: '16px 0' }}><Input aria-label="模板名称" placeholder="模板名称" value={name} maxLength={200} onChange={event => setName(event.target.value)}/><Button loading={busy} disabled={!name.trim()} onClick={() => void act(async () => { const record = await flush(); await api.request('templates', 'POST', { name, report_id: record.id, report_revision: record.revision }); setName(''); await refresh() })}>将当前布局存为模板</Button></Space>
    <div><label>应用到目标作业<Select mode="multiple" style={{ width: '100%', margin: '8px 0 16px' }} maxCount={5} value={selected} onChange={setSelected} options={jobs.map(job => ({ value: job.key, label: job.display_name || job.run_id || job.version_id }))}/></label></div>
    <List dataSource={items} locale={{ emptyText: '团队还没有结构模板' }} renderItem={item => <List.Item actions={[<Button key="apply" loading={busy} onClick={() => void act(async () => { const document = await api.request<Document>(`templates/${item.id}/apply`, 'POST', { jobs: selected.map(key => jobs.find(job => job.key === key)!) }); onApply(document); onClose() })}>应用</Button>, ...(item.can_edit ? [<Button key="update" onClick={() => void act(async () => { const report = await flush(); await api.request(`templates/${item.id}`, 'PUT', { name: item.name, report_id: report.id, report_revision: report.revision, expected_revision: item.revision }); await refresh() })}>更新为当前布局</Button>, <Button key="delete" danger onClick={() => Modal.confirm({ title: `删除模板“${item.name}”？`, onOk: () => act(async () => { await api.request(`templates/${item.id}`, 'DELETE', { expected_revision: item.revision }); await refresh() }) })}>删除</Button>] : [])]}><List.Item.Meta title={item.name} description={`修订 ${item.revision}`}/></List.Item>}/>
  </Modal>
}
