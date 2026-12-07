/** Studio宿主与VIS嵌入页之间的同源消息协议。握手后只在专用端口上通信，不经全局message广播业务。 */
export const FRAME_PROTOCOL=1;
/** 宿主界面的明暗；VIS 按它选用自己的配色，不读取宿主的颜色值。 */
export type VisTheme='light'|'dark';
export const isVisTheme=(value:unknown):value is VisTheme=>value==='light'||value==='dark';
/** 宿主交给嵌入页的启动参数；授权由宿主申请，嵌入页不自行扩权。theme 可选：旧宿主不发时嵌入页用亮色。 */
export interface FrameInit {contextId:string;visible:boolean;csrfCookie?:string;labels?:{jobImport?:string};theme?:VisTheme;importCount?:number}
export type HelloMessage={type:'vis:hello';protocol:number};
export type InitMessage={type:'vis:init';protocol:number;init:FrameInit};
/** 宿主 → 嵌入页。 */
export type HostMessage=
 |{type:'vis:import';requestId:string;ids:string[]}
 |{type:'vis:receipt';requestId:string}
 |{type:'vis:visible';value:boolean}
 |{type:'vis:theme';value:VisTheme}
 /** 作业里还没导入的结果数，用于「N 个可导入」提示；旧嵌入页忽略。 */
 |{type:'vis:import-count';value:number};
/** 嵌入页 → 宿主；导入结果带原请求身份，失败保留HTTP状态供宿主判断是否可能已提交。 */
export type FrameMessage=
 |{type:'vis:session-ready';sessionId:string}
 |{type:'vis:dirty';value:boolean}
 |{type:'vis:request-import'}
 |{type:'vis:asset-count';count:number;limit:number}
 |{type:'vis:result';requestId:string;ok:true;value:unknown}
 |{type:'vis:result';requestId:string;ok:false;error:{message:string;status?:number}};
/** 只认同源、来自预期窗口的消息；其他来源一律丢弃。 */
export interface MessageTarget {addEventListener(type:'message',listener:(event:MessageEvent)=>void):void;removeEventListener(type:'message',listener:(event:MessageEvent)=>void):void}
export const fromExpected=(event:MessageEvent,origin:string,source:unknown)=>event.origin===origin&&!!source&&event.source===source;
const isObject=(value:unknown):value is Record<string,unknown>=>!!value&&typeof value==='object';
export const isHello=(value:unknown):value is HelloMessage=>isObject(value)&&value.type==='vis:hello'&&typeof value.protocol==='number';
export const isInit=(value:unknown):value is InitMessage=>isObject(value)&&value.type==='vis:init'&&typeof value.protocol==='number'&&isObject(value.init)&&typeof value.init.contextId==='string'&&!!value.init.contextId;
/** Ids must be strings and the request id nonempty; malformed host commands are ignored. */
export function isHostMessage(value:unknown):value is HostMessage{
 if(!isObject(value))return false;
 if(value.type==='vis:import')return typeof value.requestId==='string'&&!!value.requestId&&Array.isArray(value.ids)&&value.ids.every(id=>typeof id==='string');
 if(value.type==='vis:receipt')return typeof value.requestId==='string'&&!!value.requestId;
 if(value.type==='vis:theme')return isVisTheme(value.value);
 if(value.type==='vis:import-count')return typeof value.value==='number'&&Number.isInteger(value.value)&&value.value>=0;
 return value.type==='vis:visible'&&typeof value.value==='boolean';
}
export function isFrameMessage(value:unknown):value is FrameMessage{
 if(!isObject(value))return false;
 switch(value.type){
  case 'vis:session-ready':return typeof value.sessionId==='string';
  case 'vis:dirty':return typeof value.value==='boolean';
  case 'vis:request-import':return true;
  case 'vis:asset-count':return typeof value.count==='number'&&Number.isInteger(value.count)&&value.count>=0&&typeof value.limit==='number'&&Number.isInteger(value.limit)&&value.limit>0;
  case 'vis:result':return typeof value.requestId==='string'&&(value.ok===true||(value.ok===false&&isObject(value.error)&&typeof value.error.message==='string'));
  default:return false;
 }
}
