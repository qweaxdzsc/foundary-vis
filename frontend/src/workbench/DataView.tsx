/** 数据与媒体视图：CSV/TXT/NPY/NPZ/PT 与图片/视频分别在表格、文本、折线、张量、图片或视频视口查看。只读，不进入三维场景。 */
import {useEffect,useMemo,useRef,useState} from 'react';
import {Boxes,ChartLine,ChevronLeft,ChevronRight,FileText,Film,Image as ImageIcon,Table2} from 'lucide-react';
import type {VisClient} from '../api/client';
import type {DataPreview} from '../api/types';
import {ChartView,formatNumber} from './ChartView';
import {ImageView} from './ImageView';
import {TensorView} from './TensorView';
import {VideoView} from './VideoView';
import FORMATS from '../../../server/src/ai4e_viz/resources/formats.json';

export type DataMode='table'|'text'|'chart'|'tensor'|'image'|'video';
/** 打开的数据文件：授权根身份 + 根内路径；名字只用于显示。 */
export interface DataSource {key:string;name:string;file_name?:string;root_id:string;path:string;mode:DataMode;result?:{node:string;kind:'probe'|'plot_over_line'}}
/** 左侧资产：导入即登记，与窗口无关；只有点垃圾桶才移除。 */
export interface DataAsset {key:string;name:string;file_name?:string;display_path?:string;version_id?:string;job_id?:string;root_id:string;path:string;result?:{node:string;kind:'probe'|'plot_over_line'}}
/** 数据窗口：类型在新建时定下，显示哪些资产由左侧小眼睛决定，可以是空白的。 */
export interface DataWindow {key:string;mode:DataMode;assets:string[]}
/** 后缀与默认视图都来自 server 的 formats.json，构建时打包进来，与后端同一份配置。 */
const CONFIG=(FORMATS as {categories:{id:string;label:string;view:string;suffixes:string[]}[]}).categories;
const suffixOf=(path:string)=>{const name=path.toLowerCase().split('/').pop()||'';const dot=name.lastIndexOf('.');return dot>0?name.slice(dot):'';};
/** 后缀第一次出现的大类决定默认视图；三维网格不在数据视图里打开。 */
const DEFAULT_VIEW=new Map<string,DataMode>();
for(const item of CONFIG)if(item.view!=='mesh')for(const suffix of item.suffixes)if(!DEFAULT_VIEW.has(suffix)&&!CONFIG.some(other=>other.view==='mesh'&&other.suffixes.includes(suffix)))DEFAULT_VIEW.set(suffix,item.view as DataMode);
/** 后缀判断只决定用哪种视图打开，读取权限仍由后端按授权根校验。 */
export function isDataFile(path:string){return DEFAULT_VIEW.has(suffixOf(path));}
/** 数组文件默认用张量视图打开，仍可切回表格/文本/折线。 */
export function isTensorFile(path:string){return DEFAULT_VIEW.get(suffixOf(path))==='tensor';}
/** 视图能否显示某文件直接由格式配置决定：后缀出现在该视图类型的大类里才算合适。 */
export function fitsMode(path:string,mode:DataMode){const suffix=suffixOf(path);return CONFIG.some(item=>item.view===mode&&item.suffixes.includes(suffix));}
/** 文件可用的全部数据视图，顺序与配置一致。 */
export function modesFor(path:string):DataMode[]{const suffix=suffixOf(path);return [...new Set(CONFIG.filter(item=>item.view!=='mesh'&&item.suffixes.includes(suffix)).map(item=>item.view as DataMode))];}
/** 提示里说明文件是什么：取后缀第一次出现的大类名称。 */
export function formatLabel(path:string){const suffix=suffixOf(path);return CONFIG.find(item=>item.suffixes.includes(suffix))?.label||(suffix?`${suffix} 文件`:'未知格式');}
/** 资产能否放进某个数据窗口；探针/线段结果只进表格。 */
export function assetFits(asset:DataAsset,mode:DataMode){return asset.result?mode==='table':fitsMode(asset.file_name||asset.path,mode);}
/** 每种数据/媒体视图同时显示的资产上限：折线可叠加 4 条，其它一次一个。 */
export const MODE_MAX:Record<DataMode,number>={chart:4,table:1,text:1,tensor:1,image:1,video:1};
export const MODE_LABEL:Record<DataMode,string>={chart:'折线图',table:'表格',text:'文本',tensor:'张量',image:'图片',video:'视频'};
/** 按配置的默认视图打开；未配置的后缀退回表格。 */
export function defaultDataMode(path:string):DataMode{return DEFAULT_VIEW.get(suffixOf(path))||'table';}
const PAGE=200,CHART_ROWS=5000;
/** 0→A，25→Z，26→AA，与电子表格列号一致。 */
export function columnLetter(index:number){let text='',n=index+1;while(n>0){const r=(n-1)%26;text=String.fromCharCode(65+r)+text;n=Math.floor((n-1)/26);}return text;}
const show=(value:unknown)=>value===null||value===undefined?'—':typeof value==='number'?formatNumber(value):String(value);
const MODES:{value:DataMode;label:string;icon:typeof Table2}[]=[{value:'tensor',label:'张量',icon:Boxes},{value:'table',label:'表格',icon:Table2},{value:'text',label:'文本',icon:FileText},{value:'chart',label:'折线',icon:ChartLine},{value:'image',label:'图片',icon:ImageIcon},{value:'video',label:'视频',icon:Film}];

