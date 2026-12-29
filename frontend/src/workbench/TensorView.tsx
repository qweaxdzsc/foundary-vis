/**
 * 张量视图：任意维数组（NPY/NPZ/PT）按「维度映射」查看。
 * 交互参照 H5Web 的维度映射与 napari 的维度滑块：选哪一维作 X、哪一维作 Y，其余维用滑块固定下标并可播放；
 * 显示方式有热图、曲线、矩阵与小多图（沿一维展开、共享色标）；右侧给出形状、统计与直方图。
 * 只请求当前切片，后端按步长降采样，悬停读数是对应原始元素的真实值，不插值。
 */
import {useEffect,useMemo,useRef,useState} from 'react';
import {ChartLine,Grid3x3,Image as ImageIcon,LayoutGrid,Pause,Play} from 'lucide-react';
import type {VisClient} from '../api/client';
import type {TensorSlice,TensorStats} from '../api/types';
import {ChartView,formatNumber} from './ChartView';

export type TensorDisplay='heatmap'|'line'|'matrix'|'grid';
type Colormap='viridis'|'inferno'|'coolwarm'|'gray';
type Range='slice'|'global'|'custom';
interface Mapping {x:number;y:number;index:number[];facet:number|null}

/** 色板锚点，按 0–1 线性插值；coolwarm 为发散色板，用于有正负的场。 */
const STOPS:Record<Colormap,[number,number,number][]>={
 viridis:[[68,1,84],[72,40,120],[62,74,137],[49,104,142],[38,130,142],[31,158,137],[53,183,121],[109,205,89],[180,222,44],[253,231,37]],
 inferno:[[0,0,4],[31,12,72],[85,15,109],[136,34,106],[186,54,85],[227,89,51],[249,140,10],[249,201,50],[252,255,164]],
 coolwarm:[[59,76,192],[98,130,234],[141,176,254],[184,208,249],[221,221,221],[245,196,173],[244,154,123],[222,96,77],[180,4,38]],
 gray:[[0,0,0],[255,255,255]],
};
const COLORMAPS:{value:Colormap;label:string}[]=[{value:'viridis',label:'Viridis'},{value:'inferno',label:'Inferno'},{value:'coolwarm',label:'冷暖（发散）'},{value:'gray',label:'灰度'}];
const DISPLAYS:{value:TensorDisplay;label:string;icon:typeof ChartLine}[]=[{value:'heatmap',label:'热图',icon:ImageIcon},{value:'line',label:'曲线',icon:ChartLine},{value:'matrix',label:'矩阵',icon:Grid3x3},{value:'grid',label:'多图',icon:LayoutGrid}];
const MISSING:[number,number,number]=[200,200,200];
const MATRIX_ROWS=120,MATRIX_COLS=40;

/** 0–1 映射到色板颜色。 */
export function colorAt(map:Colormap,t:number):[number,number,number]{
 const stops=STOPS[map],p=Math.min(1,Math.max(0,t))*(stops.length-1),i=Math.min(stops.length-2,Math.floor(p)),f=p-i;
 return [0,1,2].map(k=>Math.round(stops[i][k]+(stops[i+1][k]-stops[i][k])*f)) as [number,number,number];
}

/** 色标范围：发散色板在跨零时对称，单值时上下各扩 0.5 以免除零。 */
export function colorRange(map:Colormap,lo:number|null,hi:number|null):[number,number]{
 if(lo===null||hi===null)return [0,1];
 if(map==='coolwarm'&&lo<0&&hi>0){const m=Math.max(-lo,hi);return [-m,m];}
 return lo===hi?[lo-.5,hi+.5]:[lo,hi];
}

