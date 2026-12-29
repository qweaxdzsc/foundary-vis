/** 独立图片视口：受控流加载图片（含 SVG 沙箱与科研 TIFF 多页预览），支持缩放、平移、旋转与透明背景切换。 */
import {useEffect,useMemo,useRef,useState} from 'react';
import {ChevronLeft,ChevronRight,Download,Grid2x2,Maximize,RotateCw,ZoomIn,ZoomOut} from 'lucide-react';
import type {VisClient} from '../api/client';
import type {MediaMeta} from '../api/types';

export interface MediaSource {
 key:string;
 name:string;
 file_name?:string;
 root_id:string;
 path:string;
}

function formatBytes(size:number):string{
 if(!Number.isFinite(size)||size<0)return '0 B';
 if(size<1024)return `${size} B`;
 if(size<1024*1024)return `${(size/1024).toFixed(1)} KB`;
 return `${(size/1024/1024).toFixed(2)} MB`;
}

/** 独立图片视口组件：所有图片（含 SVG）严格经 <img> 渲染，杜绝内联脚本注入。 */
export function ImageView({client,source,onLoadingChange}:{client:VisClient;source:MediaSource;onLoadingChange?:(loading:boolean)=>void}){
 const [meta,setMeta]=useState<MediaMeta|null>(null);
 const [page,setPage]=useState(0);
 const [zoom,setZoom]=useState<'fit'|number>('fit');
 const [rotation,setRotation]=useState(0);
 const [checker,setChecker]=useState(true);
 const [pan,setPan]=useState<{x:number;y:number}>({x:0,y:0});
 const [dragging,setDragging]=useState(false);
 const [metaLoading,setMetaLoading]=useState(true);
 const [imgLoading,setImgLoading]=useState(true);
 const [error,setError]=useState('');
 const [natural,setNatural]=useState<{w:number;h:number}|null>(null);
 const dragOrigin=useRef<{x:number;y:number;panX:number;panY:number}|null>(null);
 const loadingCb=useRef(onLoadingChange);
 loadingCb.current=onLoadingChange;

 const busy=metaLoading||imgLoading;
 useEffect(()=>{loadingCb.current?.(busy);},[busy,source.root_id,source.path,page]);
 useEffect(()=>()=>{loadingCb.current?.(false);},[]);

 /** 切换文件时重置缩放、旋转、页号与平移状态，并拉取权威媒体元信息。 */
 useEffect(()=>{
  const abort=new AbortController();
  setPage(0);
  setZoom('fit');
  setRotation(0);
  setPan({x:0,y:0});
  setNatural(null);
  setError('');
  setMetaLoading(true);
  setImgLoading(true);
  client.mediaMeta({root_id:source.root_id,path:source.path},abort.signal)
   .then(value=>{setMeta(value);setMetaLoading(false);})
   .catch(exc=>{if(!abort.signal.aborted){setError((exc as Error).message);setMetaLoading(false);setImgLoading(false);}});
  return()=>abort.abort();
 },[client,source.root_id,source.path]);

 const src=useMemo(()=>client.mediaUrl({root_id:source.root_id,path:source.path,page}),[client,source.root_id,source.path,page]);
 const downloadUrl=useMemo(()=>client.mediaUrl({root_id:source.root_id,path:source.path,download:true}),[client,source.root_id,source.path]);
 const totalPages=meta?.frames&&meta.frames>1&&!meta.animated?meta.frames:1;

 const adjustZoom=(factor:number)=>{
  setZoom(prev=>{
   const cur=prev==='fit'?1:prev;
   return Math.max(0.1,Math.min(16,Number((cur*factor).toFixed(3))));
  });
 };

 const resetView=()=>{setZoom('fit');setPan({x:0,y:0});setRotation(0);};

 const onWheel=(event:React.WheelEvent)=>{
  event.preventDefault();
  adjustZoom(event.deltaY<0?1.18:1/1.18);
 };

 const onPointerDown=(event:React.PointerEvent)=>{
  if(event.button!==0)return;
  event.currentTarget.setPointerCapture?.(event.pointerId);
  dragOrigin.current={x:event.clientX,y:event.clientY,panX:pan.x,panY:pan.y};
  setDragging(true);
 };

 const onPointerMove=(event:React.PointerEvent)=>{
  if(!dragOrigin.current)return;
  setPan({
   x:dragOrigin.current.panX+(event.clientX-dragOrigin.current.x),
   y:dragOrigin.current.panY+(event.clientY-dragOrigin.current.y),
  });
 };

 const onPointerUp=()=>{
  dragOrigin.current=null;
  setDragging(false);
 };

 const width=meta?.width||natural?.w;
 const height=meta?.height||natural?.h;
 const metaSummary=[
  meta?.format,
  width&&height?`${width}×${height}`:'',
  meta?.color_mode||'',
  meta?.animated&&meta?.frames?`动图 ${meta.frames} 帧`:'',
  meta?.needs_transcode?'已转 PNG 预览':'',
  meta?formatBytes(meta.size_bytes):'',
 ].filter(Boolean).join(' · ');

 const imgStyle:React.CSSProperties=zoom==='fit'
  ?{transform:`translate(${pan.x}px, ${pan.y}px) rotate(${rotation}deg)`,maxWidth:'100%',maxHeight:'100%'}
  :{transform:`translate(${pan.x}px, ${pan.y}px) rotate(${rotation}deg) scale(${zoom})`,maxWidth:'none',maxHeight:'none'};

 return <div className="vis-data-view vis-image-view" data-mode="image">
  <div className="vis-data-toolbar vis-media-toolbar">
   <div className="vis-segmented" role="group" aria-label="图片视口操作">
    <button type="button" aria-label="缩小" title="缩小" onClick={()=>adjustZoom(1/1.25)}><ZoomOut size={14} aria-hidden="true"/></button>
    <button type="button" aria-label="适应窗口" aria-pressed={zoom==='fit'} title="适应窗口" onClick={()=>{setZoom('fit');setPan({x:0,y:0});}}><Maximize size={14} aria-hidden="true"/>适应</button>
    <button type="button" aria-label="原始比例" aria-pressed={zoom===1} title="1:1 原始像素" onClick={()=>{setZoom(1);setPan({x:0,y:0});}}>1:1</button>
    <button type="button" aria-label="放大" title="放大" onClick={()=>adjustZoom(1.25)}><ZoomIn size={14} aria-hidden="true"/></button>
   </div>
   <span className="vis-media-zoom">{zoom==='fit'?'适应':`${Math.round(zoom*100)}%`}</span>
   <button type="button" className="vis-icon-button" aria-label="旋转 90 度" title="顺时针旋转 90°" onClick={()=>setRotation(r=>(r+90)%360)}><RotateCw size={14} aria-hidden="true"/></button>
   <button type="button" className="vis-icon-button" aria-label="切换透明背景" aria-pressed={checker} title="切换棋盘格透明背景" onClick={()=>setChecker(v=>!v)}><Grid2x2 size={14} aria-hidden="true"/></button>
   {totalPages>1&&<div className="vis-media-pager" role="group" aria-label="多页图片切换">
    <button type="button" className="vis-icon-button" aria-label="上一页" disabled={page<=0} onClick={()=>{setImgLoading(true);setPage(p=>Math.max(0,p-1));}}><ChevronLeft size={14} aria-hidden="true"/></button>
    <span>{page+1} / {totalPages}</span>
    <button type="button" className="vis-icon-button" aria-label="下一页" disabled={page>=totalPages-1} onClick={()=>{setImgLoading(true);setPage(p=>Math.min(totalPages-1,p+1));}}><ChevronRight size={14} aria-hidden="true"/></button>
   </div>}
   <a className="vis-icon-button vis-media-download" href={downloadUrl} download={source.file_name||source.name} aria-label="下载原图" title="下载原图"><Download size={14} aria-hidden="true"/></a>
   <span className="vis-topbar-spacer"/>
   <span className="vis-data-meta">{metaLoading?'读取中…':metaSummary}</span>
  </div>
  {error&&<p role="alert" className="vis-data-error">{error}</p>}
  <div
   className={`vis-image-stage${checker?' vis-image-checker':''}${dragging?' dragging':''}`}
   onWheel={onWheel}
   onPointerDown={onPointerDown}
   onPointerMove={onPointerMove}
   onPointerUp={onPointerUp}
   onPointerCancel={onPointerUp}
   onDoubleClick={resetView}
   aria-label={`${source.name} 图片视口`}
  >
   {!error&&<img
    src={src}
    alt={source.name}
    draggable={false}
    style={imgStyle}
    onLoad={event=>{
     const el=event.currentTarget;
     if(el.naturalWidth&&el.naturalHeight)setNatural({w:el.naturalWidth,h:el.naturalHeight});
     setImgLoading(false);
    }}
    onError={()=>{setError('图片加载失败或文件格式不受支持');setImgLoading(false);}}
   />}
  </div>
 </div>;
}
