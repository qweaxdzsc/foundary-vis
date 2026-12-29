/** 统一HTTP客户端；控制令牌永不进入浏览器，命令超时不盲目重放。 */
import type {Data, Command, Query, BackendSceneSpec, Snapshot, SessionState, RenderConnection, ViewMode, DirectoryPage, DataPreview, TensorSlice, MediaMeta, Asset, ExportJob, Spec, PublicAssetList, UploadedAssetList, ActiveSessionList, SessionRenderRequest, WorkspaceUiState, WorkspaceLockSnapshot, TaskWorkspaceInfo, WorkspaceLockResponse, WorkspaceSaveResponse, WorkspaceReleaseResponse, WorkspaceRestoreResponse, CreateSessionOptions} from './types';
/** 内置案例：网格案例进三维场景（openExample），数据类与媒体类案例带 root_id/path，用对应视口接口读取。 */
/** resources/formats.json 的一个大类：界面顺序、名称、图标、打开视图与后缀都以它为准。 */
export interface FormatCategory {id:string;label:string;icon:string;view:'mesh'|'tensor'|'table'|'chart'|'text'|'image'|'video';opens:string;suffixes:string[]}
export interface ExampleItem {id:string;name:string;category:string;category_label:string;view:'mesh'|'tensor'|'table'|'chart'|'text'|'image'|'video';format:string;size:number;time_steps?:number;root_id?:string;path?:string}
export interface UploadProgress {loaded:number;total:number;percent:number;phase:'uploading'|'processing'}
export interface UploadTransportInit {body:FormData;headers:Record<string,string>;signal?:AbortSignal;onProgress?:(progress:UploadProgress)=>void}
export type UploadTransport = (url:string, init:UploadTransportInit)=>Promise<Response>;
export type Transport = (url:string, init?:RequestInit)=>Promise<Response>;
export interface ClientOptions {baseUrl:string;contextId?:string;transport?:Transport;uploadTransport?:UploadTransport}
/** 使用 XMLHttpRequest 发送 multipart 表单上传，提供真实字节级进度、服务端校验阶段切换与 AbortSignal 取消能力。 */
export function xhrFormUpload(targetUrl:string,init:UploadTransportInit):Promise<Response>{
 if(init.signal?.aborted)return Promise.reject(new DOMException('上传已取消','AbortError'));
 return new Promise<Response>((resolve,reject)=>{
  const xhr=new XMLHttpRequest();
  let lastTotal=0;
  xhr.open('POST',targetUrl);
  xhr.withCredentials=true;
  for(const [name,value] of Object.entries(init.headers))xhr.setRequestHeader(name,value);
  if(xhr.upload){
   xhr.upload.onprogress=event=>{
    if(event.lengthComputable&&event.total>0){
     lastTotal=event.total;
     const percent=Math.min(99,Math.round((event.loaded/event.total)*100));
     init.onProgress?.({loaded:event.loaded,total:event.total,percent,phase:event.loaded>=event.total?'processing':'uploading'});
    }
   };
   xhr.upload.onload=()=>{
    init.onProgress?.({loaded:lastTotal,total:lastTotal,percent:99,phase:'processing'});
   };
  }
  const onAbort=()=>xhr.abort();
  const cleanup=()=>init.signal?.removeEventListener('abort',onAbort);
  init.signal?.addEventListener('abort',onAbort,{once:true});
  xhr.onload=()=>{
   cleanup();
   if(!xhr.status){reject(new VisError('网络错误，上传失败',0));return;}
   const contentType=typeof xhr.getResponseHeader==='function'?xhr.getResponseHeader('content-type'):null;
   const headers=contentType?{'Content-Type':contentType}:undefined;
   const emptyBody=xhr.status===204||xhr.status===205||xhr.status===304;
   resolve(new Response(emptyBody?null:xhr.responseText,{status:xhr.status,statusText:xhr.statusText,headers}));
  };
  xhr.onerror=()=>{cleanup();reject(new VisError('网络错误，上传失败',0));};
  xhr.onabort=()=>{cleanup();reject(new DOMException('上传已取消','AbortError'));};
  xhr.send(init.body);
 });
}
/** 保留服务端状态与错误身份，界面可区分冲突、单人锁 423、无权限和计算错误。 */
export class VisError extends Error {constructor(message:string,public status:number,public code?:string,public requestId?:string,public lock?:WorkspaceLockSnapshot){super(message);this.name='VisError';}}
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
 vis_write_forbidden:'当前任务为只读权限，无法上传文件或保存配置',
 upload_not_authorized:'无权访问该已上传文件',
 source_member_outside_root_or_missing:'复合文件缺少关联子块或引用路径越界',
};
export function authMessage(code:string,status:number):string|undefined{const value=AUTH_MESSAGES[code];return typeof value==='function'?value(status):value;}
/** 建立可被宿主替换传输的客户端，所有URL均相对明确服务根。 */
export function createVisClient(options:ClientOptions){
 const base=options.baseUrl.replace(/\/$/,''); let contextId=options.contextId||''; const transport=options.transport||globalThis.fetch.bind(globalThis);const renderRequests=new Set<Promise<unknown>>();
 /** 解析相对地址，保留网关部署路径前缀。 */
 function url(path:string){return `${base}${path.startsWith('/')?'':'/'}${path}`;}
 /** 解析HTTP响应，失败携带实际服务端错误、锁快照与可读中文授权提示。 */
 async function parseResponse<T>(response:Response):Promise<T>{if(!response.ok){let body:any;try{body=await response.json();}catch{body={detail:response.statusText};}const detail=body.error||body.detail||body;const raw=typeof detail==='string'?detail:detail.message||JSON.stringify(detail),code=typeof detail==='string'?detail:detail.code;const lock=(body.lock??detail.lock) as WorkspaceLockSnapshot|undefined;throw new VisError(authMessage(code??'',response.status)??raw,response.status,code,detail.request_id??body.request_id,lock);}return response.status===204?undefined as T:await response.json();}
 /** 发出一次请求，失败携带实际服务端错误；不自动重试有副作用动作。 */
 async function request<T>(path:string,init:RequestInit={}):Promise<T>{const headers=new Headers(init.headers);if(contextId)headers.set('X-VIS-Context',encodeURIComponent(contextId));const response=await transport(url(path),{credentials:'same-origin',...init,headers});return parseResponse<T>(response);}
 /** JSON写入统一编码，供命令、查询及现有资源接口使用。 */
 function post<T>(path:string,body:Data,signal?:AbortSignal){return request<T>(path,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body),signal});}
 /** 将会话路径与上下文绑定，避免调用方手工遗漏授权。 */
 function sessionPath(id:string,suffix=''){return `/api/phys/sessions/${encodeURIComponent(id)}${suffix}`;}
 /** 相机帧与渲染握手统一登记；工具栏命令先等在途帧，避免跨HTTP/WS晚包覆盖新方向。 */
 const api={url,request,post,trackRendering<T>(task:Promise<T>){renderRequests.add(task);void task.finally(()=>renderRequests.delete(task)).catch(()=>{});return task;},async settleRendering(){await Promise.allSettled([...renderRequests]);},get contextId(){return contextId;},setContextId(value:string){contextId=value;},
  async initialize(){if(!contextId){contextId=(await request<{context_id:string}>('/api/bootstrap')).context_id;}await request(`/api/contexts/${encodeURIComponent(contextId)}`);return contextId;},
  context:()=>request<Data>(`/api/contexts/${encodeURIComponent(contextId)}`),
  capabilities:()=>request<Data>(`/api/capabilities?context_id=${encodeURIComponent(contextId)}`),
  createSession:(mode:ViewMode='local',spec?:Spec,options?:CreateSessionOptions)=>post<Pick<SessionState,'snapshot'> & {initial_state?:Omit<SessionState,'snapshot'|'workspace_revision'|'restore_warnings'|'lock'>;session_id:string;secret:string;workspace_revision?:number;restore_warnings?:string[];lock?:WorkspaceLockSnapshot}>('/api/phys/sessions',{context_id:contextId,renderer:mode,...(options?.warmup?{warmup:true}:{}),...(spec?{spec}:{}),...(options?.restoreTaskWorkspace===undefined?{}:{restore_task_workspace:options.restoreTaskWorkspace}),...(options?.workspaceRevision===undefined?{}:{workspace_revision:options.workspaceRevision}),...(options?.clientSource===undefined?{}:{client_source:options.clientSource})}),
  listSessions:()=>request<ActiveSessionList>(`/api/phys/sessions?context_id=${encodeURIComponent(contextId)}`),
  state:(id:string,signal?:AbortSignal)=>request<SessionState>(`${sessionPath(id)}?context_id=${encodeURIComponent(contextId)}`,{signal}),
  heartbeat:(id:string,fencingToken?:number)=>post<{status:string;session_id?:string;workspace_revision?:number;idle_released?:boolean;lock?:WorkspaceLockSnapshot}>(sessionPath(id,'/heartbeat'),{context_id:contextId,...(fencingToken===undefined?{}:{fencing_token:fencingToken})}),
  close:(id:string)=>request(`${sessionPath(id)}?context_id=${encodeURIComponent(contextId)}`,{method:'DELETE',keepalive:true}),
  command:(id:string,command:Command,revision?:number,requestId:string=crypto.randomUUID(),fencingToken?:number)=>post<SessionState & {result:any;workspace_revision?:number;fencing_token?:number}>(sessionPath(id,'/commands'),{context_id:contextId,protocol_version:2,request_id:requestId,...(revision===undefined?{}:{expected_scene_revision:revision}),...(fencingToken===undefined?{}:{fencing_token:fencingToken}),command}),
  commandBatch:(id:string,commands:Data[],options?:{atomicity?:'rollback'|'best_effort';expectedSceneRevision?:number;requestId?:string;fencingToken?:number})=>post<SessionState & {aliases:Data;step_results:Data[];applied_count:number;workspace_revision?:number;fencing_token?:number}>(sessionPath(id,'/commands/batch'),{context_id:contextId,protocol_version:2,request_id:options?.requestId||crypto.randomUUID(),atomicity:options?.atomicity||'rollback',...(options?.expectedSceneRevision===undefined?{}:{expected_scene_revision:options.expectedSceneRevision}),...(options?.fencingToken===undefined?{}:{fencing_token:options.fencingToken}),commands}),
  renderImage:async(id:string,options:Partial<Omit<SessionRenderRequest,'context_id'>>={},signal?:AbortSignal)=>{
   const headers=new Headers({'Content-Type':'application/json'});
   if(contextId)headers.set('X-VIS-Context',encodeURIComponent(contextId));
   const response=await transport(url(sessionPath(id,'/render')),{method:'POST',credentials:'same-origin',headers,body:JSON.stringify({context_id:contextId,...options}),signal});
   if(!response.ok){await parseResponse(response);}
   return {
    blob:await response.blob(),
    sceneRevision:Number(response.headers.get('X-VIS-Scene-Revision')??'0'),
    presentationRevision:Number(response.headers.get('X-VIS-Presentation-Revision')??'0'),
    uiRevision:Number(response.headers.get('X-VIS-Ui-Revision')??'0'),
   };
  },
  updateWorkspaceUi:(id:string,workspaceUi:WorkspaceUiState,options?:{clientId?:string;expectedUiRevision?:number;fencingToken?:number})=>request<{ui_revision:number;event_seq:number;workspace_ui:WorkspaceUiState;workspace_revision?:number;fencing_token?:number}>(sessionPath(id,'/workspace-ui'),{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify({context_id:contextId,...(options?.clientId?{client_id:options.clientId}:{}),...(options?.expectedUiRevision===undefined?{}:{expected_ui_revision:options.expectedUiRevision}),...(options?.fencingToken===undefined?{}:{fencing_token:options.fencingToken}),workspace_ui:workspaceUi})}),
  taskWorkspace:(options?:{revision?:number;sessionId?:string})=>{const q=new URLSearchParams({context_id:contextId});if(options?.revision!==undefined)q.set('revision',String(options.revision));if(options?.sessionId)q.set('session_id',options.sessionId);return request<TaskWorkspaceInfo>(`/api/task-workspace?${q}`);},
  workspaceLock:(id:string,action:'acquire'|'renew'|'takeover',fencingToken?:number)=>post<WorkspaceLockResponse>(sessionPath(id,'/workspace/lock'),{context_id:contextId,action,...(fencingToken===undefined?{}:{fencing_token:fencingToken})}),
  workspaceSave:(id:string,options?:{fencingToken?:number;reason?:string;keepalive?:boolean})=>request<WorkspaceSaveResponse>(sessionPath(id,'/workspace/save'),{method:'POST',headers:{'Content-Type':'application/json'},keepalive:options?.keepalive,body:JSON.stringify({context_id:contextId,reason:options?.reason||'autosave',...(options?.fencingToken===undefined?{}:{fencing_token:options.fencingToken})})}),
  workspaceRelease:(id:string,options?:{fencingToken?:number;keepalive?:boolean})=>request<WorkspaceReleaseResponse>(sessionPath(id,'/workspace/release'),{method:'POST',headers:{'Content-Type':'application/json'},keepalive:options?.keepalive,body:JSON.stringify({context_id:contextId,...(options?.fencingToken===undefined?{}:{fencing_token:options.fencingToken})})}),
  workspaceRestore:(id:string,revision?:number)=>post<WorkspaceRestoreResponse>(sessionPath(id,'/workspace/restore'),{context_id:contextId,...(revision===undefined?{}:{revision})}),
  query:<T=Data>(id:string,query:Query,signal?:AbortSignal)=>post<T>(sessionPath(id,'/queries'),{context_id:contextId,query},signal),
  connectRender:(id:string,view:number,mode:ViewMode)=>{const request=post<RenderConnection>(sessionPath(id,'/render-connections'),{context_id:contextId,view_id:view,mode});renderRequests.add(request);void request.finally(()=>renderRequests.delete(request)).catch(()=>{});return request;},
  files:(rootId='',directory='',offset=0,signal?:AbortSignal)=>request<DirectoryPage>(`/api/server-files?${new URLSearchParams({context_id:contextId,root_id:rootId,directory,offset:String(offset)})}`,{signal}),
  locateFile:(location:string,signal?:AbortSignal)=>request<{root_id:string;directory:string;selection:{root_id:string;path:string}|null}>(`/api/server-files/locate?${new URLSearchParams({context_id:contextId,location})}`,{signal}),
  filePreview:(item:{root_id:string;path:string;member?:string;offset?:number;limit?:number},signal?:AbortSignal)=>request<DataPreview>(`/api/server-files/preview?${new URLSearchParams({context_id:contextId,root_id:item.root_id,path:item.path,member:item.member||'',offset:String(item.offset||0),limit:String(item.limit||200)})}`,{signal}),
  tensorSlice:(item:{root_id:string;path:string;member?:string;x?:number;y?:number;index?:number[];facet?:number|null},signal?:AbortSignal)=>{const query=new URLSearchParams({context_id:contextId,root_id:item.root_id,path:item.path,member:item.member||'',index:(item.index||[]).join(',')});if(item.x!==undefined)query.set('x',String(item.x));if(item.y!==undefined)query.set('y',String(item.y));if(item.facet!==undefined&&item.facet!==null)query.set('facet',String(item.facet));return request<TensorSlice>(`/api/server-files/tensor?${query}`,{signal});},
  mediaMeta:(item:{root_id:string;path:string},signal?:AbortSignal)=>request<MediaMeta>(`/api/server-files/media-meta?${new URLSearchParams({context_id:contextId,root_id:item.root_id,path:item.path})}`,{signal}),
  mediaUrl:(item:{root_id:string;path:string;page?:number;download?:boolean})=>{const query=new URLSearchParams({context_id:contextId,root_id:item.root_id,path:item.path});if(item.page!==undefined&&item.page>0)query.set('page',String(item.page));if(item.download)query.set('download','true');return url(`/api/server-files/media?${query}`);},
  openServerFile:(id:string,item:{root_id:string;path:string;block?:number},fencingToken?:number)=>post<Snapshot & {workspace_revision?:number;fencing_token?:number}>(sessionPath(id,'/files'),{context_id:contextId,...item,...(fencingToken===undefined?{}:{fencing_token:fencingToken})}),
  upload:async(files:File[],signal?:AbortSignal,extra?:{relativePaths?:string[];onProgress?:(progress:UploadProgress)=>void})=>{
   const body=new FormData();
   files.forEach((file,index)=>{
    body.append('files',file);
    if(extra?.relativePaths?.[index])body.append('relative_paths',extra.relativePaths[index]);
   });
   const headers:Record<string,string>=contextId?{'X-VIS-Context':encodeURIComponent(contextId)}:{};
   if(options.uploadTransport){
    const response=await options.uploadTransport(url('/api/artifacts'),{body,headers,signal,onProgress:extra?.onProgress});
    return parseResponse<UploadedAssetList>(response);
   }
   if(extra?.onProgress&&!options.transport&&typeof XMLHttpRequest!=='undefined'){
    const csrfMatch=typeof document!=='undefined'?document.cookie.match(/(?:^|;\s*)foundry_control_csrf_token=([^;]+)/):null;
    if(csrfMatch?.[1])headers['X-CSRF-Token']=decodeURIComponent(csrfMatch[1]);
    const response=await xhrFormUpload(url('/api/artifacts'),{body,headers,signal,onProgress:extra.onProgress});
    return parseResponse<UploadedAssetList>(response);
   }
   return request<UploadedAssetList>('/api/artifacts',{method:'POST',body,signal});
  },
  artifacts:()=>request<PublicAssetList>('/api/artifacts'),
  appendAsset:(id:string,asset_id:string,member?:string,fencingToken?:number)=>post<Snapshot & {workspace_revision?:number;fencing_token?:number}>(sessionPath(id,'/sources'),{context_id:contextId,asset_id,...(member?{member}:{}),...(fencingToken===undefined?{}:{fencing_token:fencingToken})}),
  examples:()=>request<{items:ExampleItem[]}>(`/api/examples?context_id=${encodeURIComponent(contextId)}`),
  formats:()=>request<{categories:FormatCategory[];limits?:{max_session_assets:number;auto_open_windows:number}}>('/api/formats'),
  openExample:(id:string,example_id:string,fencingToken?:number)=>post<Snapshot & {workspace_revision?:number;fencing_token?:number}>(sessionPath(id,'/examples'),{context_id:contextId,example_id,...(fencingToken===undefined?{}:{fencing_token:fencingToken})}),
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
