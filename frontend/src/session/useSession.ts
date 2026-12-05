/** 管理会话租约与权威快照；每个异步任务必须属于当前代，旧会话不能覆盖新工作台。 */
import {useCallback,useEffect,useRef,useState} from 'react';
import type {VisClient} from '../api/client';
import type {Command,Data,SessionState,Spec,ViewMode} from '../api/types';
import {acceptState} from './state';
export interface SessionOptions {id?:string;ownership:'owned'|'borrowed';enabled?:boolean}
/** 统一异步动作与快照回读，不对副作用请求做隐式重试。 */
export function useVisSession(client:VisClient,options:SessionOptions,initialMode:ViewMode,initialSpec?:Spec){
 const [retry,setRetry]=useState(0);const [id,setId]=useState('');const [state,setState]=useState<SessionState|null>(null);const [status,setStatus]=useState('initializing');const [error,setError]=useState('');const [busy,setBusy]=useState(false);
 const generation=useRef(0),currentId=useRef(''),currentState=useRef<SessionState|null>(null),pending=useRef(0),queue=useRef<Promise<unknown>>(Promise.resolve());
 /** 身份和代同时匹配才可提交任何响应。 */
 const isCurrent=useCallback((version:number,sid:string)=>generation.current===version&&currentId.current===sid,[]);
 const apply=useCallback((next:SessionState,version:number,sid:string)=>{if(isCurrent(version,sid)){const accepted=acceptState(currentState.current,next);currentState.current=accepted;setState(accepted);}},[isCurrent]);
 const refresh=useCallback(async(sid=currentId.current,version=generation.current)=>{const next=await client.state(sid);apply(next,version,sid);return next;},[client,apply]);
 /** 初始化独立拥有租约；卸载只释放本代创建的会话。 */
 useEffect(()=>{const version=++generation.current;let disposed=false,ownedId='',released=false;const release=()=>{if(ownedId&&!released){released=true;void client.close(ownedId).catch(()=>{});}};const pagehide=()=>{if(options.ownership==='owned')release();};window.addEventListener('pagehide',pagehide);currentId.current='';currentState.current=null;pending.current=0;queue.current=Promise.resolve();setId('');setState(null);setBusy(false);setStatus(options.enabled===false?'idle':'initializing');setError('');
 if(options.enabled!==false)void (async()=>{try{await client.initialize();if(disposed)return;let sid=options.id;if(!sid){if(options.ownership==='borrowed')throw new Error('借用会话必须提供会话身份');const created=await client.createSession(initialMode,initialSpec);sid=created.session_id;ownedId=sid;if(disposed){await client.close(sid).catch(()=>{});return;}}if(disposed||version!==generation.current)return;currentId.current=sid;setId(sid);await refresh(sid,version);if(isCurrent(version,sid)){setStatus('ready');}}catch(exc){if(!disposed&&version===generation.current){setError((exc as Error).message);setStatus('failed');}}})();
 return()=>{disposed=true;window.removeEventListener('pagehide',pagehide);if(generation.current===version){generation.current++;currentId.current='';}release();};},[client,options.id,options.ownership,options.enabled,initialMode,initialSpec,refresh,isCurrent,retry]);
 /** 事件只使快照失效；初连和重连都回读权威状态，重连不新建租约或重放命令。 */
 useEffect(()=>{
  if(!id||status!=='ready')return;
  const version=generation.current;let stopped=false,ws:WebSocket|undefined,attempt=0,reading=false,readAgain=false,readSerial=0,readController:AbortController|undefined;
  let debounce:ReturnType<typeof setTimeout>|undefined,reconnect:ReturnType<typeof setTimeout>|undefined;
  const valid=()=>!stopped&&isCurrent(version,id);
  const failed=(exc:Error)=>{if(valid())setError(exc.message);};
  /** 多个失效通知合并回读；卸载或lost后在途GET不能修改当前状态。 */
  async function reread(replace=false){
   if(!valid())return;if(reading&&!replace){readAgain=true;return;}if(replace){readController?.abort();readAgain=false;}const serial=++readSerial;reading=true;readController=new AbortController();
   try{const next=await client.state(id,readController.signal);if(valid()&&serial===readSerial)apply(next,version,id);}catch(exc){if(valid()&&serial===readSerial)failed(exc as Error);}
   finally{if(serial===readSerial){reading=false;if(readAgain&&valid()){readAgain=false;void reread();}}}
  }
  /** 每代最多一个待重连计时器，失败指数退避，open后恢复初始间隔。 */
  function scheduleReconnect(){if(!valid()||reconnect!==undefined)return;const wait=Math.min(500*2**Math.min(attempt++,5),10000);reconnect=setTimeout(()=>{reconnect=undefined;connect();},wait);}
  /** 旧socket的迟到open/message/close均不能影响已建立的新连接。 */
  function connect(){
   if(!valid()||ws)return;
   try{const socket=new WebSocket(client.eventsUrl(id));ws=socket;
    socket.onopen=()=>{if(!valid()||ws!==socket)return;attempt=0;void reread(true);};
    socket.onmessage=()=>{if(valid()&&ws===socket){clearTimeout(debounce);debounce=setTimeout(()=>{void reread();},40);}};
    socket.onclose=()=>{if(!valid()||ws!==socket)return;ws=undefined;clearTimeout(debounce);void reread();scheduleReconnect();};
   }catch{scheduleReconnect();}
  }
  const timer=setInterval(()=>{if(valid())void client.heartbeat(id).catch(exc=>{if(valid()){setStatus('lost');setError(exc.message);}});},30000);
  connect();
  const visibility=()=>{if(valid())void client.command(id,{operation:'visibility',visible:!document.hidden}).catch(failed);};document.addEventListener('visibilitychange',visibility);
  return()=>{stopped=true;clearInterval(timer);clearTimeout(debounce);clearTimeout(reconnect);readController?.abort();ws?.close();document.removeEventListener('visibilitychange',visibility);};
 },[client,id,status,apply,isCurrent]);
 /** 显式动作只发一次，错误恢复也受同代身份约束。 */
 const run=useCallback(async<T,>(action:()=>Promise<T>,reload=true)=>{const version=generation.current,sid=currentId.current;pending.current++;setBusy(true);setError('');try{const result=await action();if(reload&&sid&&isCurrent(version,sid))await refresh(sid,version);return result;}catch(exc){if(isCurrent(version,sid)){setError((exc as Error).message);if(sid)await refresh(sid,version).catch(()=>{});}throw exc;}finally{if(isCurrent(version,sid)){pending.current=Math.max(0,pending.current-1);setBusy(pending.current>0);}}},[refresh,isCurrent]);
 /** 同会话命令按意图顺序发出，提交时使用最新修订而非渲染闭包中的旧修订。 */
 const command=useCallback((body:Data,revision=true,onReceipt?:(value:SessionState,previous:SessionState|null)=>void)=>{const version=generation.current,sid=currentId.current;const quiet=['preview_update','preview_clear','plane_drag'].includes(body.operation);const execute=async()=>{if(!sid||!isCurrent(version,sid))throw new Error('会话已变更，旧操作已取消');if(!quiet)setError('');await client.settleRendering();if(revision)await refresh(sid,version);if(!isCurrent(version,sid))throw new Error('会话已变更，旧操作已取消');const previous=currentState.current?structuredClone(currentState.current):null;const value=await client.command(sid,body as Command,revision?currentState.current?.scene_revision:undefined);if(value.snapshot)apply(value,version,sid);if(isCurrent(version,sid))onReceipt?.(value,previous);return value.result;};// 正式动作从入队起即计入busy，避免前序命令出队时才禁用按钮而吞掉已按下的点击。
 const previousQueue=queue.current;const queued=()=>previousQueue.then(execute,execute);const result=quiet?queued():run(queued,false);queue.current=result.catch(()=>{});return result;},[client,run,apply,isCurrent,refresh]);
 /** 宿主变更与科学命令共用同一队列；排队后会话失效则不发送。 */
 const enqueue=useCallback(<T,>(action:(sid:string)=>Promise<T>)=>{const version=generation.current,sid=currentId.current;const previous=queue.current;const execute=()=>{if(!sid||!isCurrent(version,sid))throw new Error('会话已变更，旧操作已取消');return action(sid);};const result=run(()=>previous.then(execute,execute));queue.current=result.catch(()=>{});return result;},[isCurrent,run]);
 const applySpec=useCallback((spec:Spec)=>command({operation:'apply',spec}),[command]);
 /** 显式重连保留已有会话；尚未取得身份时才重试初始化。 */
 const reconnect=useCallback(async()=>{
  const sid=currentId.current,version=generation.current;
  if(!sid){setRetry(value=>value+1);return;}
  setError('');
  try{
   await refresh(sid,version);
   if(isCurrent(version,sid))setStatus('ready');
  }catch(error){
   if(isCurrent(version,sid)){setError((error as Error).message);setStatus('lost');}
  }
 },[refresh,isCurrent]);
 return {id,state,status,error,setError,busy,run,refresh,command,applySpec,enqueue,reconnect,whenIdle:()=>queue.current};
}
