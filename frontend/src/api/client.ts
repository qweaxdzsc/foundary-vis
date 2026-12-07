/** 统一HTTP客户端；控制令牌永不进入浏览器，命令超时不盲目重放。 */
import type {Data, Command, Query, BackendSceneSpec, Snapshot, SessionState, RenderConnection, ViewMode, DirectoryPage, DataPreview, TensorSlice, Asset, ExportJob, Spec,PublicAssetList,UploadedAssetList} from './types';
/** 内置案例：网格案例进三维场景（openExample），数据类案例带 root_id/path，用数据视图接口读取。 */
/** resources/formats.json 的一个大类：界面顺序、名称、图标、打开视图与后缀都以它为准。 */
export interface FormatCategory {id:string;label:string;icon:string;view:'mesh'|'tensor'|'table'|'chart'|'text';opens:string;suffixes:string[]}
export interface ExampleItem {id:string;name:string;category:'mesh'|'tensor'|'table'|'chart'|'text';category_label:string;view:'mesh'|'tensor'|'table'|'chart'|'text';format:string;size:number;root_id?:string;path?:string}
export type Transport = (url:string, init?:RequestInit)=>Promise<Response>;
export interface ClientOptions {baseUrl:string;contextId?:string;transport?:Transport}
/** 保留服务端状态与错误身份，界面可区分冲突、无权限和计算错误。 */
export class VisError extends Error {constructor(message:string,public status:number,public code?:string,public requestId?:string){super(message);this.name='VisError';}}
/** 登录与授权类错误代码换成用户能看懂的中文；原代码仍保留在 VisError.code 供排查。 */
const AUTH_MESSAGES:Record<string,string|((status:number)=>string)>={
 vis_control_access_denied:status=>status===401?'你的账号已在其他地方登录或登录已过期，请刷新后重新登录':'你没有这个项目或任务的访问权限',
 vis_login_required:'登录已失效，请刷新后重新登录',
 vis_csrf_required:'登录已失效，请刷新后重新登录',
 vis_context_expired_or_revoked:'可视化授权已过期，请刷新页面',
 vis_control_scope_mismatch:'项目或任务与当前页面不一致，请刷新页面',
 vis_control_unavailable:'暂时连不上账号服务，请稍后重试',
 vis_control_invalid_response:'账号服务返回异常，请稍后重试',
 vis_control_not_configured:'可视化服务未配置账号校验，请联系管理员',
};
export function authMessage(code:string,status:number):string|undefined{const value=AUTH_MESSAGES[code];return typeof value==='function'?value(status):value;}
/** 建立可被宿主替换传输的客户端，所有URL均相对明确服务根。 */
export function createVisClient(options:ClientOptions){
 const base=options.baseUrl.replace(/\/$/,''); let contextId=options.contextId||''; const transport=options.transport||globalThis.fetch.bind(globalThis);const renderRequests=new Set<Promise<unknown>>();
 /** 解析相对地址，保留网关部署路径前缀。 */
 function url(path:string){return `${base}${path.startsWith('/')?'':'/'}${path}`;}
 /** 发出一次请求，失败携带实际服务端错误；不自动重试有副作用动作。 */
 async function request<T>(path:string,init:RequestInit={}):Promise<T>{const headers=new Headers(init.headers);if(contextId)headers.set('X-VIS-Context',encodeURIComponent(contextId));const response=await transport(url(path),{credentials:'same-origin',...init,headers});if(!response.ok){let body:any;try{body=await response.json();}catch{body={detail:response.statusText};}const detail=body.error||body.detail||body;const raw=typeof detail==='string'?detail:detail.message||JSON.stringify(detail),code=typeof detail==='string'?detail:detail.code;throw new VisError(authMessage(code??'',response.status)??raw,response.status,code,detail.request_id??body.request_id);}return response.status===204?undefined as T:await response.json();}
 /** JSON写入统一编码，供命令、查询及现有资源接口使用。 */
 function post<T>(path:string,body:Data,signal?:AbortSignal){return request<T>(path,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body),signal});}
 /** 将会话路径与上下文绑定，避免调用方手工遗漏授权。 */
 function sessionPath(id:string,suffix=''){return `/api/phys/sessions/${encodeURIComponent(id)}${suffix}`;}
 /** 相机帧与渲染握手统一登记；工具栏命令先等在途帧，避免跨HTTP/WS晚包覆盖新方向。 */
 const api={url,request,post,trackRendering<T>(task:Promise<T>){renderRequests.add(task);void task.finally(()=>renderRequests.delete(task)).catch(()=>{});return task;},async settleRendering(){await Promise.allSettled([...renderRequests]);},get contextId(){return contextId;},setContextId(value:string){contextId=value;},
  async initialize(){if(!contextId){contextId=(await request<{context_id:string}>('/api/bootstrap')).context_id;}await request(`/api/contexts/${encodeURIComponent(contextId)}`);return contextId;},
  context:()=>request<Data>(`/api/contexts/${encodeURIComponent(contextId)}`),
  capabilities:()=>request<Data>(`/api/capabilities?context_id=${encodeURIComponent(contextId)}`),
  createSession:(mode:ViewMode='local',spec?:Spec)=>post<SessionState & {session_id:string;secret:string}>('/api/phys/sessions',{context_id:contextId,renderer:mode,...(spec?{spec}:{})}),
  state:(id:string,signal?:AbortSignal)=>request<SessionState>(`${sessionPath(id)}?context_id=${encodeURIComponent(contextId)}`,{signal}),
  heartbeat:(id:string)=>post(sessionPath(id,'/heartbeat'),{context_id:contextId}),
  close:(id:string)=>request(`${sessionPath(id)}?context_id=${encodeURIComponent(contextId)}`,{method:'DELETE',keepalive:true}),
  command:(id:string,command:Command,revision?:number,requestId:string=crypto.randomUUID())=>post<SessionState & {result:any}>(sessionPath(id,'/commands'),{context_id:contextId,protocol_version:2,request_id:requestId,...(revision===undefined?{}:{expected_scene_revision:revision}),command}),
  query:<T=Data>(id:string,query:Query,signal?:AbortSignal)=>post<T>(sessionPath(id,'/queries'),{context_id:contextId,query},signal),
  connectRender:(id:string,view:number,mode:ViewMode)=>{const request=post<RenderConnection>(sessionPath(id,'/render-connections'),{context_id:contextId,view_id:view,mode});renderRequests.add(request);void request.finally(()=>renderRequests.delete(request)).catch(()=>{});return request;},
  files:(rootId='',directory='',offset=0,signal?:AbortSignal)=>request<DirectoryPage>(`/api/server-files?${new URLSearchParams({context_id:contextId,root_id:rootId,directory,offset:String(offset)})}`,{signal}),
  locateFile:(location:string,signal?:AbortSignal)=>request<{root_id:string;directory:string;selection:{root_id:string;path:string}|null}>(`/api/server-files/locate?${new URLSearchParams({context_id:contextId,location})}`,{signal}),
  filePreview:(item:{root_id:string;path:string;member?:string;offset?:number;limit?:number},signal?:AbortSignal)=>request<DataPreview>(`/api/server-files/preview?${new URLSearchParams({context_id:contextId,root_id:item.root_id,path:item.path,member:item.member||'',offset:String(item.offset||0),limit:String(item.limit||200)})}`,{signal}),
  tensorSlice:(item:{root_id:string;path:string;member?:string;x?:number;y?:number;index?:number[];facet?:number|null},signal?:AbortSignal)=>{const query=new URLSearchParams({context_id:contextId,root_id:item.root_id,path:item.path,member:item.member||'',index:(item.index||[]).join(',')});if(item.x!==undefined)query.set('x',String(item.x));if(item.y!==undefined)query.set('y',String(item.y));if(item.facet!==undefined&&item.facet!==null)query.set('facet',String(item.facet));return request<TensorSlice>(`/api/server-files/tensor?${query}`,{signal});},
  openServerFile:(id:string,item:{root_id:string;path:string;block?:number})=>post<Snapshot>(sessionPath(id,'/files'),{context_id:contextId,...item}),
  upload:(files:File[],signal?:AbortSignal)=>{const body=new FormData();files.forEach(file=>body.append('files',file));return request<UploadedAssetList>('/api/artifacts',{method:'POST',body,signal});},
  artifacts:()=>request<PublicAssetList>('/api/artifacts'),
  appendAsset:(id:string,asset_id:string,member?:string)=>post<Snapshot>(sessionPath(id,'/sources'),{context_id:contextId,asset_id,...(member?{member}:{})}),
  examples:()=>request<{items:ExampleItem[]}>(`/api/examples?context_id=${encodeURIComponent(contextId)}`),
  formats:()=>request<{categories:FormatCategory[];limits?:{max_session_assets:number;auto_open_windows:number}}>('/api/formats'),
  openExample:(id:string,example_id:string)=>post<Snapshot>(sessionPath(id,'/examples'),{context_id:contextId,example_id}),
  assets:()=>request<{items:Asset[]}>(`/api/visualizations?context_id=${encodeURIComponent(contextId)}`),
  asset:(id:string,revision?:number)=>request<Asset>(`/api/visualizations/${encodeURIComponent(id)}?context_id=${encodeURIComponent(contextId)}${revision===undefined?'':`&revision=${revision}`}`),
  save:(name:string,spec:Spec,existing?:Asset,requestId:string=crypto.randomUUID())=>post<Asset>('/api/visualizations',{context_id:contextId,name,spec,request_id:requestId,...(existing?{visualization_id:existing.visualization_id,expected_revision:existing.revision}:{})}),
  export:(asset:Asset,options:Data)=>post<ExportJob>(`/api/visualizations/${asset.visualization_id}/exports`,{context_id:contextId,revision:asset.revision,options}),
  exportState:(assetId:string,id:string,signal?:AbortSignal)=>request<ExportJob>(`/api/visualizations/${assetId}/exports/${id}?context_id=${encodeURIComponent(contextId)}`,{signal}),
  cancelExport:(assetId:string,id:string)=>post<ExportJob>(`/api/visualizations/${assetId}/exports/${id}/cancel`,{context_id:contextId}),
  downloadUrl:(job:ExportJob,name:string)=>url(`/api/visualizations/${job.visualization_id}/exports/${job.export_id}/files/${encodeURIComponent(name)}?context_id=${encodeURIComponent(contextId)}`),
  recording:(asset:Asset,blob:Blob)=>request<ExportJob>(`/api/visualizations/${asset.visualization_id}/recordings?context_id=${encodeURIComponent(contextId)}&revision=${asset.revision}`,{method:'POST',headers:{'Content-Type':'video/webm'},body:blob}),
  eventsUrl:(id:string)=>{const value=new URL(url(`${sessionPath(id)}/events?context_id=${encodeURIComponent(contextId)}`),globalThis.location?.href||'http://localhost');value.protocol=value.protocol==='https:'?'wss:':'ws:';return value.href;},
 };
 return api;
}
export type VisClient=ReturnType<typeof createVisClient>;
