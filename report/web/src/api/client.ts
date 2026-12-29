/** 同源报告API客户端，不从宿主消息接收凭据或上游URL。 */
import type { Document, Job, ReportPage, ReportRecord, SourceRef } from './types'

export class ApiError extends Error {
  /** 业务错误保留安全错误码和修订信息，禁止直接展示HTML响应。 */
  constructor(public code: string, message: string, public status: number, public details: Record<string, unknown> = {}) { super(message) }
}

export interface CatalogItem {
  id: string; name: string; type: string; group?: string; source: SourceRef; read_state: string
  reason?: string; unit?: string | null; last_value?: number | null; step?: number; steps?: number[]; points_count?: number; thumbnail?: string
  kind?: string; revision?: number; format?: string; tree?: string[]; parent?: string | null
}
export interface Catalog { items: CatalogItem[]; state: string; truncated?: boolean; reason?: string; reason_code?: string }
export interface JobDirectory { versions: { version_id: string; name: string; description?: string; revision: number; jobs: { id: string; status: string; revision: number; created_at: string; submitted_at?: string; duration_seconds?: number | null }[]; truncated: boolean }[]; truncated: boolean; reason?: string }
export interface Operation { id: string; status: 'queued' | 'running' | 'needs_login' | 'succeeded' | 'failed' | 'canceled' | 'interrupted'; snapshot_id: string | null; progress: Record<string, number>; error_code: string | null }
export interface Snapshot { id: string; kind: string; created_at: string; provenance: Record<string, unknown>; data: Record<string, unknown> }

/** 固定当前任务范围，API地址相对于frame入口计算以保留Studio代理前缀。 */
export class ReportApi {
  readonly base: URL
  /** 不把浏览器可控数据拼成Control或VIS地址。 */
  constructor(project: string, task: string, frameUrl = location.href) {
    this.base = new URL(`api/projects/${encodeURIComponent(project)}/tasks/${encodeURIComponent(task)}/`, new URL('./', frameUrl))
  }

  /** 刷新预览和确认均经同一组报告工具，错误按业务类型还原。 */
  async refreshTool<T>(id: string, tool: 'query' | 'apply', args: object, signal?: AbortSignal): Promise<T> {
    const reply = await this.request<{error?: {message:string};result?: {isError:boolean;content:{text:string}[]}}>(
      'reports/'+encodeURIComponent(id)+'/mcp','POST',
      {jsonrpc:'2.0',id:1,method:'tools/call',params:{name:'report.'+tool,arguments:args}},signal)
    if (!reply.result) throw Error(reply.error?.message || '无法获取刷新结果')
    const result = JSON.parse(reply.result.content[0].text)
    if (reply.result.isError) throw new ApiError(result.code,result.message,result.code==='revision_conflict'?409:400,result.details)
    return result
  }

  /** 每次读取当前CSRF Cookie；登录续期后不复用旧值。 */
  async request<T>(path: string, method = 'GET', body?: unknown, signal?: AbortSignal): Promise<T> {
    const csrf = document.cookie.split(';').map(part => part.trim()).find(part => part.startsWith('foundry_control_csrf_token='))?.slice('foundry_control_csrf_token='.length)
    const response = await fetch(new URL(path, this.base), { method, credentials: 'same-origin', signal, headers: { ...(csrf ? { 'x-csrf-token': decodeURIComponent(csrf) } : {}), ...(body === undefined ? {} : { 'content-type': 'application/json' }) }, ...(body === undefined ? {} : { body: JSON.stringify(body) }) })
    const value = await response.json().catch(() => null)
    if (!response.ok) throw new ApiError(value?.code ?? 'request_failed', value?.message ?? '请求失败，请稍后重试', response.status, value?.details ?? {})
    return value as T
  }

  /** 固定报告修订后异步生成本地文件。 */
  export(reportId: string, revision: number, format: string, requestId: string, publication?: string): Promise<ExportOperation> { return this.request(`reports/${reportId}/exports`, 'POST', { expected_revision: revision, format, request_id: requestId, ...(publication ? { publication } : {}) }) }
  /** 只有成功状态才展示下载。 */
  exportStatus(reportId: string, id: string): Promise<ExportOperation> { return this.request(`reports/${reportId}/exports/${id}`) }
  /** 下载走同源Cookie权限，不在URL携带凭据。 */
  downloadUrl(reportId: string, id: string): string { return new URL(`reports/${reportId}/exports/${id}/file`, this.base).href }
  /** 当前任务成员可以阅读发布历史。 */
  publications(reportId: string): Promise<Publication[]> { return this.request(`reports/${reportId}/publications`) }
  /** 发布需要编辑权限，并冻结当前修订及展示资源。 */
  publish(reportId: string, revision: number, requestId: string): Promise<Publication> { return this.request(`reports/${reportId}/publications`, 'POST', { expected_revision: revision, request_id: requestId }) }
  /** 历史HTML使用附件下载，内容不随新构建变化。 */
  publicationUrl(reportId: string, id: string): string { return new URL(`reports/${reportId}/publications/${id}/file`, this.base).href }
  /** 历史阅读页经后端权限和独立CSP沙箱隔离，不载入当前编辑器。 */
  publicationViewUrl(reportId: string, id: string): string { return new URL(`reports/${reportId}/publications/${id}/view`, this.base).href }

