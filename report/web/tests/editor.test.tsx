/** 编辑器慢网、幂等重试与冲突保护的真实React状态测试。 */
import { act } from 'react'
import { createRoot } from 'react-dom/client'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { ApiError, ReportApi } from '../src/api/client'
import { emptyDocument, type ReportRecord } from '../src/api/types'
import { importTiles } from '../src/builder/state/science'
import { useEditor } from '../src/builder/state/editor'

Object.assign(globalThis, { IS_REACT_ACT_ENVIRONMENT: true })
/** 测试响应保留服务端真实必需字段。 */
function record(name: string, revision = 1): ReportRecord { return { id: 'report-test', project_id: 'p', task_id: 't', name, revision, created_by: 'u', updated_by: 'u', created_at: '2026-12-10', updated_at: '2026-12-10', deleted_at: null, document: emptyDocument(), capabilities: { edit: true } } }

let dispose: (() => void) | null = null
afterEach(() => { if (dispose) act(dispose); dispose = null; vi.useRealTimers() })
/** 挂载真实Hook，只有HTTP调用被替换，定时器和在途控制保留。 */
function editor(api: ReportApi) {
  let current!: ReturnType<typeof useEditor>
  const root = createRoot(document.createElement('div'))
  function Probe() { current = useEditor(api, 'new', () => {}); return null }
  act(() => root.render(<Probe/>))
  dispose = () => root.unmount()
  return () => current
}

describe('保存调度', () => {
  it('批量导入两条曲线与一张图片，首次保存含全部素材，整批可撤销重做', async () => {
    const api = new ReportApi('p', 't', 'https://studio.test/report/frame.html')
    api.create = vi.fn(async () => record('批量'))
    const state = editor(api)
    const tiles = ['residual', 'drag', 'pressure'].map((key, index) => ({
      id: key, label: key, type: index === 2 ? 'image' : 'metric-curve',
      source: { kind: index === 2 ? 'monitor-image' as const : 'metric' as const, key, attempt: 'latest' as const },
    }))
    const additions = tiles.map(tile => ({ id: tile.id, version: 1, type: tile.type, sources: [tile.source] }))
    act(() => state().update(doc => importTiles(doc, tiles, additions)))
    await act(async () => { await state().persist() })
    const first = vi.mocked(api.create).mock.calls[0][1]
    expect(first.tiles).toEqual(tiles)
    expect(first.elements?.map(el => [el.id, el.layout?.x, el.layout?.y])).toEqual([
      ['residual', 0, 0], ['drag', 6, 0], ['pressure', 0, 8],
    ])
    act(() => state().undo())
    expect(state().document).toEqual(emptyDocument())
    act(() => state().redo())
    expect(state().document).toEqual(first)
  })
  it('同一帧多个作业完成更新不会互相覆盖，撤销保持整条命令', () => {
    const state = editor(new ReportApi('p', 't', 'https://studio.test/report/frame.html'))
    act(() => state().change({ schema: 1, elements: [{ id: 'comparison', version: 1, type: 'curve-overlay', snapshots: { a: 'old-a', b: 'old-b' } }] }))
    act(() => {
      state().update(document => ({ ...document, elements: document.elements.map(element => ({ ...element, snapshots: { ...element.snapshots, a: 'new-a' } })) }), false)
      state().update(document => ({ ...document, elements: document.elements.map(element => ({ ...element, snapshots: { ...element.snapshots, b: 'new-b' } })) }), false)
    })
    expect(state().document.elements[0].snapshots).toEqual({ a: 'new-a', b: 'new-b' })
    act(() => state().undo())
    expect(state().document.elements).toEqual([])
  })
  it('慢创建期间的新增编辑不被旧响应覆盖，flush提交最新草稿', async () => {
    let resolve!: (value: ReportRecord) => void
    const api = new ReportApi('p', 't', 'https://studio.test/report/frame.html')
    api.create = vi.fn(() => new Promise<ReportRecord>(value => { resolve = value }))
    api.save = vi.fn(async (_id, _revision, name) => record(name, 2))
    const state = editor(api)
    act(() => state().change(emptyDocument(), '第一次'))
    let saving!: Promise<string>
    act(() => { saving = state().persist() })
    act(() => state().change(emptyDocument(), '期间的新编辑'))
    await act(async () => { resolve(record('第一次')); await saving })
    expect(state().name).toBe('期间的新编辑')
    expect(state().dirty).toBe(true)
    await act(async () => { await state().flush() })
    expect(api.create).toHaveBeenCalledTimes(1)
    expect(api.save).toHaveBeenCalledWith('report-test', 1, '期间的新编辑', expect.anything(), expect.any(String))
    expect(state().dirty).toBe(false)
  })
  it('网络失败重用原始请求意图，409后不自动覆盖', async () => {
    const api = new ReportApi('p', 't', 'https://studio.test/report/frame.html')
    api.create = vi.fn().mockRejectedValueOnce(new Error('网络失败')).mockResolvedValueOnce(record('修改'))
    api.save = vi.fn().mockRejectedValue(new ApiError('revision_conflict', '冲突', 409))
    const state = editor(api)
    act(() => state().change(emptyDocument(), '修改'))
    await act(async () => { await state().persist().catch(() => {}) })
    await act(async () => { await state().persist() })
    const calls = vi.mocked(api.create).mock.calls
    expect(calls[0]).toEqual(calls[1])
    act(() => state().change(emptyDocument(), '新内容'))
    await act(async () => { await state().persist().catch(() => {}) })
    expect(state().status).toBe('conflict')
    await act(async () => { await expect(state().persist()).rejects.toThrow('请先解决保存冲突') })
    expect(api.save).toHaveBeenCalledTimes(1)
  })
})
