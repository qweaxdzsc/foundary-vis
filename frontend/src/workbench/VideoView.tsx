/** 独立视频视口：接入受控字节分片流与按需转码缓存，支持播放/暂停、倍速、循环、逐帧步进与当前帧截屏。 */
import {useEffect,useMemo,useRef,useState} from 'react';
import {Camera,Download,Pause,Play,Repeat,SkipBack,SkipForward} from 'lucide-react';
import type {VisClient} from '../api/client';
import type {MediaMeta} from '../api/types';
import type {MediaSource} from './ImageView';

const PLAYBACK_RATES=[0.25,0.5,1,1.5,2];

function formatBytes(size:number):string{
 if(!Number.isFinite(size)||size<0)return '0 B';
 if(size<1024)return `${size} B`;
 if(size<1024*1024)return `${(size/1024).toFixed(1)} KB`;
 return `${(size/1024/1024).toFixed(2)} MB`;
}

function formatDuration(seconds:number|null|undefined):string{
 if(seconds===null||seconds===undefined||!Number.isFinite(seconds))return '';
 if(seconds<60)return `${seconds.toFixed(1)}s`;
 const mins=Math.floor(seconds/60);
 const rem=seconds-mins*60;
 return `${mins}:${rem<10?'0':''}${rem.toFixed(1)}`;
}