/** 把一幅二维值画到画布上：每格一个像素，Y 下标向上增大（科学坐标习惯）。 */
function paint(canvas:HTMLCanvasElement|null,values:(number|null)[][],map:Colormap,[lo,hi]:[number,number]){
 if(!canvas||!values.length)return;
 const rows=values.length,cols=values[0].length;canvas.width=cols;canvas.height=rows;
 const context=canvas.getContext('2d');if(!context)return;
 const image=context.createImageData(cols,rows);
 for(let r=0;r<rows;r++)for(let c=0;c<cols;c++){
  const v=values[r][c],o=((rows-1-r)*cols+c)*4;
  const [R,G,B]=v===null?MISSING:colorAt(map,(v-lo)/(hi-lo));
  image.data[o]=R;image.data[o+1]=G;image.data[o+2]=B;image.data[o+3]=255;
 }
 context.putImageData(image,0,0);
}

/** 映射 + 显示方式 → 切片请求参数。 */
function requestFor(mapping:Mapping,display:TensorDisplay){return {x:mapping.x,y:display==='line'?-1:mapping.y,index:mapping.index,facet:display==='grid'?mapping.facet:null};}

/** 下标元组显示成 [1, :, 37, 2]，X/Y 维用冒号。 */
function indexLabel(mapping:Mapping,shape:number[],at?:{x:number;y:number}){return `[${shape.map((_,d)=>d===mapping.x?(at?at.x:':'):d===mapping.y?(at?at.y:':'):mapping.index[d]).join(', ')}]`;}

/** 一幅热图：画布 + 轴刻度 + 悬停十字读数。 */
function Heatmap({values,stride,map,range,mapping,shape,label,compact=false,onPick}:{values:(number|null)[][];stride:[number,number];map:Colormap;range:[number,number];mapping:Mapping;shape:number[];label:string;compact?:boolean;onPick?:()=>void}){
 const canvas=useRef<HTMLCanvasElement>(null),area=useRef<HTMLDivElement>(null),[hover,setHover]=useState<{r:number;c:number;left:number;top:number}|null>(null),[keepChoice,setKeep]=useState<boolean|null>(null),[box,setBox]=useState({width:0,height:0});
 useEffect(()=>paint(canvas.current,values,map,range),[values,map,range[0],range[1]]);
 /** 量出可用区域，按需保持每格方形；坐标轴贴着图像本身，不贴留白。 */
 useEffect(()=>{const element=area.current;if(!element||typeof ResizeObserver==='undefined')return;const observer=new ResizeObserver(([entry])=>setBox({width:entry.contentRect.width,height:entry.contentRect.height}));observer.observe(element);return()=>observer.disconnect();},[]);
 const rows=values.length,cols=values[0]?.length||0,[sx,sy]=stride;
 const AX=compact?0:44,AY=compact?0:24,availW=Math.max(0,box.width-AX),availH=Math.max(0,box.height-AY);
 // 按原始下标范围（格数×步长）保持比例，X/Y 步长不同时图像也不变形。
 const spanX=Math.max(cols*sx,1),spanY=Math.max(rows*sy,1);
 // 两轴长度相差 4 倍以内（多为空间维）默认保持比例；成员、通道这类短维默认铺满，用户可切换。
 const keep=keepChoice??Math.max(spanX,spanY)/Math.min(spanX,spanY)<=4;
 const scale=Math.min(availW/spanX,availH/spanY);
 const width=Math.floor(keep?spanX*scale:availW),height=Math.floor(keep?spanY*scale:availH);
 /** 指针位置换算成格子。 */
 function locate(event:React.PointerEvent<HTMLCanvasElement>){
  const rect=event.currentTarget.getBoundingClientRect(),px=event.clientX-rect.left,py=event.clientY-rect.top;
  if(px<0||py<0||px>=rect.width||py>=rect.height){setHover(null);return;}
  const c=Math.floor(px/rect.width*cols),r=rows-1-Math.floor(py/rect.height*rows);
  const outer=area.current?.getBoundingClientRect();
  setHover({r,c,left:event.clientX-(outer?.left??0),top:event.clientY-(outer?.top??0)});
 }
 const value=hover?values[hover.r]?.[hover.c]:undefined;
 const xMax=(cols-1)*sx,yMax=(rows-1)*sy;
 return <figure className="vis-heatmap" data-compact={compact||undefined}>
  {!compact&&<button type="button" className="vis-heatmap-aspect" aria-pressed={keep} onClick={()=>setKeep(!keep)} title="保持每格方形">保持比例</button>}
  <div ref={area} className="vis-heatmap-area">
   <div className="vis-heatmap-plot" style={compact?{gridTemplateColumns:`${width}px`,gridTemplateRows:`${height}px`}:{gridTemplateColumns:`${AX}px ${width}px`,gridTemplateRows:`${height}px ${AY}px`}}>
    {!compact&&<div className="vis-heatmap-yaxis" aria-hidden="true"><span>{yMax}</span><span>{Math.round(yMax/2)}</span><span>0</span><em>d{mapping.y}</em></div>}
    <canvas ref={canvas} role="img" aria-label={label} style={{width,height}} onPointerMove={locate} onPointerLeave={()=>setHover(null)} onClick={onPick}/>
    {!compact&&<><span/><div className="vis-heatmap-xaxis" aria-hidden="true"><span>0</span><em>d{mapping.x}</em><span>{Math.round(xMax/2)}</span><span>{xMax}</span></div></>}
   </div>
   {hover&&!compact&&<div className="vis-heatmap-tip" style={{left:hover.left+14,top:hover.top+14}}><div>{indexLabel(mapping,shape,{x:hover.c*sx,y:hover.r*sy})}</div><b>{value===null||value===undefined?'缺测':formatNumber(value)}</b></div>}
  </div>
  <figcaption>{label}{hover&&compact?` · ${value===null||value===undefined?'缺测':formatNumber(value)}`:''}</figcaption>
 </figure>;
}

