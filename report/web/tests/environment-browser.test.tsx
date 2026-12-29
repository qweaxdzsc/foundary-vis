/** 验证运行环境结构化展示与素材弹窗监控未启用/不可用反馈。 */
import { act } from 'react'
import { createRoot } from 'react-dom/client'
import { afterEach, describe, expect, it, vi } from 'vitest'

vi.hoisted(() => {
  Object.assign(globalThis, {
    IS_REACT_ACT_ENVIRONMENT: true,
    matchMedia:
      globalThis.matchMedia ??
      ((query: string) => ({
        matches: false,
        media: query,
        onchange: null,
        addListener: () => {},
        removeListener: () => {},
        addEventListener: () => {},
        removeEventListener: () => {},
        dispatchEvent: () => false,
      })),
    ResizeObserver:
      globalThis.ResizeObserver ??
      class {
        observe() {}
        unobserve() {}
        disconnect() {}
      },
    IntersectionObserver:
      globalThis.IntersectionObserver ??
      class {
        observe() {}
        unobserve() {}
        disconnect() {}
      },
  })
})

import { ReportApi } from '../src/api/client'
import type { Element, Job } from '../src/api/types'
import { MaterialBrowser } from '../src/builder/browser/MaterialBrowser'
import { ElementView } from '../src/reader/ElementView'
import { ExportPanel } from '../src/reader/ExportPanel'

let dispose: (() => void) | null = null
afterEach(() => {
  if (dispose) act(dispose)
  dispose = null
  document.body.innerHTML = ''
})