/** 独立视频视口组件：原生 <video> 结合科研逐帧控制与当前帧 PNG 导出。 */
export function VideoView({client,source,onLoadingChange}:{client:VisClient;source:MediaSource;onLoadingChange?:(loading:boolean)=>void}){
 const [meta,setMeta]=useState<MediaMeta|null>(null);
 const [metaLoading,setMetaLoading]=useState(true);
 const [videoLoading,setVideoLoading]=useState(true);
 const [playing,setPlaying]=useState(false);
 const [loop,setLoop]=useState(false);
 const [rate,setRate]=useState(1);
 const [currentTime,setCurrentTime]=useState(0);
 const [duration,setDuration]=useState<number|null>(null);
 const [error,setError]=useState('');
 const [captureMsg,setCaptureMsg]=useState('');
 const videoRef=useRef<HTMLVideoElement>(null);
 const loadingCb=useRef(onLoadingChange);
 loadingCb.current=onLoadingChange;

 const busy=metaLoading||videoLoading;
 useEffect(()=>{loadingCb.current?.(busy);},[busy,source.root_id,source.path]);
 useEffect(()=>()=>{loadingCb.current?.(false);},[]);

 /** 切换视频文件时重置播放状态并查询分辨率/时长/帧率/转码元信息。 */
 useEffect(()=>{
  const abort=new AbortController();
  setPlaying(false);
  setCurrentTime(0);
  setDuration(null);
  setError('');
  setCaptureMsg('');
  setMetaLoading(true);
  setVideoLoading(true);
  client.mediaMeta({root_id:source.root_id,path:source.path},abort.signal)
   .then(value=>{
    setMeta(value);
    if(typeof value.duration==='number')setDuration(value.duration);
    setMetaLoading(false);
   })
   .catch(exc=>{if(!abort.signal.aborted){setError((exc as Error).message);setMetaLoading(false);setVideoLoading(false);}});
  return()=>abort.abort();
 },[client,source.root_id,source.path]);

 /** 无头浏览器或测试环境中 <video> 可能不触发 loadeddata，兜底放行渲染围栏。 */
 useEffect(()=>{
  if(!videoLoading||metaLoading)return;
  const timer=setTimeout(()=>setVideoLoading(false),4000);
  return()=>clearTimeout(timer);
 },[videoLoading,metaLoading,source.root_id,source.path]);

 const src=useMemo(()=>client.mediaUrl({root_id:source.root_id,path:source.path}),[client,source.root_id,source.path]);
 const downloadUrl=useMemo(()=>client.mediaUrl({root_id:source.root_id,path:source.path,download:true}),[client,source.root_id,source.path]);

 const togglePlay=()=>{
  const el=videoRef.current;
  if(!el)return;
  if(el.paused){
   void el.play().catch(exc=>setError(`播放失败：${(exc as Error).message}`));
  }else{
   el.pause();
  }
 };

 const stepFrame=(delta:number)=>{
  const el=videoRef.current;
  if(!el)return;
  el.pause();
  const fps=meta?.fps&&meta.fps>0?meta.fps:24;
  const step=1/fps;
  const maxTime=Number.isFinite(el.duration)?el.duration:(duration??0);
  const next=Math.max(0,Math.min(maxTime||Number.MAX_SAFE_INTEGER,el.currentTime+delta*step));
  el.currentTime=next;
  setCurrentTime(next);
 };

 const changeRate=(next:number)=>{
  setRate(next);
  if(videoRef.current)videoRef.current.playbackRate=next;
 };

 const captureFrame=()=>{
  const el=videoRef.current;
  if(!el||!el.videoWidth||!el.videoHeight){
   setCaptureMsg('视频帧尚未就绪');
   return;
  }
  const canvas=document.createElement('canvas');
  canvas.width=el.videoWidth;
  canvas.height=el.videoHeight;
  const ctx=canvas.getContext('2d');
  if(!ctx)return;
  ctx.drawImage(el,0,0,canvas.width,canvas.height);
  const url=canvas.toDataURL('image/png');
  const link=document.createElement('a');
  const base=(source.file_name||source.name).replace(/\.[^.]+$/,'');
  link.href=url;
  link.download=`${base}_${el.currentTime.toFixed(2)}s.png`;
  link.click();
  setCaptureMsg(`已截取 ${el.currentTime.toFixed(2)}s 帧`);
 };

 const metaSummary=[
  meta?.format,
  meta?.width&&meta?.height?`${meta.width}×${meta.height}`:'',
  formatDuration(duration??meta?.duration),
  meta?.fps?`${meta.fps} fps`:'',
  meta?.needs_transcode?'已转码 H.264':'',
  meta?formatBytes(meta.size_bytes):'',
 ].filter(Boolean).join(' · ');

 return <div className="vis-data-view vis-video-view" data-mode="video">
  <div className="vis-data-toolbar vis-media-toolbar">
   <div className="vis-segmented" role="group" aria-label="视频播放控制">
    <button type="button" aria-label="上一帧" title="上一帧" onClick={()=>stepFrame(-1)}><SkipBack size={14} aria-hidden="true"/></button>
    <button type="button" aria-label={playing?'暂停':'播放'} title={playing?'暂停':'播放'} onClick={togglePlay}>{playing?<Pause size={14} aria-hidden="true"/>:<Play size={14} aria-hidden="true"/>}{playing?'暂停':'播放'}</button>
    <button type="button" aria-label="下一帧" title="下一帧" onClick={()=>stepFrame(1)}><SkipForward size={14} aria-hidden="true"/></button>
   </div>
   <label className="vis-data-member">
    <span>倍速</span>
    <select aria-label="播放倍速" value={rate} onChange={event=>changeRate(Number(event.target.value))}>
     {PLAYBACK_RATES.map(v=><option key={v} value={v}>{v}x</option>)}
    </select>
   </label>
   <button type="button" className="vis-icon-button" aria-label="循环播放" aria-pressed={loop} title="循环播放" onClick={()=>setLoop(v=>!v)}><Repeat size={14} aria-hidden="true"/></button>
   <button type="button" className="vis-icon-button" aria-label="截取当前帧" title="截取当前帧为 PNG" onClick={captureFrame}><Camera size={14} aria-hidden="true"/></button>
   <a className="vis-icon-button vis-media-download" href={downloadUrl} download={source.file_name||source.name} aria-label="下载原视频" title="下载原视频"><Download size={14} aria-hidden="true"/></a>
   <span className="vis-media-time">{currentTime.toFixed(2)}s{duration?` / ${duration.toFixed(2)}s`:''}</span>
   {captureMsg&&<span className="vis-media-note">{captureMsg}</span>}
   <span className="vis-topbar-spacer"/>
   <span className="vis-data-meta">{metaLoading?'解析中…':metaSummary}</span>
  </div>
  {error&&<p role="alert" className="vis-data-error">{error}</p>}
  <div className="vis-video-stage" aria-label={`${source.name} 视频视口`}>
   {!error&&<video
    ref={videoRef}
    key={src}
    className="vis-video-player"
    src={src}
    controls
    playsInline
    preload="metadata"
    loop={loop}
    onPlay={()=>setPlaying(true)}
    onPause={()=>setPlaying(false)}
    onEnded={()=>setPlaying(false)}
    onTimeUpdate={event=>setCurrentTime(event.currentTarget.currentTime)}
    onLoadedMetadata={event=>{
     const el=event.currentTarget;
     el.playbackRate=rate;
     if(Number.isFinite(el.duration))setDuration(el.duration);
    }}
    onLoadedData={()=>setVideoLoading(false)}
    onCanPlay={()=>setVideoLoading(false)}
    onError={()=>{setError('视频加载或解码失败，请确认文件完整或点击下载原视频');setVideoLoading(false);}}
   />}
  </div>
 </div>;
}
