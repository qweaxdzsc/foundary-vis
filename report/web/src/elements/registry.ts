/** 唯一元素登记；画布、列表、设置和阅读器读取同一份定义。 */
import type { ComponentType } from 'react'
import type { Element } from '../api/types'
import type { Snapshot } from '../api/client'
import type { ReaderSource } from '../reader/ElementView'

export interface ExtensionViewProps { element: Element; snapshots: Snapshot[]; source: ReaderSource; editable: boolean; onSettings?: (settings: Record<string, unknown>) => void }
export interface ExtensionSettingsProps { element: Element; onChange: (settings: Record<string, unknown>) => void }
export interface ElementDefinition {
  type: string
  name: string
  scope: 'job' | 'compare' | 'common'
  group: string
  w: number
  h: number
  minW: number
  minH: number
  jobMin: number
  jobMax: number
  source?: string
  fromLabel?: string
  local?: boolean
  exportKind?: 'text' | 'visual'
  initialSettings?: Record<string, unknown>
  View?: ComponentType<ExtensionViewProps>
  Settings?: ComponentType<ExtensionSettingsProps>
}

const definitions = new Map<string, ElementDefinition>()

/** 登记时拒绝重复身份，不依赖某个页面是否导入此模块。 */
export function defineElement(definition: ElementDefinition): ElementDefinition {
  if (definitions.has(definition.type)) throw new Error('重复的报告元素：' + definition.type)
  const value = Object.freeze({
    ...definition,
    local: definition.local ?? (definition.scope === 'common' && !definition.type.startsWith('upload-')),
    exportKind: definition.exportKind ?? 'visual',
  })
  definitions.set(definition.type, value)
  return value
}

/** 单作业元素：按设计方案设定分组、来源与默认网格尺寸。 */
function job(type: string, name: string, group: string, source: string, w = 6, h = 9, fromLabel = 'Control', minH = 3) {
  return defineElement({ type, name, group, source, fromLabel, scope: 'job', w, h, minW: 3, minH, jobMin: 1, jobMax: 1 })
}
/** 多作业对比元素：按工作流变更、参数、指标三组呈现。 */
function compare(type: string, name: string, group: string, h = 8, jobMax = 5, w = 12, fromLabel = '版本管理') {
  return defineElement({ type, name, group, fromLabel, scope: 'compare', w, h, minW: 4, minH: 4, jobMin: 2, jobMax })
}
/** 文字与版面元素：按文字、版面、本地文件三组呈现。 */
function common(type: string, name: string, group: string, h = 4, w = 12, fromLabel = '用户') {
  return defineElement({ type, name, group, fromLabel, scope: 'common', w, h, minW: 2, minH: 2, jobMin: 0, jobMax: 0 })
}

// 所有原生 ECharts 预设共用一个科学元素，绑定方式决定快照类型。
defineElement({type:'echarts',name:'数据图表',scope:'job',group:'图表',source:'overview',w:6,h:10,minW:4,minH:7,jobMin:1,jobMax:5})
// 单个作业 · 概览
job('job-info', '作业信息', '概览', 'overview', 12, 3, 'Control', 2)
job('key-metrics', '关键指标', '概览', 'overview', 12, 3, 'MLflow', 2)
job('steps', '步骤与用时', '概览', 'overview', 6, 9, 'Control', 4)
job('environment', '运行环境', '概览', 'overview', 6, 6, 'Control', 3)
// 单个作业 · 工作流与参数
job('workflow-canvas', '工作流画布', '工作流与参数', 'overview', 12, 14, '编译时的画布', 6)
job('parameters', '参数表', '工作流与参数', 'overview', 6, 9, 'workflow.yaml', 4)
job('yaml', 'YAML 原文', '工作流与参数', 'overview', 6, 9, 'workflow.yaml', 4)
// 单个作业 · 过程监控与可视化结果（从选择器导入）
job('metric-curve', '指标曲线', '过程监控', 'metrics', 6, 9, 'MLflow', 5)
job('image', '图片', '可视化结果', 'artifacts', 6, 8, '作业产物', 4)
job('table', '表格', '可视化结果', 'artifacts', 12, 9, '作业产物', 4)
job('visualization', '可视化结果', '可视化结果', 'visualizations', 6, 9, 'VIS', 4)
job('scene3d', '三维结果', '可视化结果', 'visualizations', 6, 10, 'VIS', 5)
job('video', '视频', '可视化结果', 'artifacts', 6, 9, '作业产物', 4)

// 多作业对比 · 工作流变更 / 参数 / 指标
compare('workflow-diff', '变更图', '工作流变更', 8, 2, 12, '版本管理')
compare('change-list', '变更清单', '工作流变更', 7, 2, 6, '版本管理')
compare('yaml-diff', 'YAML 差异', '工作流变更', 10, 2, 12, '版本管理')
compare('parameter-diff', '参数差异表', '参数', 7, 5, 12, '版本管理')
compare('curve-overlay', '叠加曲线', '指标', 10, 5, 6, 'MLflow')
compare('metric-comparison', '指标对比表', '指标', 10, 5, 6, 'MLflow')

// 文字与版面 · 文字 / 版面 / 本地文件
common('heading', '标题', '文字', 2, 12)
common('text', '正文', '文字', 4, 6)
common('conclusion', '结论框', '文字', 3, 12)
common('cover', '封面信息', '版面', 4, 12)
common('toc', '目录', '版面', 5, 12)
common('page-break', '分页符', '版面', 2, 12)
common('upload-image', '上传图片', '本地文件', 8, 6)
common('upload-video', '上传视频', '本地文件', 8, 6)

/** 未知元素不删除，其显示由阅读器的兼容提示承担。 */
export function elementDefinition(type: string): ElementDefinition | undefined { return definitions.get(type) }
/** 返回只读登记列表，页面不能修改登记状态。 */
export function elementDefinitions(): readonly ElementDefinition[] { return [...definitions.values()] }
