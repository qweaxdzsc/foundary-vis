/** 管理会话租约、任务单人编辑锁与权威快照；每个异步任务必须属于当前代，旧会话不能覆盖新工作台。 */
import {useCallback,useEffect,useRef,useState} from 'react';
import {VisError,type VisClient} from '../api/client';
import type {Command,CreateSessionOptions,Data,SessionState,Spec,ViewMode,WorkspaceLockSnapshot} from '../api/types';
import {acceptState} from './state';

export interface SessionOptions {
 id?:string;
 ownership:'owned'|'borrowed';
 enabled?:boolean;
 warmup?:boolean;
 restoreTaskWorkspace?:boolean;
 workspaceRevision?:number;
 clientSource?:'studio'|'standalone';
}

export interface PeerSavedNotice {
 revision:number;
 updatedBy?:string;
 updatedAt?:string;
}

/** 统一异步动作、任务锁心跳续期与快照回读，不对副作用请求做隐式重试。 */
export function useVisSession(client:VisClient,options:SessionOptions,initialMode:ViewMode,initialSpec?:Spec){
 const [retry,setRetry]=useState(0);
 const [id,setId]=useState('');
 const [state,setState]=useState<SessionState|null>(null);
 const [status,setStatus]=useState('initializing');
 const [error,setError]=useState('');
 const [busy,setBusy]=useState(false);
 const [lock,setLock]=useState<WorkspaceLockSnapshot|null>(null);
 const [workspaceRevision,setWorkspaceRevision]=useState(0);
 const [restoreWarnings,setRestoreWarnings]=useState<string[]>([]);
 const [peerSaved,setPeerSaved]=useState<PeerSavedNotice|null>(null);
 const [lockNotice,setLockNotice]=useState('');

 const generation=useRef(0),currentId=useRef(''),currentState=useRef<SessionState|null>(null),pending=useRef(0),queue=useRef<Promise<unknown>>(Promise.resolve());
 const fencingTokenRef=useRef<number|undefined>(undefined);
 const workspaceRevisionRef=useRef(0);
 const lockRef=useRef<WorkspaceLockSnapshot|null>(null);

 /** 身份和代同时匹配才可提交任何响应。 */
 const isCurrent=useCallback((version:number,sid:string)=>generation.current===version&&currentId.current===sid,[]);

 const syncLock=useCallback((nextLock:WorkspaceLockSnapshot|null|undefined)=>{
  if(nextLock===undefined)return;
  lockRef.current=nextLock;
  setLock(nextLock);
  if(nextLock?.is_owner&&typeof nextLock.fencing_token==='number'&&nextLock.fencing_token>0){
   fencingTokenRef.current=nextLock.fencing_token;
  }else{
   fencingTokenRef.current=undefined;
  }
  if(typeof nextLock?.saved_revision==='number'&&nextLock.saved_revision>workspaceRevisionRef.current&&nextLock.is_owner){
   workspaceRevisionRef.current=nextLock.saved_revision;
   setWorkspaceRevision(nextLock.saved_revision);
  }
 },[]);

 const syncLockFromError=useCallback((exc:unknown)=>{
  if(exc instanceof VisError&&exc.status===423&&exc.lock){
   syncLock(exc.lock);
  }
 },[syncLock]);

 const apply=useCallback((next:SessionState,version:number,sid:string)=>{
  if(isCurrent(version,sid)){
   const accepted=acceptState(currentState.current,next);
   currentState.current=accepted;
   setState(accepted);
   if(typeof next.workspace_revision==='number'&&next.workspace_revision>=0){
    workspaceRevisionRef.current=next.workspace_revision;
    setWorkspaceRevision(next.workspace_revision);
   }
   if(Array.isArray(next.restore_warnings)&&next.restore_warnings.length){
    setRestoreWarnings(next.restore_warnings);
   }
   if(next.lock){
    syncLock(next.lock);
   }
  }
 },[isCurrent,syncLock]);

 const refresh=useCallback(async(sid=currentId.current,version=generation.current)=>{
  const next=await client.state(sid);
  apply(next,version,sid);
  return next;
 },[client,apply]);

 /** 初始化独立拥有租约；卸载只释放本代创建的会话。 */
 useEffect(()=>{
  const version=++generation.current;
  let disposed=false,ownedId='',released=false;
  const release=()=>{if(ownedId&&!released){released=true;void client.close(ownedId).catch(()=>{});}};
  const pagehide=()=>{if(options.ownership==='owned')release();};
  window.addEventListener('pagehide',pagehide);
  currentId.current='';currentState.current=null;pending.current=0;queue.current=Promise.resolve();
  fencingTokenRef.current=undefined;workspaceRevisionRef.current=0;lockRef.current=null;
  setId('');setState(null);setBusy(false);setLock(null);setWorkspaceRevision(0);setRestoreWarnings([]);setPeerSaved(null);setLockNotice('');
  setStatus(options.enabled===false?'idle':'initializing');setError('');
  if(options.enabled!==false)void (async()=>{
   try{
    // 已由 Studio 交接授权的创建请求本身即校验 context，独立站与借用仍先初始化。
    const granted=options.clientSource==='studio'&&options.ownership==='owned'&&!options.id&&!!client.contextId;
    if(!granted)await client.initialize();
    else await Promise.resolve(); // 保留卸载、StrictMode 重挂取消窗口。
    if(disposed)return;
    let sid=options.id,initial:SessionState|undefined;
    if(!sid){
     if(options.ownership==='borrowed')throw new Error('借用会话必须提供会话身份');
     const createOpts:CreateSessionOptions|undefined=(options.restoreTaskWorkspace!==undefined||options.workspaceRevision!==undefined||options.clientSource!==undefined)?{
      ...(options.warmup&&retry===0?{warmup:true}:{}),
      ...(options.restoreTaskWorkspace===undefined?{}:{restoreTaskWorkspace:options.restoreTaskWorkspace}),
      ...(options.workspaceRevision===undefined?{}:{workspaceRevision:options.workspaceRevision}),
      ...(options.clientSource===undefined?{}:{clientSource:options.clientSource}),
     }:undefined;
     const created=createOpts?await client.createSession(initialMode,initialSpec,createOpts):await client.createSession(initialMode,initialSpec);
     sid=created.session_id;ownedId=sid;
     if(disposed){await client.close(sid).catch(()=>{});return;}
     if(typeof created.workspace_revision==='number'){
      workspaceRevisionRef.current=created.workspace_revision;
      setWorkspaceRevision(created.workspace_revision);
     }
     if(Array.isArray(created.restore_warnings)&&created.restore_warnings.length){
      setRestoreWarnings(created.restore_warnings);
     }
     if(created.lock){syncLock(created.lock);}
     // 只接收权威状态，连接密钥和上下文不进入 React 或命令回执。
     if(granted&&created.initial_state&&created.snapshot&&typeof created.workspace_revision==='number'){
      initial={...created.initial_state,snapshot:created.snapshot,lock:created.lock,workspace_revision:created.workspace_revision,restore_warnings:created.restore_warnings};
     }
    }
    if(disposed||version!==generation.current)return;
    currentId.current=sid;setId(sid);
    if(initial)apply(initial,version,sid);else await refresh(sid,version);
    if(isCurrent(version,sid)){setStatus('ready');}
   }catch(exc){
    if(!disposed&&version===generation.current){setError((exc as Error).message);setStatus('failed');}
   }
  })();
  return()=>{disposed=true;window.removeEventListener('pagehide',pagehide);if(generation.current===version){generation.current++;currentId.current='';}release();};
 },[client,options.id,options.ownership,options.enabled,options.warmup,options.restoreTaskWorkspace,options.workspaceRevision,options.clientSource,initialMode,initialSpec,refresh,isCurrent,syncLock,retry,apply]);

 /** 事件只使快照失效；初连和重连都回读权威状态，并实时消费同任务锁/新版本广播事件。 */
 useEffect(()=>{
  if(!id||status!=='ready')return;
  const version=generation.current;
  let stopped=false,ws:WebSocket|undefined,attempt=0,reading=false,readAgain=false,readSerial=0,readController:AbortController|undefined;
  let debounce:ReturnType<typeof setTimeout>|undefined,reconnect:ReturnType<typeof setTimeout>|undefined;
  const valid=()=>!stopped&&isCurrent(version,id);
  const failed=(exc:Error)=>{if(valid())setError(exc.message);};
  /** 多个失效通知合并回读；卸载或lost后在途GET不能修改当前状态。 */
  async function reread(replace=false){
   if(!valid())return;
   if(reading&&!replace){readAgain=true;return;}
   if(replace){readController?.abort();readAgain=false;}
   const serial=++readSerial;reading=true;readController=new AbortController();
   try{const next=await client.state(id,readController.signal);if(valid()&&serial===readSerial)apply(next,version,id);}
   catch(exc){if(valid()&&serial===readSerial)failed(exc as Error);}
   finally{if(serial===readSerial){reading=false;if(readAgain&&valid()){readAgain=false;void reread();}}}
  }
  /** 每代最多一个待重连计时器，失败指数退避，open后恢复初始间隔。 */
  function scheduleReconnect(){if(!valid()||reconnect!==undefined)return;const wait=Math.min(500*2**Math.min(attempt++,5),10000);reconnect=setTimeout(()=>{reconnect=undefined;connect();},wait);}
  /** 旧socket的迟到open/message/close均不能影响已建立的新连接。 */
  function connect(){
   if(!valid()||ws)return;
   try{
    const socket=new WebSocket(client.eventsUrl(id));ws=socket;
    socket.onopen=()=>{if(!valid()||ws!==socket)return;attempt=0;void reread(true);};
    socket.onmessage=(event?:MessageEvent)=>{
     if(!valid()||ws!==socket)return;
     if(event&&typeof event.data==='string'){
      try{
       const msg=JSON.parse(event.data);
       if(msg?.type==='workspace_saved'){
        if(msg.lock)syncLock({...msg.lock,is_owner:msg.lock.holder_session_id===id});
        const nextRev=Number(msg.workspace_revision||0);
        if(nextRev>workspaceRevisionRef.current&&!lockRef.current?.is_owner){
         setPeerSaved({revision:nextRev,updatedBy:msg.updated_by,updatedAt:msg.updated_at});
        }
        return;
       }
       if(msg?.type==='lock_taken_over'){
        const wasOwner=Boolean(lockRef.current?.is_owner||msg.taken_over_session_id===id);
        if(msg.lock)syncLock({...msg.lock,is_owner:msg.lock.holder_session_id===id});
        if(wasOwner){
         const holder=msg.lock?.holder_username||msg.lock?.holder_user_id||'其他用户';
         setLockNotice(`你的改动已自动保存至 OSS，当前由 ${holder} 接管编辑`);
        }
        return;
       }
       if(msg?.type==='lock_changed'){
        const wasOwner=Boolean(lockRef.current?.is_owner);
        if(msg.lock)syncLock({...msg.lock,is_owner:msg.lock.holder_session_id===id});
        if(wasOwner&&msg.reason==='idle_timeout'){
         setLockNotice('30 秒未产生新变更，改动已自动保存并释放编辑锁');
        }
        return;
       }
      }catch{
       // 非 JSON 消息按既有 state_changed 处理
      }
     }
     clearTimeout(debounce);debounce=setTimeout(()=>{void reread();},40);
    };
    socket.onclose=()=>{if(!valid()||ws!==socket)return;ws=undefined;clearTimeout(debounce);void reread();scheduleReconnect();};
   }catch{scheduleReconnect();}
  }
  const timer=setInterval(()=>{
   if(!valid())return;
   const token=fencingTokenRef.current;
   const call=token!==undefined?client.heartbeat(id,token):client.heartbeat(id);
   void call.then(res=>{
    if(!valid()||!res)return;
    if(res.lock)syncLock(res.lock);
    if(typeof res.workspace_revision==='number'&&res.workspace_revision>workspaceRevisionRef.current&&res.lock?.is_owner){
     workspaceRevisionRef.current=res.workspace_revision;
     setWorkspaceRevision(res.workspace_revision);
    }
    if(res.idle_released){
     setLockNotice('30 秒未产生新变更，改动已自动保存并释放编辑锁');
    }
   }).catch(exc=>{if(valid()){setStatus('lost');setError(exc.message);}});
  },30000);
  connect();
  const visibility=()=>{if(valid())void client.command(id,{operation:'visibility',visible:!document.hidden}).catch(failed);};
  document.addEventListener('visibilitychange',visibility);
  return()=>{stopped=true;clearInterval(timer);clearTimeout(debounce);clearTimeout(reconnect);readController?.abort();ws?.close();document.removeEventListener('visibilitychange',visibility);};
 },[client,id,status,apply,isCurrent,syncLock]);

 /** 持有单人编辑锁期间启用 10s 租约续期心跳，确保 30s TTL 内不断租并及时感知 30s 空闲自动释锁。 */
 useEffect(()=>{
  if(!id||status!=='ready'||!lock?.is_owner)return;
  const version=generation.current;
  const valid=()=>isCurrent(version,id);
  const leaseTimer=setInterval(()=>{
   if(!valid()||!lockRef.current?.is_owner)return;
   void client.heartbeat(id,fencingTokenRef.current).then(res=>{
    if(!valid()||!res)return;
    if(res.lock)syncLock(res.lock);
    if(typeof res.workspace_revision==='number'&&res.workspace_revision>workspaceRevisionRef.current){
     workspaceRevisionRef.current=res.workspace_revision;
     setWorkspaceRevision(res.workspace_revision);
    }
    if(res.idle_released){
     setLockNotice('30 秒未产生新变更，改动已自动保存并释放编辑锁');
    }
   }).catch(()=>{});
  },10000);
  return()=>clearInterval(leaseTimer);
 },[client,id,status,lock?.is_owner,isCurrent,syncLock]);

 /** 显式动作只发一次，错误恢复也受同代身份约束。 */
 const run=useCallback(async<T,>(action:()=>Promise<T>,reload=true)=>{
  const version=generation.current,sid=currentId.current;
  pending.current++;setBusy(true);setError('');
  try{
   const result=await action();
   if(reload&&sid&&isCurrent(version,sid))await refresh(sid,version);
   return result;
  }catch(exc){
   if(isCurrent(version,sid)){
    syncLockFromError(exc);
    setError((exc as Error).message);
    if(sid)await refresh(sid,version).catch(()=>{});
   }
   throw exc;
  }finally{
   if(isCurrent(version,sid)){pending.current=Math.max(0,pending.current-1);setBusy(pending.current>0);}
  }
 },[refresh,isCurrent,syncLockFromError]);

 /** 同会话命令按意图顺序发出，提交时使用最新修订与有效栅栏令牌而非渲染闭包中的旧值。 */
 const command=useCallback((body:Data,revision=true,onReceipt?:(value:SessionState & {workspace_revision?:number;fencing_token?:number},previous:SessionState|null)=>void)=>{
  const version=generation.current,sid=currentId.current;
  const quiet=['preview_update','preview_clear','plane_drag'].includes(body.operation);
  const execute=async()=>{
   if(!sid||!isCurrent(version,sid))throw new Error('会话已变更，旧操作已取消');
   if(!quiet)setError('');
   await client.settleRendering();
   if(revision)await refresh(sid,version);
   if(!isCurrent(version,sid))throw new Error('会话已变更，旧操作已取消');
   const previous=currentState.current?structuredClone(currentState.current):null;
   const token=fencingTokenRef.current;
   const value=token!==undefined
    ?await client.command(sid,body as Command,revision?currentState.current?.scene_revision:undefined,undefined,token)
    :await client.command(sid,body as Command,revision?currentState.current?.scene_revision:undefined);
   if(value.snapshot)apply(value,version,sid);
   if(isCurrent(version,sid)){
    if(typeof value.fencing_token==='number'&&value.fencing_token>0){
     const newlyAcquired=!lockRef.current?.is_owner;
     fencingTokenRef.current=value.fencing_token;
     if(typeof value.workspace_revision==='number'&&value.workspace_revision>0){
      workspaceRevisionRef.current=value.workspace_revision;
      setWorkspaceRevision(value.workspace_revision);
     }
     if(newlyAcquired){
      void refresh(sid,version).catch(()=>{});
     }
    }
    onReceipt?.(value,previous);
   }
   return value.result;
  };
  const previousQueue=queue.current;
  const queued=()=>previousQueue.then(execute,execute);
  const result=quiet?queued():run(queued,false);
  queue.current=result.catch(()=>{});
  return result;
 },[client,run,apply,isCurrent,refresh]);

 /** 宿主变更与科学命令共用同一队列；排队后会话失效则不发送。 */
 const enqueue=useCallback(<T,>(action:(sid:string)=>Promise<T>)=>{
  const version=generation.current,sid=currentId.current;
  const previous=queue.current;
  const execute=()=>{if(!sid||!isCurrent(version,sid))throw new Error('会话已变更，旧操作已取消');return action(sid);};
  const result=run(()=>previous.then(execute,execute));
  queue.current=result.catch(()=>{});
  return result;
 },[isCurrent,run]);

 const applySpec=useCallback((spec:Spec)=>command({operation:'apply',spec}),[command]);

 /** 申请编辑锁。 */
 const acquireLock=useCallback(async()=>{
  const sid=currentId.current,version=generation.current;
  if(!sid||typeof client.workspaceLock!=='function')return null;
  return run(async()=>{
   const res=await client.workspaceLock(sid,'acquire');
   if(isCurrent(version,sid)){
    syncLock(res.lock);
    if(typeof res.synced_revision==='number'&&res.synced_revision>0){
     workspaceRevisionRef.current=res.synced_revision;
     setWorkspaceRevision(res.synced_revision);
    }
    if(res.state)apply(res.state as SessionState,version,sid);
    if(res.restore_warnings?.length)setRestoreWarnings(res.restore_warnings);
    setPeerSaved(null);
   }
   return res;
  },false);
 },[client,run,isCurrent,syncLock,apply]);

 /** 接管编辑：后端先将原持锁会话未落盘改动强刷至 OSS，再将锁与最新修订同步给当前会话。 */
 const takeoverLock=useCallback(async()=>{
  const sid=currentId.current,version=generation.current;
  if(!sid||typeof client.workspaceLock!=='function')return null;
  return run(async()=>{
   const res=await client.workspaceLock(sid,'takeover');
   if(isCurrent(version,sid)){
    syncLock(res.lock);
    if(typeof res.synced_revision==='number'&&res.synced_revision>0){
     workspaceRevisionRef.current=res.synced_revision;
     setWorkspaceRevision(res.synced_revision);
    }
    if(res.state)apply(res.state as SessionState,version,sid);
    else await refresh(sid,version);
    if(res.restore_warnings?.length)setRestoreWarnings(res.restore_warnings);
    setPeerSaved(null);
    setLockNotice('');
   }
   return res;
  },false);
 },[client,run,isCurrent,syncLock,apply,refresh]);

 /** 完成编辑：先刷盘当前会话未落盘改动至 OSS，再释放锁并清除栅栏令牌。 */
 const releaseLock=useCallback(async(opts?:{keepalive?:boolean})=>{
  const sid=currentId.current,version=generation.current;
  if(!sid||typeof client.workspaceRelease!=='function')return null;
  const res=await client.workspaceRelease(sid,{fencingToken:fencingTokenRef.current,keepalive:opts?.keepalive});
  if(isCurrent(version,sid)){
   syncLock(res.lock);
   if(typeof res.workspace_revision==='number'&&res.workspace_revision>0){
    workspaceRevisionRef.current=res.workspace_revision;
    setWorkspaceRevision(res.workspace_revision);
   }
  }
  return res;
 },[client,isCurrent,syncLock]);

 /** 自动/手动保存当前会话快照到 OSS。 */
 const saveWorkspace=useCallback(async(reason='autosave',opts?:{keepalive?:boolean})=>{
  const sid=currentId.current,version=generation.current;
  if(!sid||typeof client.workspaceSave!=='function')return;
  try{
   const res=await client.workspaceSave(sid,{fencingToken:fencingTokenRef.current,reason,keepalive:opts?.keepalive});
   if(isCurrent(version,sid)){
    syncLock(res.lock);
    if(typeof res.workspace_revision==='number'&&res.workspace_revision>0){
     workspaceRevisionRef.current=res.workspace_revision;
     setWorkspaceRevision(res.workspace_revision);
    }
   }
   return res;
  }catch(exc){
   if(isCurrent(version,sid))syncLockFromError(exc);
   throw exc;
  }
 },[client,isCurrent,syncLock,syncLockFromError]);

 /** 浏览态拉取 OSS 最新修订或指定历史修订，不抢占他人编辑锁。 */
 const restoreWorkspace=useCallback(async(revision?:number)=>{
  const sid=currentId.current,version=generation.current;
  if(!sid||typeof client.workspaceRestore!=='function')return null;
  return run(async()=>{
   const res=await client.workspaceRestore(sid,revision);
   if(isCurrent(version,sid)){
    syncLock(res.lock);
    if(typeof res.workspace_revision==='number'){
     workspaceRevisionRef.current=res.workspace_revision;
     setWorkspaceRevision(res.workspace_revision);
    }
    if(res.state)apply(res.state as SessionState,version,sid);
    setRestoreWarnings(res.restore_warnings||[]);
    setPeerSaved(null);
   }
   return res;
  },false);
 },[client,run,isCurrent,syncLock,apply]);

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

 return {
  id,state,status,error,setError,busy,run,refresh,command,applySpec,enqueue,reconnect,
  retryWarmup:()=>setRetry(value=>value+1),
  whenIdle:()=>queue.current,
  lock,workspaceRevision,restoreWarnings,
  clearRestoreWarnings:()=>setRestoreWarnings([]),
  peerSaved,dismissPeerSaved:()=>setPeerSaved(null),
  lockNotice,clearLockNotice:()=>setLockNotice(''),
  fencingTokenRef,acquireLock,takeoverLock,releaseLock,saveWorkspace,restoreWorkspace,syncLockFromError,
 };
}
