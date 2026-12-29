/** React图表只绘制后端提供的已验证列，不重新采样或改写科学数据。 */
import {useEffect,useMemo,useRef,useState} from 'react';
import type {Data} from '../api/types';
const SERIES=6;
/** 坐标刻度用4位有效数字；很大或很小的值用科学计数。 */
export function formatNumber(value:number){if(!Number.isFinite(value))return String(value);const size=Math.abs(value);if(size!==0&&(size>=1e5||size<1e-3))return value.toExponential(3).replace('e+','e');return Number(value.toPrecision(4)).toString();}
/** 将后端表格中有限数值映射到SVG；缺值中断曲线，不填零（叠加多文件时 gaps=skip 只跳过别的文件的空位）。悬停时给出最近一行的取值。 */
export function ChartView({data,title='折线图',gaps='break'}:{data:Data;title?:string;gaps?:'break'|'skip'}){
 const headers:string[]=data.headers||[],body:(number|null)[][]=data.body||[];
 const svg=useRef<SVGSVGElement>(null),[hover,setHover]=useState<number|null>(null),[size,setSize]=useState({width:720,height:380});
 /** 按容器实际像素绘制，文字和线宽不被拉伸。 */
 useEffect(()=>{const element=svg.current;if(!element||typeof ResizeObserver==='undefined')return;const observer=new ResizeObserver(([entry])=>{const {width,height}=entry.contentRect;if(width>40&&height>40)setSize({width:Math.round(width),height:Math.round(height)});});observer.observe(element);return()=>observer.disconnect();},[body.length>0]);
 const geometry=useMemo(()=>{const values=body.filter(r=>Number.isFinite(r[0]));const xs=values.map(r=>r[0] as number);const ys=values.flatMap(r=>r.slice(1).filter(v=>Number.isFinite(v)) as number[]);if(!xs.length||!ys.length)return null;let xmin=Math.min(...xs),xmax=Math.max(...xs),ymin=Math.min(...ys),ymax=Math.max(...ys);if(ymin===ymax){ymin-=1;ymax+=1;}const pad=(ymax-ymin)*.06;ymin-=pad;ymax+=pad;if(xmin===xmax){xmin-=1;xmax+=1;}return {xmin,xmax,ymin,ymax};},[body]);
 if(!geometry)return <div className="vis-chart-empty">尚无有效曲线，请先取样并选择Y轴。</div>;
 const {xmin,xmax,ymin,ymax}=geometry,W=size.width,H=size.height,L=64,R=16,T=14,B=34;
 const x=(v:number)=>L+(v-xmin)/(xmax-xmin)*(W-L-R),y=(v:number)=>T+(1-(v-ymin)/(ymax-ymin))*(H-T-B);
 /** 指针横坐标换算成最近的有效行。 */
 function locate(event:React.PointerEvent<SVGSVGElement>){const box=svg.current?.getBoundingClientRect();if(!box)return;const value=xmin+((event.clientX-box.left)/box.width*W-L)/(W-L-R)*(xmax-xmin);let best=-1,distance=Infinity;body.forEach((row,i)=>{if(!Number.isFinite(row[0]))return;const d=Math.abs((row[0] as number)-value);if(d<distance){distance=d;best=i;}});setHover(best<0?null:best);}
 const row=hover===null?null:body[hover];
 return <div className="vis-chart-frame">
  <div className="vis-chart-legend">{headers.slice(1).map((name,j)=><span key={name} data-series={j%SERIES}><i/>{name}</span>)}<span className="vis-chart-x">X 轴 · {headers[0]}</span></div>
  <svg ref={svg} viewBox={`0 0 ${W} ${H}`} className="vis-chart" role="img" aria-label={title} onPointerMove={locate} onPointerLeave={()=>setHover(null)}>
   <rect width={W} height={H}/>
   {[0,1,2,3,4].map(i=><g key={i}><line x1={L+i*(W-L-R)/4} x2={L+i*(W-L-R)/4} y1={T} y2={H-B}/><line x1={L} x2={W-R} y1={T+i*(H-T-B)/4} y2={T+i*(H-T-B)/4}/><text x={L+i*(W-L-R)/4} y={H-B+18} fontSize="11" textAnchor="middle">{formatNumber(xmin+(xmax-xmin)*i/4)}</text><text x={L-8} y={T+i*(H-T-B)/4+4} fontSize="11" textAnchor="end">{formatNumber(ymax-(ymax-ymin)*i/4)}</text></g>)}
   {headers.slice(1).map((name,j)=>{let d='';let pen=false;for(const r of body){if(!Number.isFinite(r[0])||!Number.isFinite(r[j+1])){if(gaps!=='skip')pen=false;continue;}d+=`${pen?'L':'M'}${x(r[0] as number).toFixed(1)},${y(r[j+1] as number).toFixed(1)} `;pen=true;}return <path key={name} d={d} className="vis-chart-series" data-series={j%SERIES}/>;})}
   {row&&<g className="vis-chart-hover"><line x1={x(row[0] as number)} x2={x(row[0] as number)} y1={T} y2={H-B}/>{row.slice(1).map((v,j)=>Number.isFinite(v)?<circle key={j} cx={x(row[0] as number)} cy={y(v as number)} r="4" data-series={j%SERIES}/>:null)}</g>}
  </svg>
  {row&&<div className="vis-chart-tip" style={{left:`${Math.min(78,x(row[0] as number)/W*100)}%`}}><div>{headers[0]} = {formatNumber(row[0] as number)}</div>{headers.slice(1).map((name,j)=><div key={name} data-series={j%SERIES}><i/>{name} {row[j+1]===null||row[j+1]===undefined?'—':formatNumber(row[j+1] as number)}</div>)}</div>}
 </div>;
}
/** 原始数值表明确保留位置、时间、缺帧与向量分量，不格式化成虚假有效值。 */
export function ResultTable({data}:{data:Data}){const rows=data.rows||[];if(data.headers&&data.body)return <div className="vis-table-scroll"><table aria-label="采样结果表格"><thead><tr>{data.headers.map((h:string)=><th key={h}>{h}</th>)}</tr></thead><tbody>{data.body.map((row:any[],i:number)=><tr key={i}>{row.map((v,j)=><td key={j}>{v===null?'缺失':String(v)}</td>)}</tr>)}</tbody></table></div>;return <div className="vis-table-scroll"><table aria-label="采样结果表格"><thead><tr><th>时间/位置</th><th>状态</th><th>字段</th><th>数值</th></tr></thead><tbody>{rows.flatMap((row:Data,i:number)=>{const entries=Object.entries(row.fields||row.values||{});return (entries.length?entries:[['—',null]]).map(([field,value],j)=><tr key={`${i}:${j}`}><td>{row.time===undefined?'':`t=${row.time} `}{row.position?.join(', ')}</td><td>{row.valid?'有效':row.status==='missing_frame'?'缺帧':'域外或不可用'}</td><td>{field}</td><td>{value===null?'—':Array.isArray(value)?value.join(', '):String(value)}</td></tr>);})}</tbody></table></div>;}
