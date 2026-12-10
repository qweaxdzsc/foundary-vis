/** 唯一元素登记；画布、列表、设置和阅读器读取同一份定义。 */
import type { ComponentType } from 'react'
import type { Element } from '../api/types'
import type { Snapshot } from '../api/client'
import type { ReaderSource } from '../reader/ElementView'
export interface ExtensionViewProps { element: Element; snapshots: Snapshot[]; source: ReaderSource; editable: boolean; onSettings?: (settings: Record<string, unknown>) => void }
export interface ExtensionSettingsProps { element: Element; onChange: (settings: Record<string, unknown>) => void }
export interface ElementDefinition { type: string; name: string; scope: 'job' | 'compare' | 'common'; group: string; w: number; h: number; minW: number; minH: number; jobMin: number; jobMax: number; source?: string; local?: boolean; exportKind?: 'text' | 'visual'; initialSettings?: Record<string, unknown>; View?: ComponentType<ExtensionViewProps>; Settings?: ComponentType<ExtensionSettingsProps> }
const definitions = new Map<string, ElementDefinition>()

/** 登记时拒绝重复身份，不依赖某个页面是否导入此模块。 */
export function defineElement(definition: ElementDefinition): ElementDefinition {
  if (definitions.has(definition.type)) throw new Error('重复的报告元素：' + definition.type)
  const value = Object.freeze({ ...definition, local: definition.local ?? (definition.scope === 'common' && !definition.type.startsWith('upload-')), exportKind: definition.exportKind ?? 'visual' })
  definitions.set(definition.type, value); return value
}

/** 单作业元素默认占半幅，工作流与正文等按阅读需求覆盖大小。 */
function job(type: string, name: string, group: string, source: string, w = 6, h = 9) { return defineElement({ type, name, group, source, scope: 'job', w, h, minW: 3, minH: 4, jobMin: 1, jobMax: 1 }) }
/** 文字与版面元素不依赖作业。 */
function common(type: string, name: string, h = 5) { return defineElement({ type, name, group: '文字与版面', scope: 'common', w: 12, h, minW: 2, minH: 2, jobMin: 0, jobMax: 0 }) }
/** 多作业元素组合固定快照，基准作业位于第一列。 */
function compare(type: string, name: string, h = 12, jobMax = 5) { return defineElement({ type, name, group: '多作业对比', scope: 'compare', w: 12, h, minW: 6, minH: 5, jobMin: 2, jobMax }) }

job('job-info', '作业信息', '概览', 'overview')
job('key-metrics', '关键指标', '概览', 'overview')
job('steps', '步骤与用时', '概览', 'overview')
job('environment', '运行环境', '概览', 'overview')
job('workflow-canvas', '工作流画布', '工作流与参数', 'overview', 12, 15)
job('parameters', '参数表', '工作流与参数', 'overview', 12, 10)
job('yaml', 'YAML原文', '工作流与参数', 'overview', 12, 10)
job('metric-curve', '指标曲线', '过程监控', 'metrics')
job('image', '图片', '可视化结果', 'artifacts')
job('table', '表格', '可视化结果', 'artifacts', 12, 10)
job('visualization', '已保存的可视化', '可视化结果', 'visualizations')
job('scene3d', '可旋转三维', '可视化结果', 'visualizations', 12, 16)
job('video', '视频', '可视化结果', 'artifacts')
compare('curve-overlay', '曲线叠加')
compare('parameter-diff', '参数差异表')
compare('workflow-diff', '工作流变更图', 16, 2)
compare('change-list', '语义变更清单', 12, 2)
compare('yaml-diff', 'YAML差异', 12, 2)
compare('metric-comparison', '结果指标对比')
common('heading', '标题', 3)
common('text', '正文', 6)
common('conclusion', '结论框', 6)
common('cover', '封面信息', 8)
common('toc', '目录', 6)
common('page-break', '分页符', 2)
common('upload-image', '上传图片', 9)
common('upload-video', '上传视频', 9)

/** 未知元素不删除，其显示由阅读器的兼容提示承担。 */
export function elementDefinition(type: string): ElementDefinition | undefined { return definitions.get(type) }
/** 返回只读登记列表，页面不能修改登记状态。 */
export function elementDefinitions(): readonly ElementDefinition[] { return [...definitions.values()] }