/** 竖向色标。 */
function Colorbar({map,range}:{map:Colormap;range:[number,number]}){
 const stops=Array.from({length:11},(_,i)=>{const [r,g,b]=colorAt(map,1-i/10);return `rgb(${r} ${g} ${b}) ${i*10}%`;}).join(',');
 return <div className="vis-colorbar" aria-label={`色标 ${formatNumber(range[0])} 到 ${formatNumber(range[1])}`}><span>{formatNumber(range[1])}</span><i style={{background:`linear-gradient(${stops})`}}/><span>{formatNumber(range[0])}</span></div>;
}

/** 统计行。 */
function StatList({stats}:{stats:TensorStats}){return <dl className="vis-tensor-stats">{(['min','max','mean','std'] as const).map(k=><div key={k}><dt>{{min:'最小',max:'最大',mean:'均值',std:'标准差'}[k]}</dt><dd>{stats[k]===null?'—':formatNumber(stats[k] as number)}</dd></div>)}<div><dt>缺测</dt><dd>{stats.missing.toLocaleString()}</dd></div></dl>;}

/** 直方图：当前色标范围以外的柱子淡化。 */
function Histogram({edges,counts,range}:{edges:number[];counts:number[];range:[number,number]}){
 if(!counts.length)return null;const peak=Math.max(...counts,1);
 return <svg className="vis-tensor-hist" viewBox={`0 0 ${counts.length} 40`} preserveAspectRatio="none" role="img" aria-label="全局直方图">{counts.map((n,i)=><rect key={i} x={i+.1} width={.8} y={40-n/peak*40} height={n/peak*40} data-out={edges[i+1]<range[0]||edges[i]>range[1]||undefined}/>)}</svg>;
}

