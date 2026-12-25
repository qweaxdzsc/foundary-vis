/** 单项刷新对来源、快照和最新可用修订的限制。 */
import { describe, expect, it } from 'vitest'
import type { Catalog } from '../src/api/client'
import type { Element, SourceRef } from '../src/api/types'
import { isAsset, resolveAsset } from '../src/builder/state/refresh'
import { beginOperation, finishOperation } from '../src/builder/state/science'

/** 创建名称完全相同的多条记录，验证选择不依赖名称和列表顺序。 */
function catalog(type: string, ...sources: SourceRef[]): Catalog {
  return { state: 'ready', items: sources.map((source, i) => ({ id: String(i), name: '相同名称', read_state: 'ready', source, type })) }
}

const cut: SourceRef = { kind: 'geometry', visualization_id: 'workspace', key: 'slice1', revision: 2, attempt: 'latest' }
const updated = { ...cut, revision: 4 }
const element: Element = { id: 'e', type: 'scene3d', version: 1, jobs: ['j'], sources: [cut],
  snapshots: { j: 'old' }, settings: { title: '我的截面', background: '#fff' } }

describe('资产刷新', () => {
  it('同一工作区同一切面取最高修订，拒绝其他视图、同名对象和回退', () => {
    const others = [{ ...updated, key: 'slice2' }, { ...updated, visualization_id: 'other' }, { ...cut, revision: 1 }]
    expect(resolveAsset(catalog('scene3d', ...others, updated, cut), cut, 'scene3d').source).toEqual(updated)
    expect(() => resolveAsset(catalog('scene3d', ...others), cut, 'scene3d')).toThrow('重新选择')
    expect(() => resolveAsset(catalog('image', updated), cut, 'scene3d')).toThrow('重新选择')
  })
  it('刷新途中保存重开，成功后一起替换来源与快照，失败和换源不覆盖原内容', () => {
    const pending = beginOperation(element, 'j', 'op', [updated])
    expect(pending.snapshots).toEqual(element.snapshots)
    expect(pending.sources).toEqual([cut])
    const reopened = { ...pending, sources: [{ ...cut, step: null }] }
    const done = finishOperation(reopened, 'j', 'op', 'new')
    expect(done.snapshots).toEqual({ j: 'new' })
    expect(done.sources).toEqual([updated])
    expect(done.settings).toEqual({ ...element.settings, operation_ids: {} })
    for (const failed of [finishOperation(pending, 'j', 'op'), finishOperation(pending, 'j', 'op', 'missing', true)]) {
      expect(failed.snapshots).toEqual(element.snapshots)
      expect(failed.sources).toEqual([cut])
      expect(failed.settings?.refreshTarget).toBeUndefined()
    }
    const changed = { ...pending, sources: [{ ...cut, key: 'other' }] }
    expect(finishOperation(changed, 'j', 'op', 'late').snapshots).toEqual(element.snapshots)
  })
  it('工作区数据移位后按稳定身份找回，旧版序号不能跨修订替换', () => {
    const tab: SourceRef = { ...cut, kind: 'visualization', key: 'data:0:abc' }
    const latest = { ...tab, revision: 3, key: 'data:4:abc' }
    const data = catalog('table', { ...latest, key: 'data:0:other' }, latest)
    expect(resolveAsset(data, tab, 'table').source).toEqual(latest)
    expect(() => resolveAsset(data, { ...tab, key: 'data:0' }, 'table')).toThrow('重新选择')
  })
  it('同格式有歧义时保留原成品，不擅自改选其他导出', () => {
    const png: SourceRef = { ...cut, kind: 'visualization', key: null, export_id: 'chosen', visualization_id: 'vis1' }
    const other = { ...png, export_id: 'other' }
    expect(resolveAsset(catalog('visualization', other, png), png, 'visualization').source).toEqual(png)
    expect(() => resolveAsset(catalog('visualization', other), png, 'visualization')).toThrow('重新选择')
    const next = { ...other, revision: 5 }
    expect(resolveAsset(catalog('visualization', next), png, 'visualization').source).toEqual(next)
    expect(() => resolveAsset(catalog('visualization', { ...other, revision: 4 }, { ...other, revision: 4, export_id: 'third' }), png, 'visualization')).toThrow('多份')
  })
  it('MLflow 按工况和路径匹配，图像保留手选步数', () => {
    const metric: SourceRef = { kind: 'metric', call_path: 'Train/A', key: 'loss', attempt: 'latest' }
    const items = catalog('metric-curve', { ...metric, call_path: 'Train/B' }, metric)
    expect(resolveAsset(items, metric, 'metric-curve').id).toBe('1')
    const image: SourceRef = { ...metric, kind: 'monitor-image', step: 2 }
    const images = catalog('image', { ...image, step: undefined })
    images.items[0].steps = [2, 3]
    expect(resolveAsset(images, image, 'image').source.step).toBe(2)
    expect(() => resolveAsset(images, { ...image, step: 1 }, 'image')).toThrow('不可用')
  })
  it('画布展示素材和监控指标入口，隐藏本地上传和编译元素入口', () => {
    expect(isAsset(element)).toBe(true)
    expect(isAsset({ ...element, type: 'metric-comparison', sources: [{ kind: 'run', attempt: 'latest' }] })).toBe(true)
    expect(isAsset({ ...element, type: 'upload-image', sources: [{ kind: 'upload', attempt: 'latest' }] })).toBe(false)
    expect(isAsset({ ...element, type: 'yaml', sources: [{ kind: 'compilation', attempt: 'latest' }] })).toBe(false)
  })
})