describe('真实 Control 环境展示与监控状态提示', () => {
  it('运行环境快照渲染执行规格、运行时标签及降级说明', async () => {
    const container = document.createElement('div')
    document.body.appendChild(container)
    const root = createRoot(container)
    dispose = () => root.unmount()

    const element: Element = {
      id: 'env1',
      type: 'environment',
      version: 1,
      jobs: ['j1'],
      snapshots: { j1: 'snp_env' },
      settings: { showSource: false },
    }
    const job: Job = { key: 'j1', version_id: 'v1', version_name: 'v1', revision: 3, run_id: 'run_001', display_name: '基准', status: 'succeeded', color: '#2a78d6' }
    const snapshot = {
      id: 'snp_env',
      kind: 'environment',
      created_at: '2026-12-10T08:00:00Z',
      provenance: { version_id: 'v1', run_id: 'run_001', status: 'succeeded' },
      data: {
        kind: 'environment',
        environment: {
          execution: { profile: 'gpu-a100', allocation: { cpu_cores: 8, gpu_count: 1, memory_gib: 32, walltime_seconds: 3600 } },
          compute_origin: 'staging-compute',
          revision: 3,
          runtime_tags: { 'awf.resource.gpu': 'NVIDIA A100 80GB' },
          source_states: { monitoring: { state: 'disabled', reason: '当前控制服务未启用 MLflow 监控' } },
        },
      },
    }

    await act(async () => {
      root.render(
        <ElementView
          element={element}
          jobs={[job]}
          source={{ load: async () => snapshot, file: () => '' }}
          editable={false}
          headings={[]}
        />,
      )
      await Promise.resolve()
      await Promise.resolve()
    })

    expect(container.textContent).toContain('gpu-a100')
    expect(container.textContent).toContain('8 核')
    expect(container.textContent).toContain('1 卡')
    expect(container.textContent).toContain('NVIDIA A100 80GB')
    expect(container.textContent).toContain('当前控制服务未启用 MLflow 监控')
  })

  it('导入过程监控在 Control 未启用 MLflow 时给出明确提示', async () => {
    const container = document.createElement('div')
    document.body.appendChild(container)
    const root = createRoot(container)
    dispose = () => root.unmount()

    const api = new ReportApi('p', 't', 'https://studio.test/report/frame.html')
    api.catalog = vi.fn(async () => ({
      items: [],
      state: 'disabled',
      reason_code: 'monitoring_disabled',
      reason: '当前控制服务未启用 MLflow 监控',
    }))
    const job: Job = { key: 'j1', version_id: 'v1', version_name: 'v1', revision: 1, run_id: 'run_001', display_name: '初始参数', status: 'succeeded', color: '#2a78d6' }

    await act(async () => {
      root.render(
        <MaterialBrowser
          api={api}
          job={job}
          domain="mon"
          onClose={() => {}}
          onImport={() => {}}
        />,
      )
      await Promise.resolve()
      await Promise.resolve()
    })

    expect(document.body.textContent).toContain('当前控制服务未启用 MLflow 监控')
  })

  it('自动保存的网格与切面按层级浏览，直接导入切面保留固定节点和修订', async () => {
    const container = document.createElement('div')
    document.body.appendChild(container)
    const root = createRoot(container)
    dispose = () => root.unmount()
    const api = new ReportApi('p', 't', 'https://studio.test/report/frame.html')
    const source = { kind: 'geometry' as const, visualization_id: 'workspace', revision: 7, attempt: 'latest' as const }
    const items = [
      { id: 'root', name: 'fields.vtk', kind: 'source', tree: ['任务工作区'], source: { ...source, key: 'root' } },
      { id: 'slice', name: '切面 001', kind: 'slice', parent: 'root', tree: ['任务工作区', 'fields.vtk'], source: { ...source, key: 'slice' } },
    ].map(item => ({ ...item, type: 'scene3d', revision: 7, read_state: 'ready' }))
    api.catalog = vi.fn(async (_, kind) => ({ state: 'ready', items: kind === 'visualizations' ? items : [] }))
    const job: Job = { key: 'j', version_id: 'v1', revision: 1, run_id: 'run', color: '#2a78d6', display_name: '', status: 'succeeded', version_name: 'v1' }
    const save = vi.fn()
    await act(async () => { root.render(<MaterialBrowser api={api} job={job} domain="vis" onClose={() => {}} onImport={save} />) })
    expect(document.querySelector('.asset-tree')?.textContent).toContain('fields.vtk')
    const leaf = Array.from(document.querySelectorAll<HTMLElement>('.ant-tree-title')).find(el => el.textContent === '切面 001')
    expect(leaf).toBeDefined()
    await act(async () => leaf!.click())
    expect(document.querySelectorAll('.card')).toHaveLength(1)
    await act(async () => document.querySelector<HTMLButtonElement>('.card')!.click())
    const button = Array.from(document.querySelectorAll('button')).find(el => el.textContent?.includes('导入并放入报告'))
    await act(async () => button!.click())
    expect(save.mock.calls[0][0]).toEqual([items[1]])
    expect(save.mock.calls[0][1]).toBe(true)
  })

  it('同一配置的图片与三维成品可直接多选，保留各自的导出身份', async () => {
    const container = document.createElement('div')
    document.body.appendChild(container)
    const root = createRoot(container)
    dispose = () => root.unmount()

    const imported: { items: unknown[]; place: boolean }[] = []
    const api = new ReportApi('p', 't', 'https://studio.test/report/frame.html')
    api.catalog = vi.fn(async (_job, source) => {
      if (source === 'visualizations') {
        return {
          state: 'ready',
          items: [
            {
              id: 'viz-1:2:png1',
              name: '速度场切片 · 图片',
              type: 'visualization',
              kind: 'phys_field',
              group: '任务共享可视化',
              revision: 2,
              format: 'png',
              source: { kind: 'visualization' as const, attempt: 'latest' as const, visualization_id: 'viz-1', revision: 2, export_id: 'png1' },
              read_state: 'ready',
            },
            {
              id: 'viz-1:2:mesh1',
              name: '速度场切片 · 三维交互',
              type: 'scene3d',
              revision: 2,
              format: 'scene3d',
              source: { kind: 'visualization' as const, attempt: 'latest' as const, visualization_id: 'viz-1', revision: 2, export_id: 'mesh1', key: 'scene3d' },
              read_state: 'ready',
            },
          ],
        }
      }
      return { state: 'disabled', items: [], reason_code: 'artifacts_disabled', reason: '作业产物接口未启用' }
    })
    const job: Job = { key: 'j1', version_id: 'v1', version_name: 'v1', revision: 1, run_id: 'run_001', display_name: '初始参数', status: 'succeeded', color: '#2a78d6' }

    await act(async () => {
      root.render(
        <MaterialBrowser
          api={api}
          job={job}
          domain="vis"
          onClose={() => {}}
          onImport={(items, place) => imported.push({ items, place })}
        />,
      )
      await Promise.resolve()
      await Promise.resolve()
    })

    expect(document.body.textContent).toContain('速度场切片')
    expect(document.body.textContent).toContain('PNG')
    expect(document.body.textContent).toContain('VTP')
    expect(document.body.textContent).not.toContain('按需渲染')
    expect(document.querySelector('.card [role="combobox"]')).toBeNull()
    const card = document.body.querySelector<HTMLElement>('.card[data-export-id="png1"]')
    const wsCard = document.body.querySelector<HTMLElement>('.card[data-export-id="mesh1"]')
    expect(card).not.toBeNull()
    expect(wsCard).not.toBeNull()
    await act(async () => {
      card!.click()
      wsCard!.click()
    })
    const importBtn = Array.from(document.body.querySelectorAll('button')).find(b => b.textContent?.includes('导入到左侧'))
    expect(importBtn).not.toBeNull()
    await act(async () => {
      importBtn!.click()
    })
    expect(imported.length).toBe(1)
    const first = imported[0].items[0] as { type: string; source: { visualization_id?: string; revision?: number; key?: string } }
    const second = imported[0].items[1] as { type: string; source: { visualization_id?: string; revision?: number; key?: string } }
    expect(first.type).toBe('visualization')
    expect(first.source.visualization_id).toBe('viz-1')
    expect(second.type).toBe('scene3d')
    expect(second.source.visualization_id).toBe('viz-1')
    expect(first.source).toMatchObject({ export_id: 'png1' })
    expect(second.source).toMatchObject({ export_id: 'mesh1' })
    expect(second.source.key).toBe('scene3d')
  })

  it('导入可视化资产在 Control 未配置 VIS 中转时给出明确提示', async () => {
    const container = document.createElement('div')
    document.body.appendChild(container)
    const root = createRoot(container)
    dispose = () => root.unmount()

    const api = new ReportApi('p', 't', 'https://studio.test/report/frame.html')
    api.catalog = vi.fn(async () => ({
      items: [],
      state: 'disabled',
      reason_code: 'vis_relay_disabled',
      reason: '控制服务尚未配置可视化服务中转地址',
    }))
    const job: Job = { key: 'j1', version_id: 'v1', version_name: 'v1', revision: 1, run_id: 'run_001', display_name: '初始参数', status: 'succeeded', color: '#2a78d6' }

    await act(async () => {
      root.render(
        <MaterialBrowser
          api={api}
          job={job}
          domain="vis"
          onClose={() => {}}
          onImport={() => {}}
        />,
      )
      await Promise.resolve()
      await Promise.resolve()
    })

    expect(document.body.textContent).toContain('控制服务尚未配置可视化服务中转地址')
  })

  it('ElementView 渲染多帧 png_sequence 快照并支持前后帧切换', async () => {
    const container = document.createElement('div')
    document.body.appendChild(container)
    const root = createRoot(container)
    dispose = () => root.unmount()

    const element: Element = {
      id: 'seq1',
      type: 'visualization',
      version: 1,
      jobs: ['j1'],
      snapshots: { j1: 'snp_seq' },
      settings: { title: '瞬态速度演化', showSource: false },
    }
    const job: Job = { key: 'j1', version_id: 'v1', version_name: 'v1', revision: 1, run_id: 'run_001', display_name: '基准', status: 'succeeded', color: '#2a78d6' }
    const snapshot = {
      id: 'snp_seq',
      kind: 'visualization',
      created_at: '2026-12-11T08:00:00Z',
      provenance: { version_id: 'v1', run_id: 'run_001', provider: 'control_vis_relay' },
      data: {
        kind: 'visualization',
        sequence: true,
        total_frames: 2,
        files: [
          { name: 'frame_0000.png', media_type: 'image/png' },
          { name: 'frame_0001.png', media_type: 'image/png' },
        ],
      },
    }

    await act(async () => {
      root.render(
        <ElementView
          element={element}
          jobs={[job]}
          source={{ load: async () => snapshot, file: (_sid, name) => `/files/${name}` }}
          editable={false}
          headings={[]}
        />,
      )
      await Promise.resolve()
      await Promise.resolve()
    })

    expect(container.textContent).toContain('第 1 / 2 帧')
    expect(container.querySelector('img')?.getAttribute('src')).toBe('/files/frame_0000.png')

    const nextBtn = Array.from(container.querySelectorAll('button')).find(b => b.textContent?.includes('下一帧'))
    expect(nextBtn).not.toBeNull()
    await act(async () => {
      nextBtn!.click()
    })
    expect(container.textContent).toContain('第 2 / 2 帧')
    expect(container.querySelector('img')?.getAttribute('src')).toBe('/files/frame_0001.png')
  })
})

