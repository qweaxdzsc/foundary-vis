/** 相机显示副本的实时联动与最新帧交付；不维护科学数据或第二份业务场景。 */
import type {Camera} from '../api/types';
/** 固定字段顺序比较位姿，忽略JSON对象的键顺序差别。 */
export function cameraSignature(camera?:Camera){return JSON.stringify(camera?[camera.position,camera.focal_point,camera.view_up,camera.parallel_scale,camera.parallel_projection,camera.clipping_range,camera.view_angle]:null);}
/** 同页Local窗口直接同步，不等待HTTP或WebSocket往返；镜像应用不会再发出用户手势。 */
export class CameraLinks {
 readonly origin=crypto.randomUUID();
 private groups:number[][]=[];
 private views=new Map<number,(camera:Camera)=>void>();
 /** 从权威场景读取联动组；关闭联动后不再传播。 */
 configure(groups:{views?:unknown}[]){this.groups=groups.map(g=>Array.isArray(g.views)?g.views.filter((v):v is number=>typeof v==='number'):[]);}
 /** 视口卸载仅撤自己的注册，旧清理不能移除重建后的新视口。 */
 register(view:number,apply:(camera:Camera)=>void){this.views.set(view,apply);return ()=>{if(this.views.get(view)===apply)this.views.delete(view);};}
 /** 只有权威组内其他窗口需要实时网络交付。 */
 linked(view:number){return this.groups.some(group=>group.includes(view)&&group.length>1);}
 /** 同帧复制完整位姿、投影和尺度；接收端不回调，因此没有反馈循环。 */
 move(view:number,camera:Camera){const ids=new Set(this.groups.filter(group=>group.includes(view)).flat());for(const id of ids)if(id!==view)this.views.get(id)?.(camera);}
}
/** 每连接只保留一个在途包和一个最新待发姿态，慢网络不积累历史相机动画。 */
export function latestCameraDelivery(send:(camera:Camera)=>Promise<unknown>,onError:(error:unknown)=>void){
 let pending:Camera|undefined,running:Promise<void>|undefined,closed=false;
 /** 在途回执只用于放行最新帧，永远不将旧姿态应用回本地。 */
 async function drain(){while(pending&&!closed){const camera=pending;pending=undefined;try{await send(camera);}catch(error){pending=undefined;if(!closed)onError(error);}}}
 return {push(camera:Camera){if(closed)return;pending=camera;if(!running)running=drain().finally(()=>{running=undefined;});},async flush(){while(running)await running;},clear(){pending=undefined;},close(){closed=true;pending=undefined;}};
}
