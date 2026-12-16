/** VIS嵌入页：由Studio交来授权直接进入工作台；作业导入、提示与授权生命周期留在宿主。 */
import {useCallback,useEffect,useMemo,useRef,useState} from 'react';
import {flushSync} from 'react-dom';
import {createVisClient,xhrFormUpload,type UploadTransportInit,type VisClient} from '../api/client';
import {VisWorkbench,type VisWorkbenchController} from '../workbench/Workbench';
import {csrfHeader,waitForHost,type HostLink} from './page';
import type {HostMessage,VisTheme} from './protocol';
import {useSystemTheme} from '../workbench/theme';

const CSRF_COOKIE='foundry_control_csrf_token';
const REFRESH_URL='/api/v1/refresh-token';
const AUTH_LOCK='foundry.control-auth';
const documentCookie=()=>document.cookie;
type Props={baseUrl:string;assetsUrl:string;
 /** 测试注入；默认父窗口、页面地址和Cookie。 */
 host?:Window|null;search?:string;readCookie?:()=>string;refreshUrl?:string};
async function withAuthLock<T>(action:()=>Promise<T>):Promise<T>{
 if(typeof navigator!=='undefined'&&navigator.locks)return await navigator.locks.request(AUTH_LOCK,async()=>action());
 return action();
}
function isReplayableBody(body:BodyInit|null|undefined):boolean{
 return !(typeof ReadableStream!=='undefined'&&body instanceof ReadableStream);
}
/** 浏览器同源Cookie随请求发出；防伪令牌每次现读，遇401或CSRF过期403时单飞调用Control续期并重试一次。 */
function hostClient(baseUrl:string,contextId:string|undefined,cookieName:string,readCookie:()=>string,refreshUrl=REFRESH_URL):VisClient{
 let epoch=0,lastRefresh=false,refreshing:Promise<boolean>|undefined;
 const readCsrf=()=>csrfHeader(readCookie(),cookieName);
 const refreshSession=(observedEpoch:number,sentCsrf:string):Promise<boolean>=>{
  if(observedEpoch!==epoch)return Promise.resolve(lastRefresh);
  if(refreshing)return refreshing;
  const pending=withAuthLock(async()=>{
   if(observedEpoch!==epoch)return lastRefresh;
   // 等待锁期间宿主或同源标签页可能已完成续期，CSRF变化时无需重复刷refresh-token。
   const currentCsrf=readCsrf()['X-CSRF-Token']??'';
   if(currentCsrf&&currentCsrf!==sentCsrf){lastRefresh=true;epoch++;return true;}
   let ok=false;
   try{
    const headers=new Headers({'Content-Type':'application/json',...readCsrf()});
    const response=await fetch(refreshUrl,{method:'POST',credentials:'same-origin',headers,body:'{}'});
    if(response.ok){const payload=await response.json().catch(()=>null);ok=payload?.result==='success';}
   }catch{ok=false;}
   lastRefresh=ok;epoch++;
   return ok;
  }).finally(()=>{if(refreshing===pending)refreshing=undefined;});
  refreshing=pending;
  return pending;
 };
 const uploadTransport=typeof XMLHttpRequest!=='undefined'?async(url:string,init:UploadTransportInit):Promise<Response>=>{
  const send=()=>{
   const csrf=readCsrf();
   return {sentCsrf:csrf['X-CSRF-Token']??'',request:xhrFormUpload(url,{...init,headers:{...init.headers,...csrf}})};
  };
  const observedEpoch=epoch;
  const first=send();
  const response=await first.request;
  const expiredCsrf=response.status===403&&!first.sentCsrf;
  if((response.status!==401&&!expiredCsrf)||init.signal?.aborted)return response;
  const restored=await refreshSession(observedEpoch,first.sentCsrf);
  if(!restored||init.signal?.aborted)return response;
  return send().request;
 }:undefined;
 return createVisClient({baseUrl,contextId,uploadTransport,transport:async(url,init={})=>{
  const send=()=>{
   const headers=new Headers(init.headers);
   const csrf=readCsrf();
   for(const [name,value] of Object.entries(csrf))headers.set(name,value);
   return {sentCsrf:csrf['X-CSRF-Token']??'',request:fetch(url,{...init,credentials:'same-origin',headers})};
  };
  const observedEpoch=epoch;
  const first=send();
  const response=await first.request;
  const expiredCsrf=response.status===403&&!first.sentCsrf;
  if((response.status!==401&&!expiredCsrf)||!isReplayableBody(init.body)||init.signal?.aborted)return response;
  const restored=await refreshSession(observedEpoch,first.sentCsrf);
  if(!restored||init.signal?.aborted)return response;
  return send().request;
 }});
}
const failureStatus=(error:unknown)=>{const status=(error as {status?:unknown})?.status;return typeof status==='number'?status:undefined;};