export function DataView({client,source,onMode,onLoadingChange}:{client:VisClient;source:DataSource;onMode:(mode:DataMode)=>void;onLoadingChange?:(loading:boolean)=>void}){
 if(source.mode==='image')return <ImageView client={client} source={source} onLoadingChange={onLoadingChange}/>;
 if(source.mode==='video')return <VideoView client={client} source={source} onLoadingChange={onLoadingChange}/>;
 return <TabularDataView client={client} source={source} onMode={onMode} onLoadingChange={onLoadingChange}/>;
}

function TabularDataView({client,source,onMode,onLoadingChange}:{client:VisClient;source:DataSource;onMode:(mode:DataMode)=>void;onLoadingChange?:(loading:boolean)=>void}){
 const [member,setMember]=useState(''),[offset,setOffset]=useState(0),[page,setPage]=useState<DataPreview|null>(null),[error,setError]=useState(''),[loading,setLoading]=useState(()=>source.mode!=='tensor'),[chartLoading,setChartLoading]=useState(()=>source.mode==='chart'),[tensorLoading,setTensorLoading]=useState(()=>source.mode==='tensor');
 const [cell,setCell]=useState<[number,number]|null>(null),[chartPage,setChartPage]=useState<DataPreview|null>(null),[xChoice,setXColumn]=useState<number|null>(null),[yColumns,setYColumns]=useState<number[]|null>(null);
 const mode=source.mode;
 const loadingCb=useRef(onLoadingChange);loadingCb.current=onLoadingChange;
 const viewBusy=mode==='tensor'?tensorLoading:(loading||(mode==='chart'&&chartLoading));
 /** 纯观测加载态汇报：不改变数据视图原有请求逻辑，仅供工作台就绪栅栏聚合。 */
 useEffect(()=>{loadingCb.current?.(viewBusy);},[viewBusy,mode,source.root_id,source.path]);
 useEffect(()=>()=>{loadingCb.current?.(false);},[]);
 /** 换文件、换成员或翻页都重新取这一页；迟到响应被丢弃。 */
 useEffect(()=>{if(mode==='tensor'){setLoading(false);return;}const abort=new AbortController();setLoading(true);setError('');client.filePreview({root_id:source.root_id,path:source.path,member,offset,limit:PAGE},abort.signal).then(value=>{setPage(value);setLoading(false);}).catch(exc=>{if(!abort.signal.aborted){setError((exc as Error).message);setLoading(false);}});return()=>abort.abort();},[client,source.root_id,source.path,member,offset,mode==='tensor']);
 /** 折线需要更多行：单独取前 5000 行，不影响表格翻页。 */
 useEffect(()=>{if(mode!=='chart'){setChartLoading(false);return;}const abort=new AbortController();setChartLoading(true);client.filePreview({root_id:source.root_id,path:source.path,member,offset:0,limit:CHART_ROWS},abort.signal).then(value=>{setChartPage(value);setChartLoading(false);}).catch(exc=>{if(!abort.signal.aborted){setError((exc as Error).message);setChartLoading(false);}});return()=>abort.abort();},[client,source.root_id,source.path,member,mode]);
 const columns=page?.columns||[],rows=page?.rows||[],total=page?.total_rows||0;
 const numericColumns=useMemo(()=>(chartPage?.columns||[]).map((_,i)=>i).filter(i=>(chartPage?.rows||[]).some(row=>typeof row[i]==='number')),[chartPage]);
 /** 默认 X：第一列严格递增的数值列（时间、迭代步），没有就用行号；默认 Y：其后两列数值。 */
 const autoX=useMemo(()=>{const rows=chartPage?.rows||[];return numericColumns.find(i=>rows.length>1&&rows.every((row,r)=>typeof row[i]==='number'&&(r===0||(row[i] as number)>(rows[r-1][i] as number))))??-1;},[chartPage,numericColumns]);
 const xColumn=xChoice??autoX;
 const ys=yColumns??numericColumns.filter(i=>i!==xColumn).slice(0,2);
 const chart=useMemo(()=>{if(!chartPage)return {};const header=xColumn<0?'行号':chartPage.columns[xColumn];return {headers:[header,...ys.map(i=>chartPage.columns[i])],body:chartPage.rows.map((row,r)=>[xColumn<0?r:typeof row[xColumn]==='number'?row[xColumn]:null,...ys.map(i=>typeof row[i]==='number'?row[i]:null)])};},[chartPage,xColumn,ys.join(',')]);
 const selectedValue=cell?rows[cell[0]]?.[cell[1]]:undefined;
 /** 选中列在当前页上的均值与计数，只统计有限数。 */
 const stats=useMemo(()=>{if(!cell)return null;const values=rows.map(row=>row[cell[1]]).filter((v):v is number=>typeof v==='number'&&Number.isFinite(v));return values.length?{mean:values.reduce((a,b)=>a+b,0)/values.length,count:values.length}:null;},[cell,rows]);
 const lines=useMemo(()=>(page?.text||'').split('\n').slice(0,5000),[page?.text]);
 return <div className="vis-data-view" data-mode={mode}>
  <div className="vis-data-toolbar">
   <div className="vis-segmented" role="group" aria-label="数据视图方式">{MODES.filter(item=>item.value===mode||modesFor(source.file_name||source.path).includes(item.value)).map(item=><button key={item.value} type="button" aria-pressed={mode===item.value} onClick={()=>onMode(item.value)}><item.icon size={14} aria-hidden="true"/>{item.label}</button>)}</div>
   {mode!=='tensor'&&page?.members&&page.members.length>1&&<label className="vis-data-member"><span>数组</span><select aria-label="数组成员" value={page.member} onChange={event=>{setMember(event.target.value);setOffset(0);setCell(null);setYColumns(null);setXColumn(null);}}>{page.members.map(item=><option key={item.name} value={item.name}>{item.name} · {item.shape.join('×')||'标量'}</option>)}</select></label>}
   {mode==='chart'&&chartPage&&<><label className="vis-data-member"><span>X 轴</span><select aria-label="折线 X 轴" value={xColumn} onChange={event=>{setXColumn(Number(event.target.value));setYColumns(null);}}><option value={-1}>行号</option>{numericColumns.map(i=><option key={i} value={i}>{chartPage.columns[i]}</option>)}</select></label><div className="vis-data-series" role="group" aria-label="折线 Y 列">{numericColumns.filter(i=>i!==xColumn).slice(0,12).map(i=><button type="button" key={i} aria-pressed={ys.includes(i)} onClick={()=>setYColumns(ys.includes(i)?ys.filter(v=>v!==i):[...ys,i])}>{chartPage.columns[i]}</button>)}</div></>}
   <span className="vis-topbar-spacer"/>
   {mode!=='tensor'&&<span className="vis-data-meta">{loading?'读取中…':page?`只读 · ${total.toLocaleString()} 行${page.shape?` · ${page.shape.join('×')} ${page.dtype}`:''}`:''}</span>}
  </div>
  {mode==='tensor'?<TensorView client={client} source={source} onLoadingChange={setTensorLoading}/>:<>
  {error&&<p role="alert" className="vis-data-error">{error}</p>}
  {mode==='table'&&<>
   <div className="vis-formula-bar"><span className="vis-cell-ref">{cell?`${columnLetter(cell[1])}${offset+cell[0]+1}`:'—'}</span><span className="vis-fx">fx</span><span className="vis-cell-value">{cell?String(selectedValue??''):''}</span></div>
   {page?.kind==='text'&&!columns.length?<div className="vis-data-empty">这是纯文本文件，请切换到「文本」查看。</div>:
   <div className="vis-sheet-scroll"><table className="vis-sheet" aria-label={`${source.name} 表格`}>
    <thead><tr><th className="vis-sheet-corner"/>{columns.map((_,i)=><th key={i} className="vis-sheet-letter">{columnLetter(i)}</th>)}</tr><tr><th className="vis-sheet-corner">#</th>{columns.map((name,i)=><th key={i} scope="col">{name}</th>)}</tr></thead>
    <tbody>{rows.map((row,r)=><tr key={r}><th scope="row">{offset+r+1}</th>{columns.map((_,c)=><td key={c} data-text={typeof row[c]==='string'||undefined} aria-selected={cell?.[0]===r&&cell?.[1]===c} data-column-selected={cell?.[1]===c||undefined} onClick={()=>setCell([r,c])}>{show(row[c])}</td>)}</tr>)}</tbody>
   </table></div>}
   <div className="vis-sheet-footer">
    <button type="button" className="vis-icon-button" aria-label="上一页" disabled={offset===0} onClick={()=>{setOffset(Math.max(0,offset-PAGE));setCell(null);}}><ChevronLeft size={15} aria-hidden="true"/></button>
    <span>{total?`${offset+1}–${Math.min(total,offset+rows.length)} / ${total.toLocaleString()}`:'0 行'}</span>
    <button type="button" className="vis-icon-button" aria-label="下一页" disabled={offset+PAGE>=total} onClick={()=>{setOffset(offset+PAGE);setCell(null);}}><ChevronRight size={15} aria-hidden="true"/></button>
    {page?.note&&<span className="vis-sheet-note">{page.note}</span>}
    <span className="vis-topbar-spacer"/>
    {stats&&<span className="vis-sheet-stats">平均 {formatNumber(stats.mean)} · 计数 {stats.count}</span>}
   </div>
  </>}
  {mode==='text'&&<div className="vis-text-scroll" aria-label={`${source.name} 文本`}><pre>{lines.map((line,i)=><span key={i}><i>{i+1}</i>{line}{'\n'}</span>)}</pre>{page?.truncated&&<p className="vis-sheet-note">只显示前 256 KiB。</p>}</div>}
  {mode==='chart'&&<div className="vis-data-chart">{chartPage?(ys.length?<ChartView data={chart} title={`${source.name} 折线`}/>:<div className="vis-chart-empty">选择至少一列数值作为 Y。</div>):<div className="vis-chart-empty">读取中…</div>}{chartPage&&chartPage.total_rows>CHART_ROWS&&<p className="vis-sheet-note">折线只画前 {CHART_ROWS.toLocaleString()} 行（共 {chartPage.total_rows.toLocaleString()} 行）。</p>}</div>}
  </>}
 </div>;
}

