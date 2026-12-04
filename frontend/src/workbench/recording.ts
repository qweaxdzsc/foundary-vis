/** 录制实际视口媒体，所有轨道和动画在结束、取消或初始化失败时释放。 */
import type {CaptureSource} from '../render/capture';
export interface Recording {stop:()=>void;cancel:()=>void}
/** 合成真实canvas与远程图像，AbortSignal覆盖尚未完成的video.play。 */
export async function startRecording(capture:CaptureSource,onComplete:(blob:Blob)=>Promise<void>,onError:(message:string)=>void,signal?:AbortSignal):Promise<Recording>{
 if(signal?.aborted)throw new DOMException('录制已取消','AbortError');
 if(typeof MediaRecorder==='undefined'||!MediaRecorder.isTypeSupported('video/webm'))throw new Error('当前浏览器不支持WebM录制');
 const source=capture.canvas;
 if(!source?.width||!source?.height)throw new Error('真实视口尚未连接');
 const target=document.createElement('canvas');target.width=1280;target.height=720;
 const context=target.getContext('2d');if(!context)throw new Error('无法创建录制画布');
 const initialImage=capture.image(),remote=Boolean(initialImage);
 if(remote&&(!initialImage!.complete||!initialImage!.naturalWidth))throw new Error('远程图像尚未就绪');
 const video=remote?undefined:document.createElement('video');if(video)video.muted=true;
 let playTimeout:ReturnType<typeof setTimeout>|undefined;
 let animation=0,canceled=false,released=false,sourceStream:MediaStream|undefined,stream:MediaStream|undefined,media:MediaRecorder|undefined;
 let rejectAbort:(error:Error)=>void=()=>{};
 const aborted=new Promise<never>((_,reject)=>{rejectAbort=reject;});
 // Remote没有video.play等待者；取消仍需显式消费拒绝，Local的race继续收到原AbortError。
 void aborted.catch(()=>{});
 /** 幂等释放两组流和动画；初始化失败也沿用同一路径。 */
 function cleanup(){if(released)return;released=true;signal?.removeEventListener('abort',cancel);clearTimeout(playTimeout);cancelAnimationFrame(animation);sourceStream?.getTracks().forEach(track=>track.stop());stream?.getTracks().forEach(track=>track.stop());if(video){video.pause();video.srcObject=null;}}
 /** 取消先标记，防止异步onstop把半成品上交给后端。 */
 function cancel(){canceled=true;rejectAbort(new DOMException('录制已取消','AbortError'));if(media&&media.state!=='inactive')media.stop();cleanup();}
 signal?.addEventListener('abort',cancel,{once:true});
 try{
  if(video){
   sourceStream=source.captureStream(24);video.srcObject=sourceStream;
   const timeout=new Promise<never>((_,reject)=>{playTimeout=setTimeout(()=>reject(new Error('本地视口录制首帧未就绪')),10000);});
   const playing=video.play();capture.requestFrame?.();
   await Promise.race([playing,aborted,timeout]);clearTimeout(playTimeout);
  }
  if(canceled||signal?.aborted)throw new DOMException('录制已取消','AbortError');
  /** 远程图像与透明canvas叠加；本地WebGL通过媒体流读取真实帧。 */
  function draw(){if(canceled||released)return;const image=capture.image();const frame=remote?(image?.complete&&image.naturalWidth?image:null):video;if(!frame){animation=requestAnimationFrame(draw);return;}const width='videoWidth'in frame?frame.videoWidth:frame.naturalWidth,height='videoHeight'in frame?frame.videoHeight:frame.naturalHeight;context!.fillStyle='#fff';context!.fillRect(0,0,1280,720);if(width&&height){const scale=Math.min(1280/width,720/height),x=(1280-width*scale)/2,y=(720-height*scale)/2;context!.drawImage(frame,x,y,width*scale,height*scale);if(frame===image)context!.drawImage(source!,x,y,width*scale,height*scale);}animation=requestAnimationFrame(draw);}
  draw();stream=target.captureStream(24);media=new MediaRecorder(stream,{mimeType:'video/webm'});const chunks:Blob[]=[];
  media.ondataavailable=event=>{if(event.data.size)chunks.push(event.data);};
  media.onerror=()=>{canceled=true;cleanup();onError('浏览器录制失败');};
  media.onstop=()=>{cleanup();if(!canceled)void onComplete(new Blob(chunks,{type:'video/webm'})).catch(error=>onError(error.message));};
  media.start(250);
  return {stop(){if(media?.state!=='inactive')media?.stop();},cancel};
 }catch(error){canceled=true;cleanup();throw error;}
}
