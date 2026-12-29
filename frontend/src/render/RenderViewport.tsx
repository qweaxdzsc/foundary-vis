/** React薄视口：科学计算归服务端，浏览器只管理几何/图像、交互和资源生命周期。 */
import {useEffect,useRef,useState} from 'react';
import '@kitware/vtk.js/Rendering/Profiles/All';
import vtkGenericRenderWindow from '@kitware/vtk.js/Rendering/Misc/GenericRenderWindow';
import vtkSynchronizableRenderWindow from '@kitware/vtk.js/Rendering/Misc/SynchronizableRenderWindow';
import vtkRemoteView from '@kitware/vtk.js/Rendering/Misc/RemoteView';
import vtkInteractorStyleManipulator from '@kitware/vtk.js/Interaction/Style/InteractorStyleManipulator';
import vtkRotate from '@kitware/vtk.js/Interaction/Manipulators/MouseCameraTrackballRotateManipulator';
import vtkPan from '@kitware/vtk.js/Interaction/Manipulators/MouseCameraTrackballPanManipulator';
import vtkZoom from '@kitware/vtk.js/Interaction/Manipulators/MouseCameraTrackballZoomManipulator';
import type {VisClient} from '../api/client';
import type {Camera,Data,View,ViewMode} from '../api/types';
import type {CaptureSource} from './capture';
import {worldRay,hitPlaneHandle} from './interaction';
import {remoteGesture} from './gestures';
import {arrayBufferBytes,reconcileFullState,reconcileLights,hideLocalProbeLabels,restoreMarkerCameras,followMarkerCameras,bindMarkerLabels} from './synchronization';
import {openRenderConnection,renderErrorText} from './connection';
import {CameraLinks,latestCameraDelivery,cameraSignature} from './cameraLink';
export interface ProbeOverlayItem {id:string;name:string;position:[number,number,number];lines:{label:string;value:string}[];visible:boolean;labelVisible:boolean}
export interface RenderViewportProps {client:VisClient;sessionId:string;cameraLinks?:CameraLinks;view:View;mode:ViewMode;revision:number;presentationRevision?:number;interactionMode?:string;probes?:ProbeOverlayItem[];onCamera:(camera:Camera)=>void;onPick?:(value:Data)=>void;onReady?:()=>void;onRenderSettled?:(revision:number,presentationRevision?:number)=>void;onError?:(message:string)=>void;planeWidget?:Data;planeDragOwner?:string;onPlaneDrag?:(handle:string,start:number[][],end:number[][])=>Promise<void>;onPlaneHover?:(handle:string|null)=>void;onDraggingChange?:(value:boolean)=>void;onCaptureSource?:(value:CaptureSource|null)=>void}
/** vtk.js相机声明与服务端生成模型一致，两种渲染模式共用。 */
export function cameraDeclaration(camera:any):Camera{return {position:[...camera.getPosition()],focal_point:[...camera.getFocalPoint()],view_up:[...camera.getViewUp()],parallel_scale:camera.getParallelScale(),parallel_projection:camera.getParallelProjection(),clipping_range:[...camera.getClippingRange()],view_angle:camera.getViewAngle()};}
interface Drag {handle:string;ray:number[][];pending:number[][]|null;running:boolean;released:boolean;token:number;pointerId:number}
interface CameraGesture {token:number;authority:number}
/** 真正的视口组件；每项资源创建后立即登记幂等释放。 */
export function RenderViewport(props:RenderViewportProps){
 const node=useRef<HTMLDivElement>(null),overlayRef=useRef<HTMLDivElement>(null),runtime=useRef<any>(null),latest=useRef(props);latest.current=props;
 const [status,setStatus]=useState('connecting'),[error,setError]=useState(''),[retry,setRetry]=useState(0);
 const drag=useRef<Drag|null>(null),dragToken=useRef(0),hover=useRef<string|null>(null);
 const cameraToken=useRef(0),cameraGesture=useRef<CameraGesture|null>(null);
 const authorityKey=JSON.stringify([props.sessionId,props.view.id,props.mode,props.view.camera]);
 const cameraScope=JSON.stringify([props.sessionId,props.view.id,props.mode]);
 const cameraAuthority=useRef({key:authorityKey,scope:cameraScope,generation:0});
 if(cameraAuthority.current.key!==authorityKey){const echo=cameraAuthority.current.scope===cameraScope&&cameraGesture.current&&runtime.current?.isLiveEcho?.(props.view.camera);cameraAuthority.current={key:authorityKey,scope:cameraScope,generation:cameraAuthority.current.generation+(echo?0:1)};}
 /** 目标身份与预览可见性决定手势归属；同一目标正常更新几何不会取消拖动。 */
 const dragScope=JSON.stringify([props.sessionId,props.view.id,props.mode,props.planeDragOwner,!!props.planeWidget?.visible]);
 const dragAuthority=useRef({key:dragScope,client:props.client});
 if(dragAuthority.current.key!==dragScope||dragAuthority.current.client!==props.client){dragToken.current++;dragAuthority.current={key:dragScope,client:props.client};}
 useEffect(()=>{if(!props.planeWidget?.visible)hover.current=null;cancelDrag();},[props.client,dragScope]);
 /** 仅真实输入开启相机交互，渲染/首帧引发的动画结束不能伪装成用户相机命令。 */
 function beginCameraGesture(){if(status==='ready'&&!drag.current)cameraGesture.current={token:++cameraToken.current,authority:cameraAuthority.current.generation};}
 function invalidateCameraGesture(){cameraToken.current++;cameraGesture.current=null;runtime.current?.cancelCameraDelivery?.();runtime.current?.clearLiveHistory?.();}
 useEffect(()=>{
  let disposed=false,ready=false;const controller=new AbortController(),releases:(()=>void)[]=[];
  setStatus('connecting');setError('');
  invalidateCameraGesture();
  /** 已卸载时新完成的异步装配立即释放，绝不落入无主资源。 */
  function own(release:()=>void){let released=false;const once=()=>{if(!released){released=true;release();}};if(disposed)once();else releases.push(once);return once;}
  function report(exception:unknown){if(!disposed){const message=renderErrorText(exception);setError(message);setStatus('failed');latest.current.onError?.(message);}}
  function markReady(){if(!disposed){setStatus('ready');if(!ready){ready=true;latest.current.onReady?.();}}}
  /** 工具栏/其他窗口的新意图在请求完成前即使尚未回写props，也先使旧相机回读失效。 */
  const outsideIntent=(event:Event)=>{if(event.target instanceof Node&&!node.current?.parentElement?.contains(event.target))invalidateCameraGesture();};
  document.addEventListener('pointerdown',outsideIntent,true);document.addEventListener('click',outsideIntent,true);document.addEventListener('keydown',outsideIntent,true);
  own(()=>{document.removeEventListener('pointerdown',outsideIntent,true);document.removeEventListener('click',outsideIntent,true);document.removeEventListener('keydown',outsideIntent,true);});
  /** 装配一项业务视图，所有await都检查本组件生命周期。 */
  async function start(){
   const details=await props.client.connectRender(props.sessionId,props.view.id,props.mode);if(disposed)return;
   const link=await openRenderConnection(props.client,details,message=>{if(!disposed){setError(message);setStatus('lost');latest.current.onError?.(message);}},controller.signal);own(link.close);if(disposed)return;
   const {session}=link;const livePoses=new Set<string>();
   /** HTTP回读可能落后于本页已绘制的帧；自身/联动回音不能取消正在继续的真实手势。 */
   const rememberCamera=(camera:Camera)=>{livePoses.add(cameraSignature(camera));if(livePoses.size>128)livePoses.delete(livePoses.values().next().value!);};
   const isLiveEcho=(camera:Camera)=>livePoses.has(cameraSignature(camera));
   let view:any,update:()=>Promise<void>,configureInteraction:()=>void=()=>{};
   if(props.mode==='local'){
    view=vtkGenericRenderWindow.newInstance({listenWindowResize:false});view.setContainer(node.current);
    const rw=view.getRenderWindow();rw.removeRenderer(view.getRenderer());
    // 同一view快速Local/Remote往返时旧同步可能仍在结算；实例独占context，旧清理不能清除新窗口缓存。
    const contextName=`${props.sessionId}-${props.view.id}-${retry}-${crypto.randomUUID()}`,sync:any=vtkSynchronizableRenderWindow.decorate(rw,contextName),context=vtkSynchronizableRenderWindow.getSynchronizerContext(contextName);
    const pendingSynchronizations=new Set<Promise<unknown>>();
    // vtk.js在数组同步结束的内部回调中先render再resolve；提前删除GL窗口会使迟到回调访问已清空的renderable。
    // 卸载立即解绑输入并停止交互，在途同步结算后再释放其仍会使用的缓存和GPU窗口。
    own(()=>{view.setContainer(null);view.getInteractor().delete();const destroy=()=>{context.emptyCachedArrays();context.emptyCachedInstances();vtkSynchronizableRenderWindow.clearSynchronizerContext(contextName);view.delete();rw.delete();};if(pendingSynchronizations.size)void Promise.allSettled([...pendingSynchronizations]).then(destroy);else destroy();});
    context.setFetchArrayFunction(async(hash:string)=>{if(disposed)throw new Error('viewport_disposed');const data=await session.call('viewport.geometry.array.get',[hash,true]);if(disposed)throw new Error('viewport_disposed');return arrayBufferBytes(data) as ArrayBuffer;});
    let rendering=false,requested=false,synchronizationRevision=0,interacting=false,livePose:Camera|undefined,lastLivePose='';
    /** 将可见 Probe 的 3D 锚点实时投影到当前 LocalView 像素坐标，旋转缩放时标注始终清晰贴合。 */
    const syncProbeOverlays=()=>{
     const host=overlayRef.current,canvasHost=node.current;
     if(!host||!canvasHost)return;
     const items=(latest.current.probes||[]).filter(item=>item.visible&&item.labelVisible);
     const renderer=rw.getRenderers().find((r:any)=>r.getLayer()===0),gl=rw.getViews()[0];
     const box=canvasHost.getBoundingClientRect();
     const size=gl?.getSize?.()||[0,0];
     const elements=host.querySelectorAll<HTMLElement>('[data-probe-id]');
     if(!renderer||!gl||!size[0]||!size[1]||!box.width||!box.height||!items.length){
      elements.forEach(el=>{el.style.display='none';});
      return;
     }
     const byId=new Map(items.map(item=>[item.id,item]));
     elements.forEach(el=>{
      const item=byId.get(el.dataset.probeId||'');
      if(!item){el.style.display='none';return;}
      const [dx,dy,dz]=gl.worldToDisplay(item.position[0],item.position[1],item.position[2],renderer);
      if(!Number.isFinite(dx)||!Number.isFinite(dy)||!Number.isFinite(dz)||dz<0||dz>1){
       el.style.display='none';return;
      }
      const px=(dx/size[0])*box.width,py=(1-dy/size[1])*box.height;
      if(px<-40||px>box.width+40||py<-40||py>box.height+40){el.style.display='none';return;}
      const clampedX=Math.max(12,Math.min(box.width-12,px));
      const clampedY=Math.max(12,Math.min(box.height-12,py));
      const flipX=clampedX>box.width*0.68,flipY=clampedY<box.height*0.24;
      el.style.display='block';
      el.style.left=`${clampedX.toFixed(1)}px`;
      el.style.top=`${clampedY.toFixed(1)}px`;
      el.dataset.alignX=flipX?'left':'right';
      el.dataset.alignY=flipY?'down':'up';
     });
    };
    /** 只同步相机显示副本，不触碰科学场景；几何回包不得覆盖正在联动的姿态。 */
    const applyCamera=(camera:Camera)=>{rememberCamera(camera);livePose=camera;const renderer=rw.getRenderers().find((r:any)=>r.getLayer()===0);renderer?.getActiveCamera().set({position:camera.position,focalPoint:camera.focal_point,viewUp:camera.view_up,parallelScale:camera.parallel_scale,parallelProjection:camera.parallel_projection,clippingRange:camera.clipping_range,viewAngle:camera.view_angle});followMarkerCameras(rw);rw.render();syncProbeOverlays();};
    const delivery=latestCameraDelivery(camera=>{const task=session.call('viewport.camera.pose',[details.render_window_id,camera,latest.current.cameraLinks?.origin||'']);return props.client.trackRendering?props.client.trackRendering(task):task;},report);own(()=>delivery.close());
    /** 同帧更新本地联动视口，网络只交付最新完整姿态给远程窗口和统一后端。 */
    const liveCamera=()=>{const gesture=cameraGesture.current,links=latest.current.cameraLinks;if(!gesture||gesture.token!==cameraToken.current||gesture.authority!==cameraAuthority.current.generation||!links?.linked(props.view.id))return;const renderer=rw.getRenderers().find((r:any)=>r.getLayer()===0);if(renderer){const camera=cameraDeclaration(renderer.getActiveCamera()),key=JSON.stringify(camera);if(key===lastLivePose)return;lastLivePose=key;rememberCamera(camera);livePose=camera;links.move(props.view.id,camera);delivery.push(camera);}};
    /** 完整状态用于启动与恢复，补删除并给同步器单调代次；不把mtime0误当永久相同。 */
    update=async()=>{if(disposed)return;if(rendering){requested=true;return;}rendering=true;const targetRev=latest.current.revision,targetPresRev=latest.current.presentationRevision;try{const state=await session.call('viewport.geometry.view.get.state',[details.render_window_id,true]);if(disposed)return;const pending=Promise.resolve(sync.synchronize({...reconcileFullState(state,rw,context),mtime:++synchronizationRevision}));pendingSynchronizations.add(pending);try{await pending;}finally{pendingSynchronizations.delete(pending);}if(disposed)return;reconcileLights(state,context);hideLocalProbeLabels(state,context,true);restoreMarkerCameras(state,context);bindMarkerLabels(state,context,rw);view.resize();const camera=livePose||latest.current.view.camera;if(camera&&!interacting){const renderer=rw.getRenderers().find((r:any)=>r.getLayer()===0);renderer?.getActiveCamera().set({position:camera.position,focalPoint:camera.focal_point,viewUp:camera.view_up,parallelScale:camera.parallel_scale,parallelProjection:camera.parallel_projection,...(camera.clipping_range?{clippingRange:camera.clipping_range}:{}),...(camera.view_angle?{viewAngle:camera.view_angle}:{})});}followMarkerCameras(rw);rw.render();syncProbeOverlays();markReady();if(!disposed)latest.current.onRenderSettled?.(targetRev,targetPresRev);}finally{rendering=false;if(requested&&!disposed){requested=false;void update().catch(report);}}};
    let interactionRelease=()=>{};own(()=>{view.getInteractor().setInteractorStyle(null);interactionRelease();});
    /** 左键模式真实映射至VTK操纵器，中键/右键/滚轮沿用VTK标准。 */
    configureInteraction=()=>{view.getInteractor().setInteractorStyle(null);interactionRelease();const style=vtkInteractorStyleManipulator.newInstance(),mode=latest.current.interactionMode||'rotate',controls:any[]=[];const add=(factory:any,settings:Data)=>{const item=factory.newInstance(settings);controls.push(item);style.addMouseManipulator(item);};if(mode!=='select')add(mode==='pan'?vtkPan:mode==='zoom'?vtkZoom:vtkRotate,{button:1});add(vtkPan,{button:2});add(vtkZoom,{button:3});add(vtkZoom,{dragEnabled:false,scrollEnabled:true});const renderer=rw.getRenderers().find((r:any)=>r.getLayer()===0);if(renderer)style.setCenterOfRotation(renderer.getActiveCamera().getFocalPoint());view.getInteractor().setInteractorStyle(style);interactionRelease=()=>{controls.forEach(item=>item.delete());style.delete();};};
    const subscription=session.subscribe('viewport.geometry.view.subscription',(values:any[])=>{if(String(values[0]?.id)===String(details.render_window_id))void update().catch(report);});own(()=>{void subscription.promise.then((actual:any)=>session.unsubscribe(actual)).catch(()=>{});});
    await subscription.promise;if(disposed)return;own(()=>{void session.call('viewport.geometry.view.observer.remove',[details.render_window_id]).catch(()=>{});});await session.call('viewport.geometry.view.observer.add',[details.render_window_id]);if(disposed)return;
    own(view.getInteractor().onStartAnimation(()=>{interacting=!!cameraGesture.current;}).unsubscribe);
    /** 方向标记跟随浏览器实际相机，不等服务器回写后才跳转。 */
    own(view.getInteractor().onAnimation(()=>{followMarkerCameras(rw);syncProbeOverlays();liveCamera();}).unsubscribe);
    own(view.getInteractor().onEndAnimation(()=>{liveCamera();syncProbeOverlays();interacting=false;const gesture=cameraGesture.current;cameraGesture.current=null;const renderer=rw.getRenderers().find((r:any)=>r.getLayer()===0);if(!renderer||disposed||!gesture||gesture.token!==cameraToken.current||gesture.authority!==cameraAuthority.current.generation)return;const camera=cameraDeclaration(renderer.getActiveCamera());if(!latest.current.cameraLinks?.linked(props.view.id)){latest.current.onCamera(camera);return;}void delivery.flush().then(()=>{if(!disposed&&gesture.token===cameraToken.current&&gesture.authority===cameraAuthority.current.generation)latest.current.onCamera(camera);});}).unsubscribe);
    runtime.current={view,details,update,configureInteraction,syncProbeOverlays,isLiveEcho,clearLiveHistory:()=>livePoses.clear(),applyCamera,cancelCameraDelivery:()=>delivery.clear(),clearLiveCamera:(camera?:Camera)=>{if(!camera||!isLiveEcho(camera))livePose=undefined;}};own(()=>{runtime.current=null;});if(props.cameraLinks)own(props.cameraLinks.register(props.view.id,applyCamera));configureInteraction();await update();if(disposed)return;
    latest.current.onCaptureSource?.({canvas:view.getRenderWindow().getViews()[0].getCanvas(),image:()=>null,requestFrame:()=>{if(!disposed)rw.render();}});
   }else{
    const stream=link.connection.getImageStream().createViewStream(details.render_window_id);let streamOwnedByView=false;own(()=>{if(!streamOwnedByView)stream.delete();});
    view=vtkRemoteView.newInstance({rpcWheelEvent:'viewport.mouse.zoom.wheel'});own(()=>{view.setContainer(null);view.delete();});
    const frameTimeout=setTimeout(()=>{if(!ready)report(new Error('未收到远程渲染首帧，请重新连接'));},15000);own(()=>clearTimeout(frameTimeout));
    const imageSubscription=stream.onImageReady(()=>{clearTimeout(frameTimeout);markReady();if(!disposed)latest.current.onRenderSettled?.(latest.current.revision,latest.current.presentationRevision);});own(imageSubscription.unsubscribe);
    view.setSession({call:(method:string,args:any[])=>!ready&&method.startsWith('viewport.mouse.')?Promise.resolve(undefined):session.call(method,method==='viewport.mouse.interaction'?[remoteGesture(args[0],latest.current.interactionMode||'rotate')]:args)});view.setViewStream(stream);streamOwnedByView=true;view.setViewId(details.render_window_id);view.setContainer(node.current);view.resize();view.render();
    const ended=view.getInteractor().onEndAnimation(()=>{const gesture=cameraGesture.current;cameraGesture.current=null;if(!gesture||disposed||!ready)return;const authority=cameraAuthority.current.generation;void props.client.state(props.sessionId).then(value=>{if(disposed||gesture.token!==cameraToken.current||authority!==cameraAuthority.current.generation)return;const target=value.snapshot.spec.views.find(item=>item.id===props.view.id);if(target?.camera)latest.current.onCamera(target.camera);}).catch(exception=>{if(!disposed&&gesture.token===cameraToken.current&&authority===cameraAuthority.current.generation)report(exception);});});own(ended.unsubscribe);
    update=async()=>{if(!disposed)view.render();};runtime.current={view,details,update,configureInteraction,isLiveEcho,clearLiveHistory:()=>livePoses.clear()};own(()=>{runtime.current=null;});
    latest.current.onCaptureSource?.({canvas:view.getCanvasElement(),image:()=>node.current?.querySelector('img')||null});
   }
   // 远程鼠标直接修改服务端共享相机；源窗口接收后只更新其他本地显示副本。
   // 本页Local发送的回音跳过，避免网络旧帧倒盖已即时显示的新帧。
   const cameras=session.subscribe('viewport.camera.subscription',(values:any[])=>{const message=values[0];if(disposed||!message||message.view_id!==props.view.id||message.origin===latest.current.cameraLinks?.origin)return;rememberCamera(message.camera);runtime.current?.applyCamera?.(message.camera);latest.current.cameraLinks?.move(props.view.id,message.camera);});
   own(()=>{void cameras.promise.then((actual:any)=>session.unsubscribe(actual)).catch(()=>{});});await cameras.promise;if(disposed)return;
   own(()=>latest.current.onCaptureSource?.(null));if(disposed)return;
   let animationFrame=0,lastSize='';
   /** 非零尺寸去重并节流到动画帧；local仍把真实尺寸交给服务重排注记。 */
   const resized=()=>{cancelAnimationFrame(animationFrame);animationFrame=requestAnimationFrame(()=>{if(disposed||!node.current)return;const box=node.current.getBoundingClientRect();if(box.width<=0||box.height<=0){lastSize='';return;}const width=Math.max(1,Math.floor(box.width*(props.mode==='local'?devicePixelRatio||1:1))),height=Math.max(1,Math.floor(box.height*(props.mode==='local'?devicePixelRatio||1:1))),size=`${width}:${height}`;if(size===lastSize)return;lastSize=size;view.resize();if(props.mode==='local')void session.call('viewport.image.push.original.size',[details.render_window_id,width,height]).then(()=>update()).catch(report);});};
   const observer=new ResizeObserver(resized);observer.observe(node.current!);own(()=>{observer.disconnect();cancelAnimationFrame(animationFrame);});resized();
  }
  void start().catch(report);
  return()=>{disposed=true;controller.abort();invalidateCameraGesture();dragToken.current++;drag.current=null;latest.current.onDraggingChange?.(false);for(const release of releases.reverse()){try{release();}catch{/* 其余资源仍应继续释放。 */}}};
 },[props.client,props.sessionId,props.view.id,props.mode,retry]);
 useEffect(()=>{runtime.current?.clearLiveCamera?.(props.view.camera);},[JSON.stringify(props.view.camera)]);
 useEffect(()=>{const value=runtime.current;if(value)void value.update().catch((exception:Error)=>{setError(exception.message);setStatus('failed');});},[props.revision,props.presentationRevision,JSON.stringify(props.view.camera)]);
 useEffect(()=>{runtime.current?.configureInteraction();},[props.interactionMode]);
 useEffect(()=>{runtime.current?.syncProbeOverlays?.();},[props.probes]);
 /** 实际视口投影为世界射线，远程模式使用同一个规范相机。 */
 function rayAt(event:{clientX:number;clientY:number}){if(!node.current)return null;const box=node.current.getBoundingClientRect(),x=(event.clientX-box.left)/box.width,y=1-(event.clientY-box.top)/box.height,view=runtime.current?.view;if(props.mode==='local'&&view){const rw=view.getRenderWindow(),renderer=rw.getRenderers().find((r:any)=>r.getLayer()===0),gl=rw.getViews()[0],size=gl.getSize();if(renderer)return [Array.from(gl.displayToWorld(x*size[0],y*size[1],0,renderer)) as number[],Array.from(gl.displayToWorld(x*size[0],y*size[1],1,renderer)) as number[]];}return props.view.camera?worldRay(props.view.camera,x,y,box.width/box.height):null;}
 function pick(event:React.MouseEvent){if(props.interactionMode!=='select'||!node.current||drag.current)return;const box=node.current.getBoundingClientRect();props.onPick?.({x:(event.clientX-box.left)/box.width,y:1-(event.clientY-box.top)/box.height,width:box.width,height:box.height,ray:rayAt(event)});}
 /** 六手柄命中排斥相机；同一个拖动只保留最新未处理落点并串行交付。 */
 function pointerDown(event:React.PointerEvent){if(drag.current){event.preventDefault();event.stopPropagation();return;}const ray=props.planeWidget?.visible?rayAt(event):null,handle=ray?hitPlaneHandle(props.planeWidget?.hit_geometry||{},ray):null;if(!handle){if(props.interactionMode==='select'&&event.button===0)event.stopPropagation();else beginCameraGesture();return;}invalidateCameraGesture();event.preventDefault();event.stopPropagation();event.currentTarget.setPointerCapture(event.pointerId);drag.current={handle,ray:ray!,pending:null,running:false,released:false,token:++dragToken.current,pointerId:event.pointerId};props.onDraggingChange?.(true);}
 /** 每次派发及回执都属于同一个尚有效的预览，旧成功和旧拒绝均不得影响新目标。 */
 function isCurrentDrag(value:Drag){return drag.current===value&&value.token===dragToken.current&&!!latest.current.planeWidget?.visible;}
 async function flushDrag(value:Drag){
  if(value.running||!isCurrentDrag(value))return;value.running=true;
  try{while(value.pending&&isCurrentDrag(value)){const end=value.pending,start=value.ray;value.pending=null;await latest.current.onPlaneDrag?.(value.handle,start,end);if(!isCurrentDrag(value))break;value.ray=end;}}
  catch(exception){if(isCurrentDrag(value)){cancelDrag();latest.current.onError?.((exception as Error).message);}}
  finally{value.running=false;if(value.released&&drag.current===value){drag.current=null;latest.current.onDraggingChange?.(false);}}
 }
 function pointerMove(event:React.PointerEvent){const value=drag.current,ray=rayAt(event);if(value){event.preventDefault();event.stopPropagation();if(!value.released&&ray){value.pending=ray;void flushDrag(value);}return;}if(cameraGesture.current)return;const handle=props.planeWidget?.visible&&ray?hitPlaneHandle(props.planeWidget.hit_geometry||{},ray):null;if(handle!==hover.current){hover.current=handle;latest.current.onPlaneHover?.(handle);}(event.currentTarget as HTMLElement).style.cursor=handle?'grab':props.interactionMode==='select'?'crosshair':'default';}
 function pointerUp(event:React.PointerEvent){const value=drag.current;if(!value||value.released)return;event.preventDefault();event.stopPropagation();value.pending=rayAt(event);value.released=true;if(event.currentTarget.hasPointerCapture(event.pointerId))event.currentTarget.releasePointerCapture(event.pointerId);void flushDrag(value);}
 function cancelDrag(){invalidateCameraGesture();hover.current=null;dragToken.current++;const value=drag.current;drag.current=null;if(value){value.pending=null;const target=node.current?.parentElement;if(target?.hasPointerCapture(value.pointerId))target.releasePointerCapture(value.pointerId);}latest.current.onDraggingChange?.(false);}
 const visibleProbes=props.mode==='local'?(props.probes||[]).filter(item=>item.visible&&item.labelVisible):[];
 return <div className="vis-render" data-testid={`viewport-${props.view.id}`} data-mode={props.mode} data-render-status={status} onClick={pick} onPointerDownCapture={pointerDown} onPointerMoveCapture={pointerMove} onPointerUpCapture={pointerUp} onLostPointerCapture={()=>{if(drag.current&&!drag.current.released)cancelDrag();}} onBlur={cancelDrag} onWheelCapture={event=>{if(drag.current){event.preventDefault();event.stopPropagation();}else beginCameraGesture();}} onMouseDownCapture={event=>{if(drag.current||props.interactionMode==='select'){event.preventDefault();event.stopPropagation();}}}><div ref={node} className="vis-render-canvas"/>{visibleProbes.length>0&&<div ref={overlayRef} className="vis-probe-overlay" aria-label="Probe 数值标注">{visibleProbes.map(item=><div key={item.id} className="vis-probe-anchor" data-probe-id={item.id} style={{display:'none'}}><span className="vis-probe-dot" aria-hidden="true"/><div className="vis-probe-card"><strong className="vis-probe-title">{item.name}</strong>{item.lines.map((line,idx)=><div key={`${line.label}-${idx}`} className="vis-probe-row"><span>{line.label}</span><code>{line.value}</code></div>)}</div></div>)}</div>}{status!=='ready'&&<div className="vis-render-status" role={error?'alert':'status'}>{error||'正在连接真实VTK视口…'}{error&&<button onClick={()=>setRetry(value=>value+1)}>重新连接</button>}</div>}</div>;
}
/** 本地与远程公共组件共用实现和生命周期。 */
export function LocalView(props:Omit<RenderViewportProps,'mode'>){return <RenderViewport {...props} mode="local"/>;}
export function RemoteView(props:Omit<RenderViewportProps,'mode'>){return <RenderViewport {...props} mode="remote"/>;}
