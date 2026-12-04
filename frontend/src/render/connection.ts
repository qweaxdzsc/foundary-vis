/** 可取消的WSLink传输；只回收当前socket，不发送application.exit。 */
import vtkWSLinkClient from '@kitware/vtk.js/IO/Core/WSLinkClient';
import SmartConnect from 'wslink/src/SmartConnect';
import type {RenderConnection} from '../api/types';
import type {VisClient} from '../api/client';
const cancellers=new WeakMap<object,()=>void>();
/** SmartConnect在握手前不公开连接；保留自身实例的释放闭包以取消尚未ready的socket。 */
const TrackedSmartConnect={newInstance(initialValues:unknown){const api:any={},model:any={};(SmartConnect as any).extend(api,model,initialValues);const instance=Object.freeze(api);cancellers.set(instance,()=>{while(model.gc?.length)model.gc.pop().destroy(-1);while(model.subscriptions?.length)model.subscriptions.pop().unsubscribe();});return instance;}};
vtkWSLinkClient.setSmartConnectClass(TrackedSmartConnect as any);
/** 连接使用后端交付路径，取消覆盖握手、图像订阅及完成后的整个生命周期。 */
export async function openRenderConnection(client:VisClient,details:RenderConnection,onLost:(message:string)=>void,signal?:AbortSignal){
 const connection=vtkWSLinkClient.newInstance({createImageStream:details.mode==='remote'});let closed=false,settled=false,rejectAbort:(error:Error)=>void=()=>{};
 const aborted=new Promise<never>((_,reject)=>{rejectAbort=reject;});
 function close(){if(closed)return;closed=true;signal?.removeEventListener('abort',close);if(!settled)rejectAbort(new DOMException('渲染连接已取消','AbortError'));connection.getImageStream()?.delete();const smart=(connection as any).get('smartConnect').smartConnect;if(smart)cancellers.get(smart)?.();connection.disconnect(-1);connection.delete();}
 if(signal?.aborted){connection.delete();throw new DOMException('渲染连接已取消','AbortError');}signal?.addEventListener('abort',close,{once:true});
 connection.onConnectionClose(()=>{if(!closed)onLost('渲染连接已断开，请重新连接');});connection.onConnectionError((error:any)=>{if(!closed)onLost(error?.message||'渲染连接失败');});
 // 后端交付的服务内根路径须经过同一客户端基址，避免嵌套部署时丢掉网关前缀。
 // 完整绝对地址保持后端交付的来源，且已有wss不能被降级成ws。
 const endpoint=/^(?:https?|wss?):\/\//.test(details.ws_url)?details.ws_url:client.url(details.ws_url);
 const target=new URL(endpoint,window.location.href);target.protocol=['https:','wss:'].includes(target.protocol)?'wss:':'ws:';
 try{await Promise.race([connection.connect({sessionURL:target.href,secret:details.secret}),aborted]);if(closed)throw new DOMException('渲染连接已取消','AbortError');if(details.mode==='remote'){const stream=connection.getImageStream(),started=Date.now();while(!stream.get('connected').connected){if(closed)throw new DOMException('渲染连接已取消','AbortError');if(Date.now()-started>10000)throw new Error('远程图像订阅未就绪');await Promise.race([new Promise(resolve=>setTimeout(resolve,10)),aborted]);}}settled=true;return {connection,session:connection.getConnection().getSession(),close};}catch(error){settled=true;close();throw error;}
}
