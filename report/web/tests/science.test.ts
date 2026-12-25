/** 多作业异步固化、来源重开和目录跟随标题的行为回归。 */
import { describe, expect, it } from 'vitest'
import type { Element, SourceRef } from '../src/api/types'
import { beginMetricChange, beginOperation, finishOperation, pendingOperations, sourceIdentity } from '../src/builder/state/science'
import { contents } from '../src/reader/contents'

describe('多作业固化', () => {
  it('乱序完成保留全部作业，迟到操作不能替换刷新或撤销的结果', () => {
    let element: Element = { id: 'comparison', version: 1, type: 'curve-overlay', jobs: ['a', 'b'], snapshots: { a: 'old-a', b: 'old-b' } }
    element = beginOperation(beginOperation(element, 'a', 'op-a'), 'b', 'op-b')
    element = finishOperation(element, 'b', 'op-b', 'new-b')
    expect(element.snapshots).toEqual({ a: 'old-a', b: 'new-b' })
    expect(pendingOperations(element)).toEqual({ a: 'op-a' })
    element = beginOperation(element, 'a', 'op-a2')
    expect(finishOperation(element, 'a', 'op-a', 'wrong')).toBe(element)
    element = finishOperation(element, 'a', 'op-a2', 'new-a')
    expect(element.snapshots).toEqual({ a: 'new-a', b: 'new-b' })
    expect(pendingOperations(element)).toEqual({})
    expect(finishOperation(element, 'a', 'op-a2', 'late')).toBe(element)
  })
  it('旧版单操作可以续取或取消，取消保留之前成功快照', () => {
    const legacy: Element = { id: 'image', version: 1, type: 'image', jobs: ['a'], settings: { operation_id: 'old-op', operation_job: 'a' }, snapshots: { a: 'original' } }
    expect(pendingOperations(legacy)).toEqual({ a: 'old-op' })
    const canceled = finishOperation(legacy, 'a', 'old-op')
    expect(canceled.snapshots).toEqual({ a: 'original' })
    expect(pendingOperations(canceled)).toEqual({})
    expect(canceled.settings?.operation_id).toBeUndefined()
  })
  it('来源重开补默认字段不丢失可用性，图像换步不改变逻辑目录项', () => {
    const source: SourceRef = { kind: 'monitor-image', attempt: 'latest', call_path: 'evaluate/case-090', key: 'u/field' }
    const reopened: SourceRef = { ...source, step_id: null, attempt: 'latest', revision: null, step: 20 }
    expect(sourceIdentity(source, false)).toBe(sourceIdentity(reopened, false))
    expect(sourceIdentity(source)).not.toBe(sourceIdentity(reopened))
    expect(sourceIdentity(source)).not.toBe(sourceIdentity({ ...source, call_path: 'evaluate/case-091' }))
  })
  it('目录按画布顺序使用正文标题和稳定锚点', () => {
    expect(contents([
      { id: 'later', version: 1, type: 'heading', layout: { x: 0, y: 8, w: 12, h: 3 }, settings: { content: { content: [{ content: [{ text: '结果' }] }] } } },
      { id: 'text', version: 1, type: 'text' },
      { id: 'first', version: 1, type: 'heading', layout: { x: 0, y: 0, w: 12, h: 3 }, settings: { title: '实验设置' } },
    ])).toEqual([{ id: 'first', title: '实验设置' }, { id: 'later', title: '结果' }])
  })
})

describe('图表整组换源', () => {
  const original: Element = {
    id: 'chart', version: 1, type: 'echarts', jobs: ['a', 'b'], snapshots: { a: 'old-a', b: 'old-b' },
    settings: { metrics: ['loss'], step_range: [10, 50], customTitle: true, title: '我的对比' },
    sources: [{ kind: 'metric', attempt: 'latest', key: 'loss' }],
  }
  const sources: SourceRef[] = [{ kind: 'metric', attempt: 'latest', key: 'error' }]
  const start = beginMetricChange(original, sources, { a: 'one', b: 'two' })
  const first = finishOperation(start, 'b', 'two', 'new-b')
  it('作业完成顺序不影响展示，重开后整组成功才更换同数量的指标并清除旧筛选', () => {
    expect(first.snapshots).toEqual(original.snapshots)
    expect(first.sources).toEqual(original.sources)
    expect(pendingOperations(first)).toEqual({ a: 'one' })
    const saved = finishOperation(JSON.parse(JSON.stringify(first)), 'a', 'one', 'new-a')
    expect(saved.snapshots).toEqual({ a: 'new-a', b: 'new-b' })
    expect(saved.sources).toEqual(sources)
    expect(saved.settings).toEqual({ title: '我的对比', customTitle: true, operation_ids: {} })
  })
  it('失败、取消及缺失输入不混入新快照，迟到结果不能复活候选', () => {
    for (const result of [finishOperation(first, 'a', 'one'), finishOperation(start, 'a', 'one', 'missing', true)]) {
      expect(result).toEqual(original)
      expect(finishOperation(result, 'b', 'two', 'late')).toBe(result)
    }
  })
})