export function TensorView({client,source,onLoadingChange}:{client:VisClient;source:{root_id:string;path:string;name:string};onLoadingChange?:(loading:boolean)=>void}){
 const [member,setMember]=useState(''),[mapping,setMapping]=useState<Mapping|null>(null),[display,setDisplay]=useState<TensorDisplay>('heatmap');
 const [data,setData]=useState<TensorSlice|null>(null),[error,setError]=useState(''),[loading,setLoading]=useState(true);
 const loadingCb=useRef(onLoadingChange);loadingCb.current=onLoadingChange;
 useEffect(()=>{loadingCb.current?.(loading);},[loading,source.root_id,source.path]);
 useEffect(()=>()=>{loadingCb.current?.(false);},[]);
 const [map,setMap]=useState<Colormap>('viridis'),[rangeMode,setRangeMode]=useState<Range>('slice'),[custom,setCustom]=useState<[number,number]>([0,1]),[playing,setPlaying]=useState<number|null>(null);
 const shape=data?.shape||[];

 /** 映射或显示方式一变就取新切片；曲线不要 Y，多图才要小多图维；与已显示切片相同的请求跳过，迟到的响应丢弃。 */
 const loaded=useRef('');
 useEffect(()=>{
  const request=mapping?requestFor(mapping,display):{};
  const key=JSON.stringify([source.root_id,source.path,member,request]);
  if(key===loaded.current)return;
  const abort=new AbortController();setLoading(true);setError('');
  client.tensorSlice({root_id:source.root_id,path:source.path,member,...request},abort.signal).then(value=>{
   setData(value);setLoading(false);
   if(mapping){loaded.current=key;return;}
   const n=value.shape.length,initial={x:value.x??0,y:value.y??-1,index:value.index,facet:null},mode=n<2?'line':display;
   loaded.current=JSON.stringify([source.root_id,source.path,member,requestFor(initial,mode)]);
   if(n<2)setDisplay('line');setMapping(initial);
  }).catch(exc=>{if(!abort.signal.aborted){setError((exc as Error).message);setLoading(false);}});
  return()=>abort.abort();
 },[client,source.root_id,source.path,member,mapping?.x,mapping?.y,mapping?.facet,mapping?.index.join(','),display]);

 /** 播放：沿选中维每 0.35 秒前进一格，到末尾回到 0。 */
 useEffect(()=>{
  if(playing===null||!mapping)return;
  const timer=setInterval(()=>setMapping(m=>m&&{...m,index:m.index.map((v,d)=>d===playing?(v+1)%shape[playing]:v)}),350);
  return()=>clearInterval(timer);
 },[playing,mapping===null,shape.join(',')]);

 const free=mapping?shape.map((_,d)=>d).filter(d=>d!==mapping.x&&(display==='line'||d!==mapping.y)):[];
 /** 多图默认沿第一个滑块维展开。 */
 useEffect(()=>{if(display==='grid'&&mapping&&(mapping.facet===null||mapping.facet===mapping.x||mapping.facet===mapping.y)){const first=free[0];if(first!==undefined)setMapping({...mapping,facet:first});}},[display,mapping?.x,mapping?.y,mapping?.facet,shape.join(',')]);

 /** 指定某维的角色；与原占位维互换，保证 X/Y/多图始终是不同维。 */
 function assign(dim:number,role:'x'|'y'|'facet'){
  if(!mapping)return;const next={...mapping};const previous=next[role];
  for(const other of ['x','y','facet'] as const)if(other!==role&&next[other]===dim)(next as any)[other]=previous??(other==='facet'?null:-1);
  (next as any)[role]=dim;setPlaying(null);setMapping(next);
 }
 const setIndex=(dim:number,value:number)=>mapping&&setMapping({...mapping,index:mapping.index.map((v,d)=>d===dim?Math.min(shape[dim]-1,Math.max(0,value)):v)});

 /** 当前色标：多图时取所有幅的并集，保证可比。 */
 const range=useMemo<[number,number]>(()=>{
  if(!data)return [0,1];
  if(rangeMode==='custom')return custom[0]<custom[1]?custom:[custom[0],custom[0]+1];
  if(rangeMode==='global')return colorRange(map,data.global.min,data.global.max);
  if(display==='grid'&&data.facets.length){const mins=data.facets.map(f=>f.stats.min).filter((v):v is number=>v!==null),maxs=data.facets.map(f=>f.stats.max).filter((v):v is number=>v!==null);return colorRange(map,mins.length?Math.min(...mins):null,maxs.length?Math.max(...maxs):null);}
  return colorRange(map,data.slice_stats.min,data.slice_stats.max);
 },[data,rangeMode,custom,map,display]);

 const chart=useMemo(()=>{if(!data||display!=='line')return {};const [sx]=data.stride;return {headers:[`d${data.x} 下标`,data.member],body:(data.values[0]||[]).map((v,i)=>[i*sx,v])};},[data,display]);
 const ready=data&&mapping&&data.x===mapping.x;

 return <div className="vis-tensor-view">
  <div className="vis-data-toolbar">
   <div className="vis-segmented" role="group" aria-label="张量显示方式">{DISPLAYS.map(item=><button key={item.value} type="button" aria-pressed={display===item.value} disabled={item.value==='grid'&&shape.length<3||item.value!=='line'&&shape.length<2} onClick={()=>setDisplay(item.value)}><item.icon size={14} aria-hidden="true"/>{item.label}</button>)}</div>
   {data&&data.members.length>1&&<label className="vis-data-member"><span>数组</span><select aria-label="数组成员" value={data.member} onChange={event=>{setMember(event.target.value);setMapping(null);setPlaying(null);}}>{data.members.map(item=><option key={item.name} value={item.name}>{item.name} · {item.shape.join('×')||'标量'}</option>)}</select></label>}
   {display!=='line'&&<><label className="vis-data-member"><span>色板</span><select aria-label="色板" value={map} onChange={event=>setMap(event.target.value as Colormap)}>{COLORMAPS.map(c=><option key={c.value} value={c.value}>{c.label}</option>)}</select></label>
   <label className="vis-data-member"><span>色标</span><select aria-label="色标范围" value={rangeMode} onChange={event=>{const mode=event.target.value as Range;if(mode==='custom')setCustom(range);setRangeMode(mode);}}><option value="slice">{display==='grid'?'各幅共享':'本切片'}</option><option value="global">整个数组</option><option value="custom">自定义</option></select></label>
   {rangeMode==='custom'&&<span className="vis-tensor-custom"><input aria-label="色标下限" type="number" value={custom[0]} onChange={e=>setCustom([Number(e.target.value),custom[1]])}/>–<input aria-label="色标上限" type="number" value={custom[1]} onChange={e=>setCustom([custom[0],Number(e.target.value)])}/></span>}</>}
   <span className="vis-topbar-spacer"/>
   <span className="vis-data-meta">{loading?'读取中…':data?`只读 · ${data.dtype}`:''}</span>
  </div>
  {error&&<p role="alert" className="vis-data-error">{error}</p>}
  {data&&mapping&&shape.length>0&&<div className="vis-dims" role="group" aria-label="维度映射">
   {shape.map((size,d)=>{const role=d===mapping.x?'x':display!=='line'&&d===mapping.y?'y':display==='grid'&&d===mapping.facet?'facet':'slice';
    return <div key={d} className="vis-dim" data-role={role}>
     <span className="vis-dim-name">d{d}<small>{size}</small></span>
     <div className="vis-segmented" role="group" aria-label={`d${d} 的角色`}>
      <button type="button" aria-pressed={role==='x'} onClick={()=>assign(d,'x')}>X</button>
      {display!=='line'&&shape.length>1&&<button type="button" aria-pressed={role==='y'} onClick={()=>assign(d,'y')}>Y</button>}
      {display==='grid'&&<button type="button" aria-pressed={role==='facet'} onClick={()=>assign(d,'facet')} title="沿此维展开成小多图">多图</button>}
     </div>
     {role==='slice'&&<div className="vis-dim-slider">
      <button type="button" className="vis-icon-button" aria-label={playing===d?`暂停 d${d}`:`播放 d${d}`} disabled={size<2} onClick={()=>setPlaying(playing===d?null:d)}>{playing===d?<Pause size={13} aria-hidden="true"/>:<Play size={13} aria-hidden="true"/>}</button>
      <input type="range" aria-label={`d${d} 下标`} min={0} max={size-1} value={mapping.index[d]} onChange={e=>setIndex(d,Number(e.target.value))}/>
      <input type="number" aria-label={`d${d} 下标值`} min={0} max={size-1} value={mapping.index[d]} onChange={e=>setIndex(d,Number(e.target.value))}/>
     </div>}
     {role!=='slice'&&<span className="vis-dim-role">{{x:'横轴',y:'纵轴',facet:'展开',slice:''}[role]}</span>}
    </div>;})}
  </div>}
  <div className="vis-tensor-body">
   <div className="vis-tensor-main">
    {data&&shape.length===0?<div className="vis-tensor-scalar" aria-label="标量值">{data.values[0]?.[0]===null?'缺测':formatNumber(data.values[0]?.[0] as number)}</div>:
    !ready?<div className="vis-chart-empty">{loading?'读取中…':'无数据'}</div>:
    display==='line'?<div className="vis-data-chart"><ChartView data={chart} title={`${source.name} ${indexLabel(mapping,shape)} 曲线`}/></div>:
    display==='matrix'?<MatrixTable data={data} map={map} range={range} mapping={mapping}/>:
    display==='grid'?<div className="vis-tensor-grid">{data.facets.map(panel=><Heatmap key={panel.index} compact values={panel.values} stride={panel.stride} map={map} range={range} mapping={mapping} shape={shape} label={`d${mapping.facet} = ${panel.index}`} onPick={()=>{if(mapping.facet===null)return;const facet=mapping.facet;setMapping({...mapping,index:mapping.index.map((v,d)=>d===facet?panel.index:v)});setDisplay('heatmap');}}/>)}</div>:
    <Heatmap values={data.values} stride={data.stride} map={map} range={range} mapping={mapping} shape={shape} label={`${data.member} ${indexLabel(mapping,shape)}`}/>}
    {ready&&shape.length>0&&display!=='line'&&<Colorbar map={map} range={range}/>}
   </div>
   {data&&<aside className="vis-tensor-side" aria-label="张量信息">
    <h4>{data.member}</h4>
    <p className="vis-tensor-shape">{data.shape.map((n,d)=><span key={d}>d{d}<b>{n}</b></span>)}<em>{data.dtype}</em></p>
    <h5>当前切片 <small>{mapping?indexLabel(mapping,shape):''}</small></h5>
    <StatList stats={data.slice_stats}/>
    <h5>整个数组{data.global.sampled&&<small>（抽样）</small>}</h5>
    <StatList stats={data.global}/>
    <Histogram edges={data.global.histogram.edges} counts={data.global.histogram.counts} range={range}/>
    {(data.stride[0]>1||data.stride[1]>1)&&<p className="vis-sheet-note">切片较大，按步长 {data.stride[0]}×{data.stride[1]} 取格显示；读数为对应原始元素。</p>}
    {data.note&&<p className="vis-sheet-note">{data.note}</p>}
   </aside>}
  </div>
 </div>;
}

