/** WSLink二进制附件和完整VTK声明的边界适配，不重新计算科学数据。 */
/** MessagePack返回Uint8Array时必须按底层字节解释浮点数组，不能逐字节数值转换。 */
export function arrayBufferBytes(data:unknown):unknown{if(ArrayBuffer.isView(data))return data.buffer.slice(data.byteOffset,data.byteOffset+data.byteLength);return data;}
/** vtk.js按全局ID只初始化相机一次；新Local上下文仍须采用本次声明的方向标记投影，不能清除其他窗口的全局缓存。 */
export function restoreMarkerCameras(state:any,context:any){for(const renderer of state.dependencies||[]){if(renderer.properties?.layer!==2)continue;for(const camera of renderer.dependencies||[]){if(camera.type==='vtkCamera'||camera.type==='vtkOpenGLCamera')context.getInstance(camera.id)?.set(camera.properties||{});}}}
interface MarkerLabel {actor:any;camera:any;anchor:number[];basis:number[]}
const markerLabels=new WeakMap<object,MarkerLabel[]>();
/** 将后端字母几何绑定到本视口；不修改场景，也不使用全局相机ID缓存。 */
export function bindMarkerLabels(state:any,context:any,window:object){
 const labels:MarkerLabel[]=[];
 for(const renderer of state.dependencies||[]){
  if(renderer.properties?.layer!==2)continue;
  const cameraState=(renderer.dependencies||[]).find((item:any)=>['vtkCamera','vtkOpenGLCamera'].includes(item.type));
  const camera=cameraState&&context.getInstance(cameraState.id);
  if(!camera)continue;
  for(const label of renderer.orientationLabels||[]){const actor=context.getInstance(label.id);if(actor?.setUserMatrix)labels.push({actor,camera,anchor:label.anchor,basis:label.basis});}
 }
 markerLabels.set(window,labels);
}
/** 单位叉积构成相机正交基，避免ViewUp误差使文字倾斜或缩放。 */
function crossUnit(a:number[],b:number[]){const c=[a[1]*b[2]-a[2]*b[1],a[2]*b[0]-a[0]*b[2],a[0]*b[1]-a[1]*b[0]],n=Math.hypot(...c)||1;return c.map(x=>x/n);}
/** 字母已按服务端相机烘焙；围绕各轴锚点补相对旋转，文字在本地轨道动画中始终朝向屏幕。 */
function faceMarkerLabels(window:object){
 for(const {actor,camera,anchor,basis} of markerLabels.get(window)||[]){
  const p=camera.getPosition(),f=camera.getFocalPoint(),n=p.map((v:number,i:number)=>v-f[i]),length=Math.hypot(...n)||1;
  const normal=n.map((v:number)=>v/length),right=crossUnit(camera.getViewUp(),normal),up=crossUnit(normal,right),current=[...right,...up,...normal];
  const matrix=new Float64Array(16);matrix[15]=1;
  for(let col=0;col<3;col++)for(let row=0;row<3;row++)for(let k=0;k<3;k++)matrix[col*4+row]+=current[k*3+row]*basis[k*3+col];
  for(let row=0;row<3;row++)matrix[12+row]=anchor[row]-anchor.reduce((sum:number,x:number,col:number)=>sum+matrix[col*4+row]*x,0);
  actor.setUserMatrix(matrix);
 }
}
/** 方向轴只跟随主相机朝向，保持独立投影与安全观察距离，不受科学场景缩放影响。 */
export function followMarkerCameras(renderWindow:any){
 const renderers=renderWindow.getRenderers(),main=renderers.find((renderer:any)=>renderer.getLayer()===0),axes=renderers.filter((renderer:any)=>renderer.getLayer()===2);
 if(!main||!axes.length)return;
 const camera=main.getActiveCamera(),position=camera.getPosition(),focal=camera.getFocalPoint(),direction=position.map((value:number,index:number)=>value-focal[index]),length=Math.hypot(...direction);
 if(!length)return;
 for(const renderer of axes){
  const target=renderer.getActiveCamera(),p=target.getPosition(),f=target.getFocalPoint();
  // 单位XYZ轴和文字不能落到相机内部；平行投影下距离不改变标记尺寸。
  const distance=Math.max(3,Math.hypot(...p.map((value:number,index:number)=>value-f[index])));
  target.setPosition(...direction.map((value:number)=>value/length*distance));target.setFocalPoint(0,0,0);target.setViewUp(...camera.getViewUp());
 }
 faceMarkerLabels(renderWindow);
}
/** 完整声明没有增量删除指令，补齐当前客户端已知对象和灯光的移除，避免附件renderer/actor/light残留。 */
export function reconcileFullState(state:any,renderWindow:any,context:any){
 const reference=(id:string)=>`instance:\${${id}}`;
 const currentRenderers=renderWindow.getRenderers();
 const rendererIds=new Set((state.dependencies||[]).map((item:any)=>item.id));
 const calls=[...(state.calls||[])];
 for(const renderer of currentRenderers){const id=context.getInstanceId(renderer);if(id&&!rendererIds.has(id))calls.push(['removeRenderer',[reference(id)]]);}
 const dependencies=(state.dependencies||[]).map((item:any)=>{
  const renderer=context.getInstance(item.id);
  if(!renderer?.getViewProps)return item;
  const ids=new Set((item.dependencies||[]).map((child:any)=>child.id));
  const propRemovals=renderer.getViewProps().map((prop:any)=>context.getInstanceId(prop)).filter((id:string)=>id&&!ids.has(id)).map((id:string)=>['removeViewProp',[reference(id)]]);
  const lightRemovals=(renderer.getLights?.()||[]).map((light:any)=>context.getInstanceId(light)).filter((id:string)=>id&&!ids.has(id)).map((id:string)=>['removeLight',[reference(id)]]);
  return {...item,calls:[...(item.calls||[]),...propRemovals,...lightRemovals]};
 });
 return {...state,calls,dependencies};
}
/** 同步后清理未登记的自动补灯与历史移位灯光，确保多窗口切换后每个渲染器只保留后端声明的灯组。 */
export function reconcileLights(state:any,context:any){
 for(const item of state.dependencies||[]){
  const renderer=context.getInstance(item.id);
  if(!renderer?.getLights)continue;
  const expected=new Set((item.dependencies||[]).filter((child:any)=>child.type==='vtkLight'||child.type==='vtkOpenGLLight'||child.type==='vtkPVLight').map((child:any)=>child.id));
  const autoLight=item.properties?.automaticLightCreation;
  if(typeof autoLight==='boolean')renderer.setAutomaticLightCreation?.(autoLight);
  if(!expected.size&&autoLight!==false)continue;
  for(const light of [...renderer.getLights()]){
   const id=context.getInstanceId(light);
   if(!id||!expected.has(id))renderer.removeLight(light);
  }
 }
}
/** LocalView 用高清实时投影卡片显示 Probe 数值，隐藏后端低清 3D 矢量文字几何避免重叠。 */
export function hideLocalProbeLabels(state:any,context:any,hidden:boolean){
 for(const item of state.dependencies||[]){
  if(item.properties?.layer!==1||!Array.isArray(item.probeLabelIds))continue;
  for(const id of item.probeLabelIds){
   const actor=context.getInstance(id);
   if(actor?.setVisibility)actor.setVisibility(!hidden);
  }
 }
}
