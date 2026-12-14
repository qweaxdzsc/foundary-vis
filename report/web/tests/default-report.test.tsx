/** 默认版式、分区和固定输入缺失时的真实组件行为。 */
import { describe, expect, it, vi } from 'vitest'
import { renderToStaticMarkup } from 'react-dom/server'
import { act } from 'react'
import { createRoot } from 'react-dom/client'
import { defaultLayout } from '../src/builder/Builder'
import { EditableTitle } from '../src/builder/canvas/Canvas'
import { beginOperation, finishOperation, insertMaterial } from '../src/builder/state/science'
import { contents, elementTitle } from '../src/reader/contents'
import { StepFacts, EnvironmentFacts } from '../src/reader/RunFacts'
import type { Job } from '../src/api/types'

vi.hoisted(() => {
  Object.assign(globalThis, { matchMedia: () => ({ matches: false, addEventListener() {}, removeEventListener() {} }) })
})

Object.assign(globalThis, { IS_REACT_ACT_ENVIRONMENT: true })
const job: Job = { key: 'j', version_id: 'v2', run_id: 'run1', revision: 1, status: 'succeeded', color: '#224466', version_name: 'v2', display_name: '' }

describe('新建报告', () => {
  it('全宽工作流和并排参数与 YAML 绑定同一作业，两个标题不触发快照', () => {
    const elements = defaultLayout(job, '测试')
    expect(elements.map(el => [el.type, el.jobs, el.layout?.x, el.layout?.w])).toEqual([
      ['workflow-canvas', ['j'], 0, 12], ['parameters', ['j'], 0, 6], ['yaml', ['j'], 6, 6],
      ['heading', [], 0, 12], ['heading', [], 0, 12],
    ])
    expect(contents(elements).map(el => el.title)).toEqual(['监控', '结果'])
    const withVis = insertMaterial(elements, { id: 'v', version: 1, type: 'image', sources: [{ kind: 'visualization', attempt: 'latest' }] })
    const list = ['a', 'b'].reduce((els, id) => insertMaterial(els, { id, version: 1, type: 'metric-curve', sources: [{ kind: 'metric', attempt: 'latest' }] }), withVis)
    expect(list.map(el => el.layout?.y)).toEqual([0, 10, 10, 18, 28, 30, 20, 20])
  })
  it('首次缺数据压缩默认版块，刷新缺数据保留旧内容', () => {
    const [canvas] = defaultLayout(job, '测试')
    const old = { ...canvas, snapshots: { j: 'good' } }
    expect(finishOperation(beginOperation(canvas, 'j', 'a'), 'j', 'a', 'missing', true).layout?.h).toBe(6)
    const refreshed = finishOperation(beginOperation(old, 'j', 'a'), 'j', 'a', 'missing', true)
    expect(refreshed.snapshots).toEqual(old.snapshots)
    expect(refreshed.layout).toEqual(old.layout)
  })
  it('元素标题可直接编辑，回车保存，Esc 取消，阅读时不显示按钮', () => {
    const host = document.createElement('div')
    document.body.append(host)
    const root = createRoot(host), onSave = vi.fn()
    act(() => root.render(<EditableTitle title="压力" editable onSave={onSave} />))
    for (const key of ['Escape', 'Enter']) {
      act(() => host.querySelector('button')!.click())
      const input = host.querySelector('input')!
      input.value = '入口压力'
      act(() => { input.dispatchEvent(new KeyboardEvent('keydown', { key, bubbles: true })) })
    }
    expect(onSave.mock.calls).toEqual([['入口压力']])
    expect(elementTitle({ id: 'e', type: 'image', version: 1, settings: { title: '入口压力' } })).toBe('入口压力')
    act(() => root.render(<EditableTitle title="入口压力" editable={false} onSave={onSave} />))
    expect(host.innerHTML).toBe('<h4>入口压力</h4>')
    act(() => root.unmount())
    host.remove()
  })
  it('监控记录和步骤分开，未计时不补一分钟，环境标识不作为规格', () => {
    const data = { tracking_runs: [{ name: '工况', start_time: '2026-01-01T00:00:00Z', end_time: '2026-01-01T00:00:02Z' }] }
    const html = renderToStaticMarkup(<StepFacts run={{ steps: [] }} data={data} />)
    expect(html).toContain('MLflow 监控记录')
    expect(html).toContain('2 秒')
    const partial = renderToStaticMarkup(<StepFacts run={{ steps: [{ name: '求解' }] }} data={data} />)
    expect(partial).toContain('未记录')
    expect(partial).not.toContain('1 分')
    expect(partial).not.toContain('工况')
    const env = renderToStaticMarkup(<EnvironmentFacts env={{ runtime_tags: { 'awf.instance.id': 'id-1' } }} />)
    expect(env).toContain('未取得硬件配置和软件版本')
    expect(env.indexOf('id-1')).toBeGreaterThan(env.indexOf('<details>'))
  })
})

it('同一时轴上的重试和并行步骤按真实起止时间绘制，无时间戳不画位置', () => {
  const stamp = (n: number) => new Date(n * 1000).toISOString()
  const steps = [
    { name: '求解', started_at: stamp(0), finished_at: stamp(8), attempt_number: 1 },
    { name: '求解', started_at: stamp(8), finished_at: stamp(10), attempt_number: 2 },
    { name: '工况', started_at: stamp(2), finished_at: stamp(6) },
    { name: '未知', duration_seconds: 5 },
  ]
  const host = document.createElement('div')
  host.innerHTML = renderToStaticMarkup(<StepFacts run={{ steps }} data={{}} />)
  expect(host.textContent).toContain('第 2 次')
  expect(Array.from(host.querySelectorAll('.steps b'), el => el.getAttribute('style'))).toEqual([
    'left:0%;width:80%', 'left:80%;width:20%', 'left:20%;width:40%',
  ])
  const unknown = renderToStaticMarkup(<StepFacts run={{ steps: [], duration_seconds: 1140 }} data={{}} />)
  expect(unknown).not.toContain('19 分')
})

it('区分申请和分配，两种设备分别展示且相同配置合并', () => {
  const env = {
    execution: { allocation: { cpu_cores: 8 } }, resolved_execution: { allocation: { cpu_cores: 6 } },
    details: { attempts: ['cpu','cuda:0','cpu'].map((device,i) => ({ step_id: '求解', attempt_id: 'a' + i, device })) },
    source_states: { details: { source: 'snapshot' } },
  }
  const html = renderToStaticMarkup(<EnvironmentFacts env={env} />)
  for (const label of ['8 核','6 核','Control 留存','2 种配置','2 次执行','cuda:0']) expect(html).toContain(label)
})