const OVERLAY_ROWS=5000;
/** 多个文件叠加成一张折线：每个文件取自动 X（严格递增的数值列，没有就用行号）和一列 Y；不重采样，各自的点原样画出。 */
export function OverlayChart({client,sources,onLoadingChange}:{client:VisClient;sources:DataAsset[];onLoadingChange?:(loading:boolean)=>void}){
 const [pages,setPages]=useState<Record<string,DataPreview|string>>({}),[choices,setChoices]=useState<Record<string,number>>({});
 const keys=sources.map(item=>item.key).join('|');
 const loadingCb=useRef(onLoadingChange);loadingCb.current=onLoadingChange;
 const overlayBusy=sources.some(item=>!(item.key in pages));
 useEffect(()=>{loadingCb.current?.(overlayBusy);},[overlayBusy,keys]);
 useEffect(()=>()=>{loadingCb.current?.(false);},[]);
 useEffect(()=>{const abort=new AbortController();for(const item of sources)client.filePreview({root_id:item.root_id,path:item.path,offset:0,limit:OVERLAY_ROWS},abort.signal).then(value=>setPages(previous=>({...previous,[item.key]:value}))).catch(exc=>{if(!abort.signal.aborted)setPages(previous=>({...previous,[item.key]:(exc as Error).message}));});return()=>abort.abort();},[client,keys]);
 const series=sources.map(item=>{const page=pages[item.key];if(!page||typeof page==='string')return {item,page,numeric:[] as number[],x:-1,y:-1};const rows=page.rows||[];const numeric=(page.columns||[]).map((_,i)=>i).filter(i=>rows.some(row=>typeof row[i]==='number'));const x=numeric.find(i=>rows.length>1&&rows.every((row,r)=>typeof row[i]==='number'&&(r===0||(row[i] as number)>(rows[r-1][i] as number))))??-1;const y=choices[item.key]??numeric.find(i=>i!==x)??-1;return {item,page,numeric,x,y};});
 const data=useMemo(()=>{const ready=series.filter(entry=>entry.page&&typeof entry.page!=='string'&&entry.y>=0);const headers=['X',...ready.map(entry=>`${entry.item.name} · ${(entry.page as DataPreview).columns[entry.y]}`)];const body:(number|null)[][]=[];ready.forEach((entry,j)=>{(entry.page as DataPreview).rows.forEach((row,r)=>{const x=entry.x<0?r:row[entry.x],y=row[entry.y];if(typeof x!=='number'||typeof y!=='number')return;const line:(number|null)[]=new Array(ready.length+1).fill(null);line[0]=x;line[j+1]=y;body.push(line);});});body.sort((a,b)=>(a[0] as number)-(b[0] as number));return {headers,body};},[pages,choices,keys]);
 return <div className="vis-data-view" data-mode="chart">
  <div className="vis-data-toolbar vis-overlay-toolbar">{series.map(entry=><label key={entry.item.key} className="vis-data-member"><span title={entry.item.path}>{entry.item.name}</span>{typeof entry.page==='string'?<em className="vis-data-error">{entry.page}</em>:<select aria-label={`${entry.item.name} 的 Y 列`} value={entry.y} onChange={event=>setChoices(previous=>({...previous,[entry.item.key]:Number(event.target.value)}))}>{entry.numeric.filter(i=>i!==entry.x).map(i=><option key={i} value={i}>{(entry.page as DataPreview).columns[i]}</option>)}</select>}</label>)}</div>
  <div className="vis-data-chart"><ChartView data={data} title={`叠加折线：${sources.map(item=>item.name).join('、')}`} gaps="skip"/></div>
 </div>;
}
