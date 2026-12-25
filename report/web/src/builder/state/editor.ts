/** 草稿命令、撤销和单在途保存；迟到响应只能推进服务器修订。 */
import { useCallback, useEffect, useRef, useState } from 'react'
import { ApiError, ReportApi } from '../../api/client'
import { emptyDocument, identity, normalizeDocument, type Document, type ReportRecord } from '../../api/types'

type Content = { name: string; document: Required<Document> }
export type SaveState = 'clean' | 'dirty' | 'saving' | 'saved' | 'error' | 'conflict'

/** 通过单在途保存和稳定请求意图避免慢网丢编辑及重复创建。 */
export function useEditor(api: ReportApi, initialId: string | 'new', onIdentity: (id: string) => void) {
  const [content, setContent] = useState<Content>({ name: '未命名报告', document: emptyDocument() })
  const [status, setStatus] = useState<SaveState>('clean'), [error, setError] = useState(''), [loading, setLoading] = useState(initialId !== 'new')
  const [canEdit, setCanEdit] = useState(initialId === 'new'), [historyVersion, setHistoryVersion] = useState(0)
  const model = useRef({ id: initialId === 'new' ? null : initialId, revision: 0, generation: 0, savedGeneration: 0, content, past: [] as Content[], future: [] as Content[], pending: null as null | { id: string | null; revision: number; content: Content; generation: number; requestId: string } })
  const inFlight = useRef<Promise<string> | null>(null), blocked = useRef(false), active = useRef(true), onId = useRef(onIdentity)
  onId.current = onIdentity

  /** 从服务端完整载入，只有明确载入动作才替换本地草稿。 */
  const accept = useCallback((report: ReportRecord) => {
    const next = { name: report.name, document: normalizeDocument(report.document) }
    model.current = { id: report.id, revision: report.revision, generation: 0, savedGeneration: 0, content: next, past: [], future: [], pending: null }
    blocked.current = false; setContent(next); setCanEdit(report.capabilities?.edit ?? true); setStatus('saved'); setError(''); setHistoryVersion(value => value + 1)
  }, [])

  useEffect(() => {
    active.current = true
    const controller = new AbortController()
    if (initialId !== 'new') void api.read(initialId, controller.signal).then(accept, error => { if (!controller.signal.aborted) setError(error.message) }).finally(() => { if (!controller.signal.aborted) setLoading(false) })
    return () => { active.current = false; controller.abort() }
  }, [api, initialId, accept])

  /** 一次用户意图是一条历史记录；批量导入和模板也按一条撤销。 */
  const change = useCallback((document: Document, name?: string, history = true) => {
    const current = model.current
    const next = { name: name ?? current.content.name, document: normalizeDocument(document) }
    if (history) { current.past = [...current.past.slice(-99), structuredClone(current.content)]; current.future = [] }
    current.content = next; current.generation += 1
    setContent(next); setHistoryVersion(value => value + 1); if (!blocked.current) setStatus('dirty')
  }, [])

  /** 异步响应从同步模型取最新内容，同一帧多个作业完成也不会互相覆盖。 */
  const update = useCallback((transform: (document: Required<Document>) => Document, history = true) => {
    change(transform(model.current.content.document), undefined, history)
  }, [change])

  /** 单在途请求失败时保留原意图，重试后再保存期间新增的编辑。 */
  const persist = useCallback((): Promise<string> => {
    if (inFlight.current) return inFlight.current
    if (blocked.current) return Promise.reject(new Error('请先解决保存冲突'))
    const current = model.current
    const pending = current.pending ?? { id: current.id, revision: current.revision, content: structuredClone(current.content), generation: current.generation, requestId: identity() }
    current.pending = pending
    setStatus('saving'); setError('')
    const work = (async () => {
      try {
        const report = pending.id ? await api.save(pending.id, pending.revision, pending.content.name, pending.content.document, pending.requestId) : await api.create(pending.content.name, pending.content.document, pending.requestId)
        current.id = report.id; current.revision = report.revision; current.savedGeneration = pending.generation; current.pending = null
        if (!pending.id) onId.current(report.id)
        if (active.current) setStatus(current.generation === current.savedGeneration ? 'saved' : 'dirty')
        return report.id
      } catch (error) {
        if (active.current) {
          const conflict = error instanceof ApiError && error.status === 409
          blocked.current = conflict; setStatus(conflict ? 'conflict' : 'error'); setError(error instanceof Error ? error.message : '保存失败')
        }
        throw error
      } finally { inFlight.current = null }
    })()
    inFlight.current = work
    return work
  }, [api])

  useEffect(() => {
    if (status !== 'dirty' || !canEdit) return
    const timer = window.setTimeout(() => { void persist().catch(() => {}) }, 1000)
    return () => window.clearTimeout(timer)
  }, [content, status, canEdit, persist])

  /** 撤销仅改变本地文档，后续正常修订保存。 */
  const undo = useCallback(() => {
    const value = model.current, previous = value.past.pop()
    if (!previous) return
    value.future.unshift(structuredClone(value.content)); value.content = previous; value.generation += 1
    setContent(previous); setHistoryVersion(version => version + 1); if (!blocked.current) setStatus('dirty')
  }, [])
  /** 重做使用原始整条命令，保留快照身份。 */
  const redo = useCallback(() => {
    const value = model.current, next = value.future.shift()
    if (!next) return
    value.past.push(structuredClone(value.content)); value.content = next; value.generation += 1
    setContent(next); setHistoryVersion(version => version + 1); if (!blocked.current) setStatus('dirty')
  }, [])
  /** 仅接纳自己刚提交的工具修订，并为整批操作保留一次撤销。 */
  const acceptTools = useCallback(async (revision: number) => {
    const previous=model.current
    if (!previous.id) throw Error('请先保存报告')
    const report=await api.read(previous.id)
    if(model.current!==previous || previous.generation!==previous.savedGeneration || previous.revision+1!==revision || report.revision!==revision)
      throw Error('工具已写入，检测到其他编辑。请保留本地修改并重新载入。')
    accept(report)
    model.current.past=[...previous.past.slice(-99),structuredClone(previous.content)]
  },[api,accept])
  /** 载入最新是明确丢弃本地编辑的用户动作。 */
  const reload = useCallback(async () => { if (model.current.id) accept(await api.read(model.current.id)) }, [api, accept])
  /** 另存当前本地内容，冲突草稿不丢失。 */
  const saveCopy = useCallback(async () => {
    const current = model.current
    const report = await api.create(current.content.name.slice(0, 196) + ' 副本', current.content.document, identity())
    accept(report); onId.current(report.id)
  }, [api, accept])
  /** 导出和发布前把在途保存期间发生的编辑也全部提交。 */
  const flush = useCallback(async () => {
    let id = model.current.id
    if (id && model.current.generation === model.current.savedGeneration) return { id, revision: model.current.revision }
    do { id = await persist() } while (model.current.generation !== model.current.savedGeneration)
    return { id, revision: model.current.revision }
  }, [persist])
  return { ...content, loading, canEdit, status, error, id: model.current.id, revision: model.current.revision, dirty: model.current.generation !== model.current.savedGeneration, canUndo: model.current.past.length > 0, canRedo: model.current.future.length > 0, change, update, persist, flush, undo, redo, acceptTools, reload, saveCopy, historyVersion }
}
