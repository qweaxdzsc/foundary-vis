/** 版本化同源宿主消息，任务信息不等于后端访问授权。 */
import { identity } from '../api/types'
export interface ReportContext { projectId: string; taskId: string; projectName: string; taskName: string; reportId?: string; theme: 'light' | 'dark'; locale: 'zh' | 'en' }
export interface HostLink { dispose(): void; send(type: string, payload?: Record<string, unknown>): void }

/** 只接受父窗口和当前origin，消息不包含Cookie、CSRF或任意服务地址。 */
export function connectHost(onContext: (value: ReportContext) => void): HostLink {
  const origin = location.origin
  const channel = identity('message')
  /** 验证输入形状再交接，不能把其他窗口的消息当作任务导航。 */
  const listener = (event: MessageEvent) => {
    if (event.origin !== origin || event.source !== parent || event.data?.protocol !== 1 || event.data?.type !== 'report:init' || event.data?.channel !== channel) return
    const value = event.data.context
    if (!value || typeof value.projectId !== 'string' || typeof value.taskId !== 'string' || !value.projectId || !value.taskId) return
    onContext({ projectId: value.projectId, taskId: value.taskId, projectName: String(value.projectName ?? value.projectId), taskName: String(value.taskName ?? value.taskId), ...(typeof value.reportId === 'string' ? { reportId: value.reportId } : {}), theme: value.theme === 'dark' ? 'dark' : 'light', locale: value.locale === 'en' ? 'en' : 'zh' })
  }
  window.addEventListener('message', listener)
  const link = { dispose: () => window.removeEventListener('message', listener), send: (type: string, payload: Record<string, unknown> = {}) => { if (parent !== window) parent.postMessage({ protocol: 1, channel, type, ...payload }, origin) } }
  link.send('report:ready')
  return link
}

/** 独立开发入口只从URL读取公开项目任务身份，不包含授权信息。 */
export function directContext(): ReportContext | null {
  const params = new URL(location.href).searchParams
  const projectId = params.get('project'), taskId = params.get('task')
  if (!projectId || !taskId) return null
  return { projectId, taskId, projectName: projectId, taskName: taskId, reportId: params.get('report') ?? undefined, theme: 'light', locale: 'zh' }
}
