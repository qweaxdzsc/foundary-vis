/** 导出前先保存全部编辑，固定修订后显示进度与成功下载。 */
import { useEffect, useState } from 'react'
import { Alert, Button, List, Modal, Select, Space, Spin } from 'antd'
import { ReportApi, type ExportOperation, type Publication } from '../api/client'
import { identity, type Document } from '../api/types'

/** 导出请求失败不会自动用另一个修订重试。 */
export function ExportPanel({ api, open, initialFormat = 'html', canEdit, document, flush, onClose }: { api: ReportApi; open: boolean; initialFormat?: string; canEdit: boolean; document: Document; flush: () => Promise<{ id: string; revision: number }>; onClose: () => void }) {
  const [format, setFormat] = useState(initialFormat), [operation, setOperation] = useState<ExportOperation | null>(null), [publications, setPublications] = useState<Publication[]>([]), [reportId, setReportId] = useState(''), [busy, setBusy] = useState(false), [error, setError] = useState('')
  useEffect(() => { if (open) setFormat(initialFormat) }, [open, initialFormat])
  useEffect(() => { if (!open) return; let active = true; setError(''); void flush().then(async record => { if (active) { setReportId(record.id); setPublications(await api.publications(record.id)) } }, error => { if (active) setError(error.message) }); return () => { active = false } }, [open, api])
  useEffect(() => {
    if (!operation || !['queued', 'running'].includes(operation.status)) return
    let active = true, timer: number
    /** 有界轮询只查询已固定导出，不重新发起取数或导出。 */
    const poll = async () => { try { const value = await api.exportStatus(reportId, operation.id); if (!active) return; setOperation(value); if (['queued', 'running'].includes(value.status)) timer = window.setTimeout(() => void poll(), 1000) } catch (error) { if (active) setError(error instanceof Error ? error.message : '状态读取失败') } }
    void poll(); return () => { active = false; window.clearTimeout(timer) }
  }, [api, reportId, operation?.id, operation?.status])
  /** 只有用户点击才产生新导出或发布；读取面板只保存现有编辑。 */
  const run = async (publish = false) => {
    setBusy(true); setError('')
    try { const record = await flush(); setReportId(record.id); if (publish) { await api.publish(record.id, record.revision, identity()); setPublications(await api.publications(record.id)) } else setOperation(await api.export(record.id, record.revision, format, identity())) }
    catch (error) { setError(error instanceof Error ? error.message : '操作失败') }
    finally { setBusy(false) }
  }
  return <Modal title="导出与发布版本" open={open} onCancel={onClose} footer={<Button onClick={onClose}>关闭</Button>} width={640}>
    <p>本次文件包含 {(document.elements ?? []).length} 个元素与 {(document.jobs ?? []).length} 个已加载作业的固定内容，下载后可独立阅读。</p><details><summary>查看包含内容</summary><ul>{(document.elements ?? []).map(element => <li key={element.id}>{String(element.settings?.title ?? element.type)} · {Object.keys(element.snapshots ?? {}).length} 个成功快照</li>)}</ul></details>
    <Space wrap style={{ margin: '16px 0' }}><Select aria-label="导出格式" value={format} onChange={setFormat} style={{ width: 220 }} options={[{ value: 'html', label: '离线HTML（可交互）' }, { value: 'pdf', label: 'PDF' }, { value: 'zip', label: 'ZIP（报告与原始数据）' }, { value: 'docx', label: 'Word' }, { value: 'pptx', label: 'PowerPoint' }]}/><Button type="primary" loading={busy} onClick={() => void run()}>生成本地文件</Button>{canEdit && <Button loading={busy} onClick={() => void run(true)}>发布当前修订</Button>}</Space>
    {error && <Alert type="error" title={error}/>} {operation && <Alert type={operation.status === 'failed' || operation.status === 'interrupted' ? 'error' : operation.status === 'succeeded' ? 'success' : 'info'} title={`修订 ${operation.revision} · ${operation.status === 'succeeded' ? '导出完成' : operation.status === 'failed' ? '导出失败' : operation.status === 'interrupted' ? '导出被中断' : '正在生成'}`} description={operation.error_code} action={operation.status === 'succeeded' ? <Button type="primary" href={api.downloadUrl(reportId, operation.id)}>下载 {operation.format.toUpperCase()}</Button> : ['queued', 'running'].includes(operation.status) ? <Spin size="small"/> : undefined}/>}
    <h4 style={{ marginTop: 24 }}>发布历史</h4><List dataSource={publications} locale={{ emptyText: '尚未发布' }} renderItem={item => <List.Item actions={[<a key="read" href={api.publicationViewUrl(reportId, item.id)} target="_blank" rel="noopener noreferrer">在线阅读</a>, <a key="download" href={api.publicationUrl(reportId, item.id)}>下载固定版本</a>]}><List.Item.Meta title={`版本 ${item.number} · 草稿修订 ${item.revision}`} description={new Date(item.created_at).toLocaleString()}/></List.Item>}/>
  </Modal>
}