describe('报告导出格式', () => {
  it('打开各个格式时明确呈现交互与编辑边界，查看说明不会生成文件或发布', async () => {
    const container = document.createElement('div')
    document.body.appendChild(container)
    const root = createRoot(container)
    dispose = () => root.unmount()
    const api = new ReportApi('project', 'task')
    vi.spyOn(api, 'publications').mockResolvedValue([])
    const generate = vi.spyOn(api, 'export')
    const publish = vi.spyOn(api, 'publish')
    for (const [format, detail] of [['html', 'WebGL'], ['pdf', '按 A4 分页'], ['zip', '不包含作业的全部原始文件'], ['docx', '按阅读顺序排版'], ['pptx', '按章节和同排内容组合幻灯片']]) {
      await act(async () => {
        root.render(<ExportPanel api={api} open initialFormat={format} canEdit document={{ schema: 1 }}
          flush={async () => ({ id: 'rpt_demo', revision: 1 })} onClose={() => {}} />)
      })
      expect(document.body.textContent).toContain(detail)
      if (format === 'pdf') expect(document.body.textContent).toContain('点击画布返回全页')
      if (format === 'docx') expect(document.body.textContent).toContain('跳转到参数表')
      if (format === 'pptx') expect(document.body.textContent).toContain('隐藏详情页')
      expect(document.body.textContent).toContain('发布当前修订为 HTML')
    }
    expect(generate).not.toHaveBeenCalled()
    expect(publish).not.toHaveBeenCalled()
  })
})
