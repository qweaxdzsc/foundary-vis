/** 结果表格视图：探针与线段提取结果的类 Excel 表格。可按列排序、拖动列宽、复制；只读，不改写后端数值。 */
import {useMemo,useRef,useState} from 'react';
import {ArrowDown,ArrowUp,ArrowUpDown,ClipboardCopy} from 'lucide-react';
import type {Data} from '../api/types';
import {formatNumber} from './ChartView';

export type Cell=string|number|null;
export interface Sheet {headers:string[];rows:Cell[][];note?:string}
type Sort={column:number;direction:1|-1}|null;
const DEFAULT_WIDTH=120,MIN_WIDTH=48;

/** 线段取样是 {headers, body}；探针是一行 {position, fields|values, valid, status, time}，按字段展开成行。 */
export function toSheet(data:Data|undefined|null):Sheet{
 if(!data)return {headers:[],rows:[]};
 if(Array.isArray(data.headers)&&Array.isArray(data.body))return {headers:data.headers.map(String),rows:data.body as Cell[][]};
 const row:Data|undefined=Array.isArray(data.rows)?data.rows[0]:data;
 if(!row||typeof row!=='object')return {headers:[],rows:[]};
 const entries=Object.entries((row.fields||row.values||{}) as Record<string,unknown>);
 const width=Math.max(1,...entries.map(([,value])=>Array.isArray(value)?value.length:1));
 const parts=width===1?['数值']:width<=3?['X','Y','Z'].slice(0,width):Array.from({length:width},(_,i)=>`分量 ${i+1}`);
 const status=row.valid?'有效':row.status==='missing_frame'?'缺帧':'域外或不可用';
 const position=Array.isArray(row.position)?row.position.map((v:number)=>formatNumber(v)).join(', '):'';
 const note=[position&&`位置 (${position})`,row.time!==undefined&&`t = ${formatNumber(Number(row.time))}`,status].filter(Boolean).join(' · ');
 return {headers:['字段',...parts],rows:entries.map(([field,value])=>[field,...(Array.isArray(value)?value:[value]).map(v=>v===undefined?null:v as Cell)]),note};
}
const missing=(value:Cell|undefined)=>value===null||value===undefined||Number.isNaN(value);
/** 数字排在文本前；缺值由调用方固定排最后，不管升降序。 */
function compare(a:Cell,b:Cell){
 if(typeof a==='number'&&typeof b==='number')return a-b;
 if(typeof a==='number')return -1;if(typeof b==='number')return 1;
 return String(a).localeCompare(String(b),'zh-CN',{numeric:true});
}
const text=(value:Cell)=>value===null||value===undefined?'':String(value);
const shown=(value:Cell)=>value===null||value===undefined?'—':typeof value==='number'?formatNumber(value):String(value);
/** 制表符分隔，粘进 Excel / WPS 自动分列；复制的是原始数值，不是显示用的有效数字。 */
export function toTsv(headers:string[],rows:Cell[][]){return [headers,...rows].map(row=>row.map(value=>text(value as Cell).replace(/[\t\n]/g,' ')).join('\t')).join('\n');}
async function writeClipboard(value:string){
 try{await navigator.clipboard.writeText(value);return true;}catch{}
 const area=document.createElement('textarea');area.value=value;area.style.position='fixed';area.style.opacity='0';document.body.appendChild(area);area.select();
 try{return document.execCommand('copy');}catch{return false;}finally{area.remove();}
}

