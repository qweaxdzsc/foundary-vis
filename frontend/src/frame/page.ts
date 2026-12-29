/** 嵌入页端：向宿主报到直到收到授权与专用端口；只接受同源父窗口。 */
import {FRAME_PROTOCOL,fromExpected,isHostMessage,isInit,type FrameInit,type FrameMessage,type HostMessage,type MessageTarget} from './protocol';

export interface HostLink {init:FrameInit;send(message:FrameMessage):void;close():void}
export interface WaitOptions {
 host:{postMessage(message:unknown,targetOrigin:string):void};
 onLink:(link:HostLink)=>void;
 onMessage:(message:HostMessage)=>void;
 /** 宿主协议版本不一致：嵌入页只显示错误，不建会话。 */
 onProtocolError:(protocol:number)=>void;
 intervalMs?:number;self?:MessageTarget;origin?:string;
}

/** Hello repeats until the host answers, so a host that starts listening late still connects. Returns a stop function. */
export function waitForHost(options:WaitOptions):()=>void{
 const self=options.self??(window as unknown as MessageTarget),origin=options.origin??location.origin;
 let port:MessagePort|undefined,linked=false;
 const hello=()=>options.host.postMessage({type:'vis:hello',protocol:FRAME_PROTOCOL},origin);
 const timer=setInterval(()=>{if(!linked)hello();},options.intervalMs??500);
 function listener(event:MessageEvent){
  if(!fromExpected(event,origin,options.host)||!isInit(event.data))return;
  if(event.data.protocol!==FRAME_PROTOCOL){options.onProtocolError(event.data.protocol);stop();return;}
  const next=event.ports[0];
  if(!next)return;
  linked=true;clearInterval(timer);
  port?.close();port=next;
  port.onmessage=message=>{if(isHostMessage(message.data))options.onMessage(message.data);};
  port.start?.();
  const current=port;
  options.onLink({init:event.data.init,send:message=>current.postMessage(message),close:()=>current.close()});
 }
 function stop(){clearInterval(timer);self.removeEventListener('message',listener);port?.close();port=undefined;}
 self.addEventListener('message',listener);
 hello();
 return stop;
}

/** 从同源Cookie读取宿主登录的防伪令牌；VIS依赖它向Control复核身份。 */
export function csrfHeader(cookie:string,name:string):Record<string,string>{
 for(const part of cookie.split(';')){
  const index=part.indexOf('=');
  if(index<0||part.slice(0,index).trim()!==name)continue;
  let value=part.slice(index+1).trim();
  try{value=decodeURIComponent(value);}catch{}
  return value&&!/[\r\n]/.test(value)?{'X-CSRF-Token':value}:{};
 }
 return {};
}
