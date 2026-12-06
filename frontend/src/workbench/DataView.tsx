/** 数据视图：服务器上的 CSV/TXT/NPY/NPZ/PT 以表格、文本或折线查看。只读，按页取数，不进入三维场景。 */
import {useEffect,useMemo,useState} from 'react';
import {Boxes,ChartLine,ChevronLeft,ChevronRight,FileText,Table2} from 'lucide-react';
import type {VisClient} from '../api/client';
import type {DataPreview} from '../api/types';
import {ChartView,formatNumber} from './ChartView';
import {TensorView} from './TensorView';

export type DataMode='table'|'text'|'chart'|'tensor';
/** 打开的数据文件：授权根身份 + 根内路径；名字只用于显示。 */
export interface DataSource {key:string;name:string;root_id:string;path:string;mode:DataMode;result?:{node:string;kind:'probe'|'plot_over_line'}}
const DATA_SUFFIXES=['.csv','.tsv','.txt','.dat','.json','.npy','.npz','.pt','.pth'];
/** 后缀判断只决定用哪种视图打开，读取权限仍由后端按授权根校验。 */
export function isDataFile(path:string){const lower=path.toLowerCase();return DATA_SUFFIXES.some(suffix=>lower.endsWith(suffix));}
/** 数组文件（NPY/NPZ/PT）默认用张量视图打开，仍可切回表格/文本/折线。 */
export function isTensorFile(path:string){const lower=path.toLowerCase();return ['.npy','.npz','.pt','.pth'].some(suffix=>lower.endsWith(suffix));}
const PAGE=200,CHART_ROWS=5000;
/** 0→A，25→Z，26→AA，与电子表格列号一致。 */
export function columnLetter(index:number){let text='',n=index+1;while(n>0){const r=(n-1)%26;text=String.fromCharCode(65+r)+text;n=Math.floor((n-1)/26);}return text;}
const show=(value:unknown)=>value===null||value===undefined?'—':typeof value==='number'?formatNumber(value):String(value);
const MODES:{value:DataMode;label:string;icon:typeof Table2}[]=[{value:'tensor',label:'张量',icon:Boxes},{value:'table',label:'表格',icon:Table2},{value:'text',label:'文本',icon:FileText},{value:'chart',label:'折线',icon:ChartLine}];

export function DataView({client,source,onMode}:{client:VisClient;source:DataSource;onMode:(mode:DataMode)=>void}){
 const [member,setMember]=useState(''),[offset,setOffset]=useState(0),[page,setPage]=useState<DataPreview|null>(null),[error,setError]=useState(''),[loading,setLoading]=useState(false);
 const [cell,setCell]=useState<[number,number]|null>(null),[chartPage,setChartPage]=useState<DataPreview|null>(null),[xChoice,setXColumn]=useState<number|null>(null),[yColumns,setYColumns]=useState<number[]|null>(null);
 const mode=source.mode;
 /** 换文件、换成员或翻页都重新取这一页；迟到响应被丢弃。 */
 useEffect(()=>{if(mode==='tensor')return;const abort=new AbortController();setLoading(true);setError('');client.filePreview({root_id:source.root_id,path:source.path,member,offset,limit:PAGE},abort.signal).then(value=>{setPage(value);setLoading(false);}).catch(exc=>{if(!abort.signal.aborted){setError((exc as Error).message);setLoading(false);}});return()=>abort.abort();},[client,source.root_id,source.path,member,offset,mode==='tensor']);
 /** 折线需要更多行：单独取前 5000 行，不影响表格翻页。 */
 useEffect(()=>{if(mode!=='chart')return;const abort=new AbortController();client.filePreview({root_id:source.root_id,path:source.path,member,offset:0,limit:CHART_ROWS},abort.signal).then(setChartPage).catch(exc=>{if(!abort.signal.aborted)setError((exc as Error).message);});return()=>abort.abort();},[client,source.root_id,source.path,member,mode]);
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
   <div className="vis-segmented" role="group" aria-label="数据视图方式">{MODES.filter(item=>item.value!=='tensor'||isTensorFile(source.path)).map(item=><button key={item.value} type="button" aria-pressed={mode===item.value} onClick={()=>onMode(item.value)}><item.icon size={14} aria-hidden="true"/>{item.label}</button>)}</div>
   {mode!=='tensor'&&page?.members&&page.members.length>1&&<label className="vis-data-member"><span>数组</span><select aria-label="数组成员" value={page.member} onChange={event=>{setMember(event.target.value);setOffset(0);setCell(null);setYColumns(null);setXColumn(null);}}>{page.members.map(item=><option key={item.name} value={item.name}>{item.name} · {item.shape.join('×')||'标量'}</option>)}</select></label>}
   {mode==='chart'&&chartPage&&<><label className="vis-data-member"><span>X 轴</span><select aria-label="折线 X 轴" value={xColumn} onChange={event=>{setXColumn(Number(event.target.value));setYColumns(null);}}><option value={-1}>行号</option>{numericColumns.map(i=><option key={i} value={i}>{chartPage.columns[i]}</option>)}</select></label><div className="vis-data-series" role="group" aria-label="折线 Y 列">{numericColumns.filter(i=>i!==xColumn).slice(0,12).map(i=><button type="button" key={i} aria-pressed={ys.includes(i)} onClick={()=>setYColumns(ys.includes(i)?ys.filter(v=>v!==i):[...ys,i])}>{chartPage.columns[i]}</button>)}</div></>}
   <span className="vis-topbar-spacer"/>
   {mode!=='tensor'&&<span className="vis-data-meta">{loading?'读取中…':page?`只读 · ${total.toLocaleString()} 行${page.shape?` · ${page.shape.join('×')} ${page.dtype}`:''}`:''}</span>}
  </div>
  {mode==='tensor'?<TensorView client={client} source={source}/>:<>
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
