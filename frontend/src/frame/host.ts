/** 宿主端：等待嵌入页握手，交出专用端口与授权，并把导入请求转成可等待的结果。 */
import {FRAME_PROTOCOL,fromExpected,isFrameMessage,isHello,type FrameInit,type FrameMessage,type HostMessage,type MessageTarget,type VisTheme} from './protocol';

/** 嵌入页失败；status沿用VIS的HTTP状态，缺省表示结果未知。 */
export class FrameError extends Error {constructor(message:string,public status?:number,public code?:'protocol'|'timeout'|'closed'){super(message);this.name='FrameError';}}
export interface FrameLink {
 /** 握手完成后兑现；版本不符或超时拒绝。 */
 ready:Promise<void>;
 appendJobResults(ids:string[],requestId:string):Promise<unknown>;
 jobImportReceipt(requestId:string):Promise<unknown>;
 setVisible(value:boolean):void;
 /** 记下最新明暗：已连接立即推送；未连接或嵌入页重载时随下一次 init 交出，保证不丢。 */
 setTheme(value:VisTheme):void;
 /** 作业中尚未导入的结果数；同 setTheme，未连接时随下一次 init 交出。旧嵌入页忽略。 */
 setImportCount(value:number):void;
 /** 移除监听、关闭端口并拒绝未完成请求。 */
 dispose():void;
}
export interface FrameOptions {
 onMessage:(message:Exclude<FrameMessage,{type:'vis:result'}>)=>void;
 /** 嵌入页重新加载并再次握手：旧会话已不存在，宿主应清除依赖它的状态。 */
 onReload?:()=>void;
 timeoutMs?:number;
 /** 测试注入；默认当前窗口与其来源。 */
 self?:MessageTarget;origin?:string;
}
type Pending={resolve:(value:unknown)=>void;reject:(error:Error)=>void};

/** Listen before the iframe navigates; every hello from it (re)binds a fresh channel with the same authorization. */
export function connectFrame(frame:{contentWindow:Window|null},init:FrameInit,options:FrameOptions):FrameLink{
 const self=options.self??(window as unknown as MessageTarget),origin=options.origin??location.origin;
 let port:MessagePort|undefined,disposed=false,connected=false,visible=init.visible,theme=init.theme,importCount=init.importCount;
 const pending=new Map<string,Pending>();
 let settle!:{resolve:()=>void;reject:(error:Error)=>void};
 const ready=new Promise<void>((resolve,reject)=>{settle={resolve,reject};});
 void ready.catch(()=>{});
 const timer=setTimeout(()=>{if(!connected)fail(new FrameError('VIS 嵌入页未响应',undefined,'timeout'));},options.timeoutMs??20000);
 function rejectPending(error:Error){for(const item of pending.values())item.reject(error);pending.clear();}
 function fail(error:FrameError){settle.reject(error);dispose();}
 function receive(event:MessageEvent){
  const message:unknown=event.data;
  if(!isFrameMessage(message))return;
  if(message.type!=='vis:result'){options.onMessage(message);return;}
  const item=pending.get(message.requestId);
  if(!item)return;
  pending.delete(message.requestId);
  if(message.ok)item.resolve(message.value);else item.reject(new FrameError(message.error.message,message.error.status));
 }
 function hello(event:MessageEvent){
  if(!fromExpected(event,origin,frame.contentWindow)||!isHello(event.data))return;
  if(event.data.protocol!==FRAME_PROTOCOL){fail(new FrameError(`VIS 嵌入页协议版本 ${event.data.protocol} 与 Studio 所需 ${FRAME_PROTOCOL} 不一致`,undefined,'protocol'));return;}
  const reloaded=connected;
  port?.close();rejectPending(new FrameError('VIS 嵌入页已重新加载',undefined,'closed'));
  const channel=new MessageChannel();
  port=channel.port1;port.onmessage=receive;port.start?.();
  frame.contentWindow!.postMessage({type:'vis:init',protocol:FRAME_PROTOCOL,init:{...init,visible,...(theme?{theme}:{}),...(importCount!==undefined?{importCount}:{})}},origin,[channel.port2]);
  if(!connected){connected=true;clearTimeout(timer);settle.resolve();}
  if(reloaded)options.onReload?.();
 }
 function send(message:HostMessage){if(!port||disposed)throw new FrameError('VIS 嵌入页尚未连接',409,'closed');port.postMessage(message);}
 function request(message:Extract<HostMessage,{requestId:string}>){
  return new Promise<unknown>((resolve,reject)=>{
   try{send(message);}catch(error){reject(error);return;}
   pending.get(message.requestId)?.reject(new FrameError('同一请求身份已被新请求替代',undefined,'closed'));
   pending.set(message.requestId,{resolve,reject});
  });
 }
 function dispose(){
  if(disposed)return;
  disposed=true;clearTimeout(timer);self.removeEventListener('message',hello);
  port?.close();port=undefined;
  rejectPending(new FrameError('VIS 嵌入页已关闭',undefined,'closed'));
 }
 self.addEventListener('message',hello);
 return {
  ready,
  appendJobResults:(ids,requestId)=>request({type:'vis:import',requestId,ids}),
  jobImportReceipt:requestId=>request({type:'vis:receipt',requestId}),
  setVisible(value){visible=value;if(port&&!disposed)send({type:'vis:visible',value});},
  setTheme(value){if(theme===value)return;theme=value;if(port&&!disposed)send({type:'vis:theme',value});},
  setImportCount(value){if(importCount===value)return;importCount=value;if(port&&!disposed)send({type:'vis:import-count',value});},
  dispose,
 };
}
