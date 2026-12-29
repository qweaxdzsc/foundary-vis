/** 在独立候选文档中核对变更，关闭或失败均不会提前写入草稿。 */
import { useEffect, useRef, useState } from 'react'
import { Alert, Button, Checkbox, Modal, Spin, Tag } from 'antd'
import { ApiError, type ReportApi } from '../api/client'
import { identity, type Document } from '../api/types'
import { elementDefinition } from '../elements/registry'
import { isAsset } from './state/refresh'
import type { Change } from './state/groupRefresh'
type Candidate = { candidate: string; changes: Change[]; request: string }

/** 预检与确认固定在同一修订，重试提交沿用原请求号。 */
export function GroupRefresh({
  api,
  id,
  revision,
  doc,
  selected,
  save,
  onClose,
}: {
  api: ReportApi
  id: string
  revision: number
  doc: Required<Document>
  selected: string | null
  save: (candidate: Candidate) => Promise<void>
  onClose: () => void
}) {
  const assets = doc.elements.filter(isAsset)
  const [ids, setIds] = useState(() =>
    assets.some((a) => a.id === selected) ? [selected!] : assets.map((a) => a.id),
  )
  const [candidate, setCandidate] = useState<Candidate>()
  const [error, setError] = useState('')
  const [progress, setProgress] = useState('')
  const [saving, setSaving] = useState(false)
  const [conflict, setConflict] = useState(false)
  const controller = useRef<AbortController | null>(null)
  useEffect(() => () => controller.current?.abort(), [])
  const busy = !!progress || saving
  const names = new Map(
    assets.map((el, i) => [
      el.id,
      i + 1 + '. ' + String(el.settings?.title || elementDefinition(el.type)?.name || el.type),
    ]),
  )
  /** 候选快照未引用时由现有暂存保留策略清理。 */
  async function prepare() {
    if (controller.current) return
    const request = new AbortController()
    controller.current = request
    setError('')
    try {
      setProgress('正在核对来源并采集候选快照…')
      const result = await api.refreshTool<Omit<Candidate,'request'>>(id,'query',{
        refresh:{expected_revision:revision,request_id:identity(),elements:ids}
      },request.signal)
      if (!request.signal.aborted) setCandidate({...result,request:identity()})
    } catch (err) {
      if (!request.signal.aborted) setError((err instanceof ApiError && err.details.job
        ? '作业 ' + String(err.details.job) + ' 未能完成采集，请检查权限与来源'
        : (err as Error).message) + '。整组保留原数据。')
    } finally {
      controller.current = null
      setProgress('')
    }
  }
  /** 请求结果不明时禁止开启另一批写入，重试可由服务器幂等回放。 */
  async function confirm() {
    if (!candidate || saving) return
    setSaving(true)
    setError('')
    try {
      await save(candidate)
      onClose()
    } catch (err) {
      if (err instanceof ApiError && err.status === 409) {
        setConflict(true)
        setError('草稿版本已变化，未覆盖其他编辑。请重新加载后再核对。')
      } else setError((err as Error).message + '。请重试原请求或重新打开报告核对结果。')
    } finally {
      setSaving(false)
    }
  }
  return (
    <Modal
      open
      width={820}
      title={'成组刷新 · 修订 ' + revision}
      onCancel={onClose}
      closable={!saving}
      mask={{ closable: !saving }}
      keyboard={!saving}
      footer={[
        <Button key="cancel" disabled={saving} onClick={onClose}>
          {progress ? '停止采集' : '关闭'}
        </Button>,
        candidate ? (
          <Button type="primary" key="commit" loading={saving} disabled={conflict} onClick={() => void confirm()}>
            确认整组替换
          </Button>
        ) : (
          <Button type="primary" key="prepare" disabled={!ids.length} loading={busy} onClick={() => void prepare()}>
            检查更新
          </Button>
        ),
      ]}
    >
      <p>
        {candidate
          ? '请核对每个作业的来源与数据。确认后保存为一个修订，可整组撤销。'
          : '选择需要同步更新的元素。先采集候选数据，任一来源失败都不会替换原内容。'}
      </p>
      {error && <Alert type="error" title={error} />}
      {!candidate && (
        <div className="refresh-options">
          <Checkbox
            disabled={busy || !assets.length}
            checked={!!ids.length && ids.length === assets.length}
            indeterminate={!!ids.length && ids.length < assets.length}
            onChange={(e) => setIds(e.target.checked ? assets.map((a) => a.id) : [])}
          >
            全选 · 已选 {ids.length} / {assets.length}
          </Checkbox>
          {assets.map((el) => (
            <Checkbox
              key={el.id}
              disabled={busy}
              checked={ids.includes(el.id)}
              onChange={(e) => setIds(e.target.checked ? [...ids, el.id] : ids.filter((key) => key !== el.id))}
            >
              {names.get(el.id)}　
              <small>
                {el.jobs?.length} 个作业 · {el.sources?.map((s) => s.kind === 'geometry' ? '三维切面 · 修订 ' + s.revision : s.key || s.path || s.kind).join('、')}
              </small>
            </Checkbox>
          ))}
        </div>
      )}
      {progress && (
        <p>
          <Spin size="small" />
          　{progress}
        </p>
      )}
      {candidate && (
        <div className="refresh-diff">
          <table>
            <thead>
              <tr>
                <th>元素与作业</th>
                <th>当前快照</th>
                <th>候选快照</th>
              </tr>
            </thead>
            <tbody>
              {candidate.changes.map((c) => (
                <tr key={c.element + ':' + c.job}>
                  <td>
                    <strong>{names.get(c.element)}</strong>
                    <br />
                    {c.job} · {c.source}
                  </td>
                  <td>{c.before}</td>
                  <td>
                    <Tag color={c.changed ? 'blue' : 'default'}>{c.changed ? '有变化' : '内容一致'}</Tag>
                    {c.after}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </Modal>
  )
}