export function FrameApp({baseUrl,assetsUrl,host=window.parent===window?null:window.parent,search=location.search,readCookie=documentCookie,refreshUrl=REFRESH_URL}:Props){
 const [link,setLink]=useState<HostLink|null>(null),[client,setClient]=useState<VisClient|null>(null);
 const [visible,setVisible]=useState(true),[hostTheme,setHostTheme]=useState<VisTheme>(),[importCount,setImportCount]=useState<number>(),[error,setError]=useState(''),[epoch,setEpoch]=useState(0);
 const controller=useRef<VisWorkbenchController|null>(null),linkRef=useRef<HostLink|null>(null);
 const handle=useCallback((message:HostMessage)=>{
  const current=linkRef.current;
  if(!current)return;
  if(message.type==='vis:visible'){
   // 宿主已切页。直接提交激活状态，让会话命令和 Studio 的下一帧重绘并行。
   const show=message.value;
   if(show)flushSync(()=>setVisible(true));
   else setVisible(false);
   return;
  }
  if(message.type==='vis:theme'){setHostTheme(message.value);return;}
  if(message.type==='vis:import-count'){setImportCount(message.value);return;}
  const workbench=controller.current;
  // 工作台未就绪时明确失败(409)，宿主据此判定未提交，不进入回执查询。
  if(!workbench){current.send({type:'vis:result',requestId:message.requestId,ok:false,error:{message:'VIS 工作台尚未就绪',status:409}});return;}
  const task=message.type==='vis:import'?workbench.appendJobResults(message.ids,message.requestId):workbench.jobImportReceipt(message.requestId);
  task.then(value=>current.send({type:'vis:result',requestId:message.requestId,ok:true,value}),
   (failure:unknown)=>current.send({type:'vis:result',requestId:message.requestId,ok:false,error:{message:failure instanceof Error?failure.message:String(failure),status:failureStatus(failure)}}));
 },[]);
 useEffect(()=>{
  if(host)return waitForHost({host,onMessage:handle,onProtocolError:protocol=>setError(`Studio 消息协议版本 ${protocol} 与 VIS 嵌入页不一致，请刷新 Studio`),
   onLink:value=>{
    linkRef.current?.close();linkRef.current=value;controller.current=null;
    setLink(value);setVisible(value.init.visible);setHostTheme(value.init.theme??'light');setImportCount(value.init.importCount);setError('');
    setClient(hostClient(baseUrl,value.init.contextId,value.init.csrfCookie??CSRF_COOKIE,readCookie,refreshUrl));
    setEpoch(previous=>previous+1);
   }});
  // 无宿主调试：已登录Studio的浏览器直接打开本页，按网址中的项目任务向VIS申请授权。
  const params=new URLSearchParams(search),project=params.get('project'),task=params.get('task');
  if(!project||!task){setError('本页面供 Studio 嵌入使用；单独调试请在网址中提供 project 与 task');return;}
  let current=true;
  const standalone=hostClient(baseUrl,undefined,params.get('csrf')??CSRF_COOKIE,readCookie,refreshUrl);
  standalone.post<{context_id:string}>('/api/access-contexts',{project_id:project,task_id:task})
   .then(value=>{if(!current)return;standalone.setContextId(value.context_id);setClient(standalone);})
   .catch((failure:Error)=>{if(current)setError(`申请 VIS 授权失败：${failure.message}`);});
  return ()=>{current=false;};
 },[host,search,baseUrl,readCookie,refreshUrl,handle]);
 useEffect(()=>()=>linkRef.current?.close(),[]);
 // 有宿主时以宿主为准（旧宿主不发则亮色）；无宿主调试跟随系统。整页底色也随之切换。
 const system=useSystemTheme(),theme:VisTheme=host?hostTheme??'light':system;
 useEffect(()=>{document.documentElement.dataset.visTheme=theme;},[theme]);
 const labels=useMemo(()=>link?.init.labels??{},[link]);
 const controllerReady=useCallback((value:VisWorkbenchController|null)=>{controller.current=value;},[]);
 const sessionReady=useCallback((sessionId:string)=>linkRef.current?.send({type:'vis:session-ready',sessionId}),[]);
 const dirtyChange=useCallback((value:boolean)=>linkRef.current?.send({type:'vis:dirty',value}),[]);
 const assetCountChange=useCallback((count:number,limit:number)=>linkRef.current?.send({type:'vis:asset-count',count,limit}),[]);
 if(error)return <main className="vis-frame-message" role="alert">{error}</main>;
 if(!client)return <main className="vis-frame-message" aria-busy="true">正在连接 VIS…</main>;
 return <VisWorkbench key={epoch} client={client} session={{ownership:'owned',restoreTaskWorkspace:true,clientSource:'studio',warmup:link?.init.visible===false}} embedded visible={visible} theme={theme} fileBrowserAssetsUrl={assetsUrl}
  onJobImport={link?()=>linkRef.current?.send({type:'vis:request-import'}):undefined} jobImportLabel={labels.jobImport} jobImportCount={importCount}
  onControllerReady={controllerReady} onSessionReady={sessionReady} onDirtyChange={dirtyChange} onAssetCountChange={assetCountChange}/>;
}
