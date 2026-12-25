/** 版本化同源宿主消息，任务信息不等于后端访问授权。 */
import { identity, type Job } from '../api/types'
export interface ComparisonHandoff { request_id: string; type: string; jobs: Job[]; settings: Record<string, unknown> }
export interface ReportContext { preparing?: boolean; projectId: string; taskId: string; projectName: string; taskName: string; reportId?: string; comparison?: ComparisonHandoff; theme: 'light' | 'dark'; locale: 'zh' | 'en' }
let activeLink: HostLink | null = null
/** 已握手的宿主通道用于导航、未保存状态和主动起草消息。 */
export function sendHost(type: string, payload: Record<string, unknown> = {}) { activeLink?.send(type, payload) }
/** 起草回执与任务初始化共用当前已握手通道，旧frame的回执不能命中新请求。 */
export function hostMessage(event: MessageEvent): boolean { return !!activeLink && event.source === parent && event.origin === location.origin && event.data?.protocol === 1 && event.data?.channel === activeLink.channel }
export interface HostLink { channel: string; dispose(): void; send(type: string, payload?: Record<string, unknown>): void }

/** 只接受父窗口和当前origin，消息不包含Cookie、CSRF或任意服务地址。 */
export function connectHost(onContext: (value: ReportContext) => void): HostLink {
  const origin = location.origin
  const channel = identity('message')
  /** 验证输入形状再交接，不能把其他窗口的消息当作任务导航。 */
  const listener = (event: MessageEvent) => {
    if (event.origin !== origin || event.source !== parent || event.data?.protocol !== 1 || event.data?.type !== 'report:init' || event.data?.channel !== channel) return
    const value = event.data.context
    if (!value || typeof value.projectId !== 'string' || typeof value.taskId !== 'string' || !value.projectId || !value.taskId) return
    const comparison = value.comparison
    const validComparison = comparison && typeof comparison.request_id === 'string' && comparison.request_id.length <= 128 && ['parameter-diff', 'workflow-diff', 'change-list', 'yaml-diff', 'metric-comparison', 'curve-overlay'].includes(comparison.type) && Array.isArray(comparison.jobs) && comparison.jobs.length >= 2 && comparison.jobs.length <= (['workflow-diff', 'change-list', 'yaml-diff'].includes(comparison.type) ? 2 : 5) && JSON.stringify(comparison).length < 65536
    onContext({ ...(value.preparing === true ? { preparing: true } : {}), ...(validComparison ? { comparison } : {}), projectId: value.projectId, taskId: value.taskId, projectName: String(value.projectName ?? value.projectId), taskName: String(value.taskName ?? value.taskId), ...(typeof value.reportId === 'string' ? { reportId: value.reportId } : {}), theme: value.theme === 'dark' ? 'dark' : 'light', locale: value.locale === 'en' ? 'en' : 'zh' })
  }
  window.addEventListener('message', listener)
  const link = { channel, dispose: () => { window.removeEventListener('message', listener); if (activeLink === link) activeLink = null }, send: (type: string, payload: Record<string, unknown> = {}) => { if (parent !== window) parent.postMessage({ protocol: 1, channel, type, ...payload }, origin) } }
  activeLink = link
  link.send('report:ready')
  return link
}

/** 独立开发入口只从URL读取公开项目任务身份，不包含授权信息。 */
export function directContext(): ReportContext | null {
  const params = new URL(location.href).searchParams
  const projectId = params.get('project'), taskId = params.get('task')
  if (!projectId || !taskId) return null
  return {
    projectId,
    taskId,
    projectName: params.get('projectName') || projectId,
    taskName: params.get('taskName') || taskId,
    reportId: params.get('report') ?? undefined,
    theme: params.get('theme') === 'dark' ? 'dark' : 'light',
    locale: params.get('locale') === 'en' ? 'en' : 'zh',
  }
}
