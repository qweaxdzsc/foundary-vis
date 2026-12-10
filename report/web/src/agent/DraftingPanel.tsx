/** 用户主动选择证据，通过Studio既有Agent起草，逐值校验后预览接受。 */
import { useEffect, useRef, useState } from 'react'
import { Alert, Button, Checkbox, List, Modal, Space, Spin } from 'antd'
import { sendHost, hostMessage } from '../host/protocol'
import { ReportApi } from '../api/client'
import { identity, type Document, type Element } from '../api/types'
import { appendPosition } from '../builder/canvas/layout'
interface Evidence { digest: string; entries: { id: string; snapshot_id: string; label: string; value: unknown; unit: string | null }[] }
interface Part { text?: string; value?: unknown; unit?: string; evidence_id?: string; snapshot_id?: string; pointer?: string }
interface Suggestion { digest: string; blocks: { type: string; parts: Part[] }[] }

/** 只接受父窗口、同源和本次请求身份匹配的Agent回执。 */
export function DraftingPanel({ api, open, document, flush, onAccept, onClose }: { api: ReportApi; open: boolean; document: Document; flush: () => Promise<{ id: string; revision: number }>; onAccept: (elements: Element[]) => void; onClose: () => void }) {
  const all = [...new Set((document.elements ?? []).flatMap(element => Object.values(element.snapshots ?? {})))], [selected, setSelected] = useState<string[]>([]), [busy, setBusy] = useState(false), [error, setError] = useState(''), [evidence, setEvidence] = useState<Evidence | null>(null), [suggestion, setSuggestion] = useState<Suggestion | null>(null)
  const pending = useRef<{ id: string; report: string; evidence: Evidence; snapshots: string[] } | null>(null), timer = useRef<number | null>(null)
  useEffect(() => {
    if (!open) return
    /** Agent只能返回结构化声明，服务器校验通过前不进入草稿。 */
    const listener = (event: MessageEvent) => {
      const request = pending.current
      if (!request || !hostMessage(event) || event.data?.type !== 'report:draft-result' || event.data?.request_id !== request.id) return
      if (timer.current !== null) window.clearTimeout(timer.current)
      pending.current = null
      if (event.data.error) { setError('Studio Agent未完成本次起草：' + String(event.data.error)); setBusy(false); return }
      void api.request<Suggestion>(`reports/${request.report}/drafting/validate`, 'POST', { snapshots: request.snapshots, digest: request.evidence.digest, blocks: event.data.blocks }).then(value => { setSuggestion(value); setBusy(false) }, error => { setError(error.message); setBusy(false) })
    }
    window.addEventListener('message', listener)
    return () => { window.removeEventListener('message', listener); if (timer.current !== null) window.clearTimeout(timer.current); if (pending.current) sendHost('report:draft-cancel', { request_id: pending.current.id }); pending.current = null; setBusy(false) }
  }, [api, open])
  /** 用户明确发起后才把所选的脱敏证据交给宿主，不隐式选择模型。 */
  const generate = async () => {
    setBusy(true); setError(''); setSuggestion(null)
    try { const report = await flush(), evidence = await api.request<Evidence>(`reports/${report.id}/drafting/evidence`, 'POST', { snapshots: selected }); setEvidence(evidence); const id = identity(); pending.current = { id, report: report.id, evidence, snapshots: [...selected] }; sendHost('report:draft-request', { request_id: id, evidence }); timer.current = window.setTimeout(() => { pending.current = null; setBusy(false); setError('Studio Agent尚未返回建议，请在宿主中确认模型和起草请求') }, 300000) }
    catch (error) { setBusy(false); setError(error instanceof Error ? error.message : '证据读取失败') }
  }
  /** 接受建议是单条可撤销命令，证据引用随文字一起保存。 */
  const accept = () => {
    if (!suggestion) return
    const elements: Element[] = []
    for (const block of suggestion.blocks) {
      const citations = block.parts.filter(part => part.evidence_id), nodes = block.parts.map(part => part.text !== undefined ? { type: 'text', text: part.text } : { type: 'text', text: String(part.value) + (part.unit ? ' ' + part.unit : ''), marks: [{ type: 'link', attrs: { href: '#evidence-' + part.evidence_id } }] })
      const next: Element = { id: identity('el'), type: block.type, version: 1, jobs: [], sources: [], snapshots: Object.fromEntries(citations.map(part => [part.snapshot_id!, part.snapshot_id!])), settings: { title: block.type === 'conclusion' ? '科学结论' : block.type === 'heading' ? '章节' : '正文', citations, content: { type: 'doc', content: [{ type: block.type === 'heading' ? 'heading' : 'paragraph', ...(block.type === 'heading' ? { attrs: { level: 2 } } : {}), content: nodes }] } }, layout: appendPosition([...(document.elements ?? []), ...elements], 12, block.type === 'heading' ? 3 : 6) }
      elements.push(next)
    }
    onAccept(elements); setSuggestion(null); onClose()
  }
  return <Modal title="科学报告起草" open={open} width={760} onCancel={onClose} footer={<Space><Button onClick={onClose}>拒绝并关闭</Button>{suggestion ? <Button type="primary" onClick={accept}>接受建议</Button> : <Button type="primary" disabled={!selected.length || parent === window} loading={busy} onClick={() => void generate()}>交给Studio Agent起草</Button>}</Space>}>
    {parent === window && <Alert type="info" title="请从Studio任务入口打开报告，以使用现有Agent及模型选择"/>}{error && <Alert type="error" title={error}/>}
    <h4 style={{ marginTop: 16 }}>选择发送给Agent的证据</h4><Checkbox.Group value={selected} onChange={values => setSelected(values as string[])}><Space direction="vertical">{all.map(id => <Checkbox key={id} value={id}>{(document.elements ?? []).filter(element => Object.values(element.snapshots ?? {}).includes(id)).map(element => String(element.settings?.title ?? element.type)).join(' / ')}</Checkbox>)}</Space></Checkbox.Group>
    {busy && <div style={{ padding: 24 }}><Spin description="等待Studio确认模型与起草结果"/></div>}{suggestion && <div className="report-suggestion">{suggestion.blocks.map((block, index) => <p key={index}>{block.parts.map((part, offset) => part.text ?? <a key={offset} href={'#evidence-' + part.evidence_id}>{String(part.value)} {part.unit}</a>)}</p>)}</div>}
    {evidence && <List size="small" header="已核对的数字来源" dataSource={evidence.entries} renderItem={item => <List.Item id={'evidence-' + item.id}><Space><span>{item.label}</span><strong>{String(item.value)} {item.unit}</strong><small>{item.snapshot_id}</small></Space></List.Item>}/>}
  </Modal>
}
