/** 验证真实传输字节及完整声明删除；防止有握手却无图和错误尺度。 */
import {describe,it,expect} from 'vitest';
import vtkCamera from '@kitware/vtk.js/Rendering/Core/Camera';
import vtkActor from '@kitware/vtk.js/Rendering/Core/Actor';
import vtkObjectManager from '@kitware/vtk.js/Rendering/Misc/SynchronizableRenderWindow/ObjectManager';
import {arrayBufferBytes,reconcileFullState,restoreMarkerCameras,followMarkerCameras,bindMarkerLabels} from '../src/render/synchronization';
describe('几何同步边界',()=>{
 it('真实vtk.js文字围绕轴端跟随相机，重绑定和多窗口互不污染',()=>{
  const main=vtkCamera.newInstance(),axis=vtkCamera.newInstance(),actor=vtkActor.newInstance(),other=vtkActor.newInstance();
  const window={getRenderers:()=>[{getLayer:()=>0,getActiveCamera:()=>main},{getLayer:()=>2,getActiveCamera:()=>axis}]},second={};
  const state={dependencies:[{properties:{layer:2},dependencies:[{id:'camera',type:'vtkCamera'}],orientationLabels:[{id:'label',anchor:[1,0,0],basis:[1,0,0,0,1,0,0,0,1]}]}]};
  try{
   bindMarkerLabels(state,{getInstance:(id:string)=>id==='camera'?axis:actor},window);
   bindMarkerLabels(state,{getInstance:(id:string)=>id==='camera'?axis:other},second);
   main.setPosition(10,0,0);main.setFocalPoint(0,0,0);main.setViewUp(0,1,0);followMarkerCameras(window);
   const m=actor.getUserMatrix()!;
   // 当前屏幕右/上/法向为-Z/+Y/+X，锚点(1,0,0)必须保持不动。
   expect([...m.slice(0,3)]).toEqual([0,0,-1]);expect([...m.slice(4,7)]).toEqual([0,1,0]);expect([...m.slice(8,11)]).toEqual([1,0,0]);
   expect([m[0]+m[12],m[1]+m[13],m[2]+m[14]]).toEqual([1,0,0]);expect([...other.getUserMatrix()!]).toEqual([1,0,0,0,0,1,0,0,0,0,1,0,0,0,0,1]);
   bindMarkerLabels({dependencies:[]},{},window);main.setPosition(0,0,10);followMarkerCameras(window);expect(actor.getUserMatrix()).toEqual(m);
  }finally{main.delete();axis.delete();actor.delete();other.delete();}
 });
 it('真实vtk.js同ID相机重建会跳过初始化，方向标记恢复本次声明且不碰主相机',async()=>{const id='lic-axis-regression',properties={position:[0,0,20],focalPoint:[0,0,0],viewUp:[0,1,0],parallelProjection:true,parallelScale:1.4,clippingRange:[.01,1000.01]},first=vtkCamera.newInstance(),second=vtkCamera.newInstance(),main=vtkCamera.newInstance(),context={start(){},end(){},getInstance:(key:string)=>key===id?second:main},camera={id,type:'vtkCamera',properties};try{await vtkObjectManager.update('vtkCamera',first,camera as any,context as any);await vtkObjectManager.update('vtkCamera',second,camera as any,context as any);expect(first.getParallelProjection()).toBe(true);expect(second.getParallelProjection()).toBe(false);const before=main.getPosition().slice();restoreMarkerCameras({dependencies:[{properties:{layer:0},dependencies:[{id:'main',type:'vtkCamera',properties}]},{properties:{layer:2},dependencies:[camera]}]},context);expect(second.getParallelProjection()).toBe(true);expect(second.getParallelScale()).toBe(1.4);expect(second.getPosition()).toEqual([0,0,20]);expect(main.getPosition()).toEqual(before);}finally{(vtkObjectManager.clearOneTimeUpdaters as (...ids:string[])=>void)(id);first.delete();second.delete();main.delete();}});
 it('首帧和动画复用方向同步，保持平行投影、轴尺寸与独立距离并支持平移焦点',()=>{const main=vtkCamera.newInstance({position:[13,24,30],focalPoint:[10,20,30],viewUp:[0,0,1]}),axis=vtkCamera.newInstance({position:[0,0,10],parallelProjection:true,parallelScale:1.4}),window={getRenderers:()=>[{getLayer:()=>0,getActiveCamera:()=>main},{getLayer:()=>2,getActiveCamera:()=>axis}]};try{followMarkerCameras(window);expect(axis.getPosition()).toEqual([6,8,0]);expect(axis.getViewUp()).toEqual([0,0,1]);expect(axis.getParallelProjection()).toBe(true);expect(axis.getParallelScale()).toBe(1.4);main.setPosition(10,20,30.1);followMarkerCameras(window);expect(axis.getPosition()).toEqual([0,0,10]);expect(main.getPosition()).toEqual([10,20,30.1]);axis.setPosition(0,0,1);followMarkerCameras(window);expect(axis.getPosition()).toEqual([0,0,3]);}finally{main.delete();axis.delete();}});
 it('按原始字节还原Float64坐标，保留偏移子视图',()=>{const values=new Float64Array([-1.5,.25,10]);const payload=new Uint8Array(values.buffer);expect(Array.from(new Float64Array(arrayBufferBytes(payload) as ArrayBuffer))).toEqual([-1.5,.25,10]);const outer=new Uint8Array(payload.length+8);outer.set(payload,4);expect(Array.from(new Float64Array(arrayBufferBytes(outer.subarray(4,4+payload.length)) as ArrayBuffer))).toEqual([-1.5,.25,10]);});
 it('完整状态删除旧overlay和已隐藏actor，不积累旧几何',()=>{const removed={},kept={},oldActor={},currentActor={};const ids=new Map<any,string>([[removed,'old-overlay'],[kept,'main'],[oldActor,'old-actor'],[currentActor,'new-actor']]);const renderer={getViewProps:()=>[oldActor,currentActor]};const context={getInstanceId:(obj:any)=>ids.get(obj),getInstance:(id:string)=>id==='main'?renderer:undefined};const state={id:1,calls:[['addRenderer',['instance:${main}']]],dependencies:[{id:'main',type:'vtkRenderer',calls:[['addViewProp',['instance:${new-actor}']]],dependencies:[{id:'new-actor'}]}]};const next=reconcileFullState(state,{getRenderers:()=>[removed,kept]},context);expect(next.calls).toContainEqual(['removeRenderer',['instance:${old-overlay}']]);expect(next.dependencies[0].calls).toContainEqual(['removeViewProp',['instance:${old-actor}']]);expect(JSON.stringify(next)).not.toContain('removeViewProp","[instance:${new-actor}');expect(state.calls).toHaveLength(1);});
});