/** 矩阵：当前切片的数值表，单元格按色板着底色；行为 Y 下标、列为 X 下标。 */
function MatrixTable({data,map,range,mapping}:{data:TensorSlice;map:Colormap;range:[number,number];mapping:Mapping}){
 const [sx,sy]=data.stride,rows=data.values.slice(0,MATRIX_ROWS),cols=Math.min(MATRIX_COLS,data.values[0]?.length||0);
 const clipped=data.values.length>MATRIX_ROWS||(data.values[0]?.length||0)>MATRIX_COLS;
 return <div className="vis-sheet-scroll"><table className="vis-sheet vis-tensor-matrix" aria-label="张量矩阵">
  <thead><tr><th className="vis-sheet-corner">d{mapping.y}＼d{mapping.x}</th>{Array.from({length:cols},(_,c)=><th key={c} scope="col">{c*sx}</th>)}</tr></thead>
  <tbody>{rows.map((row,r)=><tr key={r}><th scope="row">{r*sy}</th>{row.slice(0,cols).map((v,c)=>{if(v===null)return <td key={c} data-text>缺测</td>;const [R,G,B]=colorAt(map,(v-range[0])/(range[1]-range[0]));const dark=R*.299+G*.587+B*.114<140;return <td key={c} style={{background:`rgb(${R} ${G} ${B})`,color:dark?'#fff':'#111'}}>{formatNumber(v)}</td>;})}</tr>)}</tbody>
 </table>{clipped&&<p className="vis-sheet-note">矩阵只列出前 {MATRIX_ROWS} 行 × {MATRIX_COLS} 列；完整数据请用热图或表格查看。</p>}</div>;
}