  /** 原始媒体上传，内容由后端探测，不能上传主动HTML。 */
  async upload(reportId: string, file: File, kind: 'image' | 'video'): Promise<{ snapshot_id: string }> {
    const csrf = document.cookie.split(';').map(value => value.trim()).find(value => value.startsWith('foundry_control_csrf_token='))?.split('=').slice(1).join('=')
    const response = await fetch(new URL(`reports/${reportId}/uploads?kind=${kind}`, this.base), { method: 'POST', credentials: 'same-origin', headers: { 'content-type': 'application/octet-stream', ...(csrf ? { 'x-csrf-token': decodeURIComponent(csrf) } : {}) }, body: file })
    const result = await response.json()
    if (!response.ok) throw new ApiError(result.code, result.message, response.status)
    return result
  }
  /** 查询列表，数组筛选按重复参数发送。 */
  list(query: Record<string, string | string[] | number | boolean>, signal?: AbortSignal): Promise<ReportPage> {
    const params = new URLSearchParams()
    for (const [key, value] of Object.entries(query)) for (const item of Array.isArray(value) ? value : [value]) if (String(item) !== '') params.append(key, String(item))
    return this.request(`reports?${params}`, 'GET', undefined, signal)
  }
  /** 读取报告详情和当前服务器权限。 */
  read(id: string, signal?: AbortSignal): Promise<ReportRecord> { return this.request(`reports/${encodeURIComponent(id)}`, 'GET', undefined, signal) }
  /** 服务器提供任务能力及跨页筛选候选。 */
  context(signal?: AbortSignal): Promise<{ capabilities: { edit: boolean; export: boolean }; versions: string[]; updaters: string[] }> { return this.request('context', 'GET', undefined, signal) }
  /** 首次修改时创建；重试须复用原请求身份和原始内容。 */
  create(name: string, document: Document, requestId: string): Promise<ReportRecord> { return this.request('reports', 'POST', { name, document, request_id: requestId }) }
  /** 保存时携带预期修订，冲突不会强制覆盖。 */
  save(id: string, revision: number, name: string, document: Document, requestId: string): Promise<ReportRecord> { return this.request(`reports/${encodeURIComponent(id)}/draft`, 'PUT', { expected_revision: revision, name, document, request_id: requestId }) }
  /** 生命周期动作共用明确请求身份与修订。 */
  command(id: string, action: 'duplicate' | 'restore' | 'delete' | 'rename', revision: number, requestId: string, name?: string): Promise<ReportRecord> {
    return this.request(`reports/${encodeURIComponent(id)}${action === 'delete' || action === 'rename' ? '' : '/' + action}`, action === 'delete' ? 'DELETE' : action === 'rename' ? 'PATCH' : 'POST', { request_id: requestId, ...(action === 'duplicate' ? {} : { expected_revision: revision }), ...(name === undefined ? {} : { name }) })
  }
  /** 加载真实版本作业，不依赖监控是否开启。 */
  jobs(signal?: AbortSignal): Promise<JobDirectory> { return this.request('jobs', 'GET', undefined, signal) }
  /** 独立读取一个来源，不等待其他来源。 */
  catalog(job: Job, source: string, signal?: AbortSignal, refresh = false): Promise<Catalog> { return this.request(`jobs/${encodeURIComponent(job.run_id!)}/catalog?${new URLSearchParams({ version_id: job.version_id, source, ...(refresh ? { refresh: 'true' } : {}) })}`, 'GET', undefined, signal) }
  /** 请求抽样或缩略图，不能作为完整快照使用。 */
  preview(job: Job, source: SourceRef, signal?: AbortSignal): Promise<unknown> { return this.request('preview', 'POST', { job, source }, signal) }
  /** 申请完整固化操作，只发送逻辑来源。 */
  snapshot(reportId: string, job: Job, kind: string, sources: SourceRef[], requestId: string): Promise<Operation> { return this.request(`reports/${encodeURIComponent(reportId)}/snapshots`, 'POST', { request_id: requestId, kind, job, sources }) }
  /** 查询操作进度。 */
  operation(reportId: string, operationId: string): Promise<Operation> { return this.request(`reports/${encodeURIComponent(reportId)}/operations/${encodeURIComponent(operationId)}`) }
  /** 登录后续取或用户明确取消。 */
  operationAction(reportId: string, operationId: string, action: 'resume' | 'cancel'): Promise<Operation> { return this.request(`reports/${encodeURIComponent(reportId)}/operations/${encodeURIComponent(operationId)}/${action}`, 'POST') }
  /** 读取报告引用的固化数据，不访问上游服务。 */
  snapshotData(reportId: string, snapshotId: string, signal?: AbortSignal): Promise<Snapshot> { return this.request(`reports/${encodeURIComponent(reportId)}/snapshots/${encodeURIComponent(snapshotId)}`, 'GET', undefined, signal) }
  /** 媒体仅使用快照成功清单内文件名，保持同源权限。 */
  fileUrl(reportId: string, snapshotId: string, name: string): string { return new URL(`reports/${encodeURIComponent(reportId)}/snapshots/${encodeURIComponent(snapshotId)}/files/${encodeURIComponent(name)}`, this.base).href }
}

export interface ExportOperation { id: string; revision: number; format: string; status: string; error_code?: string }
export interface Publication { id: string; number: number; revision: number; created_at: string }