export function ResultSheet({sheet,label}:{sheet:Sheet;label:string}){
 const {headers,rows}=sheet;
 const [sort,setSort]=useState<Sort>(null),[widths,setWidths]=useState<Record<number,number>>({}),[cell,setCell]=useState<[number,number]|null>(null),[copied,setCopied]=useState('');
 const drag=useRef<{column:number;start:number;size:number}|null>(null);
 const order=useMemo(()=>{const index=rows.map((_,i)=>i);if(!sort)return index;const c=sort.column;return index.sort((a,b)=>{const x=rows[a][c],y=rows[b][c],mx=missing(x),my=missing(y);if(mx||my)return mx===my?a-b:mx?1:-1;return compare(x,y)*sort.direction||a-b;});},[rows,sort]);
 const sorted=useMemo(()=>order.map(i=>rows[i]),[order,rows]);
 /** 点一次升序、再点降序、第三次恢复原顺序。 */
 const cycle=(column:number)=>setSort(previous=>!previous||previous.column!==column?{column,direction:1}:previous.direction===1?{column,direction:-1}:null);
 const width=(column:number)=>widths[column]??DEFAULT_WIDTH;
 const resize=(column:number,value:number)=>setWidths(previous=>({...previous,[column]:Math.max(MIN_WIDTH,Math.round(value))}));
 async function copy(value:string,message:string){setCopied(await writeClipboard(value)?message:'复制失败，请检查浏览器剪贴板权限');window.setTimeout(()=>setCopied(''),1800);}
 const copyAll=()=>copy(toTsv(headers,sorted),`已复制 ${sorted.length} 行`);
 if(!headers.length)return <div className="vis-rsheet-empty">尚无结果。先在属性面板「重新取样」或「当前数值」。</div>;
 return <div className="vis-rsheet">
  <div className="vis-rsheet-toolbar">
   <span className="vis-rsheet-count">{rows.length} 行 × {headers.length} 列{sort?` · 按「${headers[sort.column]}」${sort.direction===1?'升序':'降序'}`:''}</span>
   {sheet.note&&<span className="vis-rsheet-note">{sheet.note}</span>}
   <span className="vis-topbar-spacer"/>
   <span className="vis-rsheet-copied" role="status">{copied}</span>
   {sort&&<button type="button" className="vis-rsheet-button" onClick={()=>setSort(null)}>恢复原顺序</button>}
   <button type="button" className="vis-rsheet-button" aria-label={`复制 ${label}`} title="复制全部行（制表符分隔，可直接粘进 Excel）" onClick={()=>void copyAll()}><ClipboardCopy size={14} aria-hidden="true"/>复制</button>
  </div>
  <div className="vis-rsheet-scroll" tabIndex={0} aria-label={`${label} 表格区域`} onKeyDown={event=>{
   if(!(event.metaKey||event.ctrlKey)||event.key.toLowerCase()!=='c')return;
   event.preventDefault();
   if(cell)void copy(text(sorted[cell[0]]?.[cell[1]]??null),'已复制单元格');else void copyAll();
  }}>
   <table aria-label={label} style={{width:headers.reduce((sum,_,i)=>sum+width(i),44)}}>
    <colgroup><col style={{width:44}}/>{headers.map((_,i)=><col key={i} style={{width:width(i)}}/>)}</colgroup>
    <thead><tr><th className="vis-rsheet-corner" aria-label="行号"/>{headers.map((header,i)=>{const active=sort?.column===i;const Icon=!active?ArrowUpDown:sort!.direction===1?ArrowUp:ArrowDown;return <th key={i} aria-sort={active?(sort!.direction===1?'ascending':'descending'):'none'}>
     <button type="button" className="vis-rsheet-sort" title={`按「${header}」排序`} onClick={()=>cycle(i)}><span>{header}</span><Icon size={12} aria-hidden="true" data-active={active||undefined}/></button>
     <span className="vis-rsheet-resizer" role="separator" tabIndex={0} aria-orientation="vertical" aria-label={`调整「${header}」列宽`} aria-valuenow={width(i)} aria-valuemin={MIN_WIDTH}
      onPointerDown={event=>{event.preventDefault();event.stopPropagation();drag.current={column:i,start:event.clientX,size:width(i)};event.currentTarget.setPointerCapture(event.pointerId);}}
      onPointerMove={event=>{const current=drag.current;if(current)resize(current.column,current.size+event.clientX-current.start);}}
      onPointerUp={event=>{drag.current=null;if(event.currentTarget.hasPointerCapture(event.pointerId))event.currentTarget.releasePointerCapture(event.pointerId);}}
      onPointerCancel={()=>{drag.current=null;}}
      onDoubleClick={()=>setWidths(previous=>{const next={...previous};delete next[i];return next;})}
      onKeyDown={event=>{if(event.key!=='ArrowLeft'&&event.key!=='ArrowRight')return;event.preventDefault();resize(i,width(i)+(event.key==='ArrowRight'?12:-12));}}/>
    </th>;})}</tr></thead>
    <tbody>{sorted.map((row,r)=><tr key={order[r]}><th scope="row">{order[r]+1}</th>{headers.map((_,c)=><td key={c} data-selected={cell?.[0]===r&&cell?.[1]===c||undefined} data-text={typeof row[c]!=='number'||undefined} title={text(row[c]??null)} onClick={()=>setCell([r,c])}>{shown(row[c]??null)}</td>)}</tr>)}</tbody>
   </table>
  </div>
 </div>;
}
