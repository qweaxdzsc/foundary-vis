/** 工作台的蓝白工具带与可调整双面板；只组织显示，不维护科学场景。 */
import {useRef,useState,type ReactNode,type ButtonHTMLAttributes} from 'react';
import {ArrowUpRight,BetweenHorizontalStart,Box,ChartNoAxesCombined,CircleDot,Combine,Crosshair,Layers,MapPin,Move3d,ScanLine,Scissors,Spline,Waves,type LucideIcon} from 'lucide-react';
const analysisIcons:Record<string,LucideIcon>={glyph:ArrowUpRight,slice:BetweenHorizontalStart,clip:Scissors,streamline:Waves,isosurface:Combine,contour:Layers,probe:MapPin,plot_over_line:ChartNoAxesCombined};
const analysisCaptions:Record<string,string>={glyph:'矢量图',slice:'切面',clip:'剖切',streamline:'流线',isosurface:'等值面',contour:'等高线',probe:'Probe',plot_over_line:'线段提取'};
/** 原始功能名始终作为可访问名称；短标题只减少工具带占用。 */
export function ToolButton({label,icon:Icon,caption,children,className='',...props}:{label:string;icon:LucideIcon;caption?:boolean;children?:ReactNode}&ButtonHTMLAttributes<HTMLButtonElement>){return <button type="button" aria-label={label} title={label} className={`vis-tool ${caption?'vis-tool-captioned':''} ${className}`} {...props}><Icon aria-hidden="true" size={21} strokeWidth={1.65}/>{caption&&<span>{children||label}</span>}</button>;}
/** 分析入口使用蓝色图标和中文名称，标签与统一命令身份保持原样。 */
export function AnalysisTool({kind,label,...props}:{kind:string;label:string}&ButtonHTMLAttributes<HTMLButtonElement>){return <ToolButton icon={analysisIcons[kind]||Box} label={label} caption className="vis-analysis-tool" {...props}><><span className="vis-analysis-caption" aria-hidden="true" data-caption={analysisCaptions[kind]||label}/><span className="vis-sr-only">{label}</span></></ToolButton>;}
/** 双向分隔条支持鼠标、触摸与键盘；宽高仅是呈现状态，不写后端配置。 */
export function ResizableSidebar({assets,properties}:{assets:ReactNode;properties:ReactNode}){
 const sidebar=useRef<HTMLDivElement>(null),[width,setWidth]=useState<number|null>(null),[height,setHeight]=useState<number|null>(null);
 const drag=useRef<{axis:'width'|'height';start:number;size:number}|null>(null);
 /** 尺寸约束始终给画布和属性区留下可操作空间。 */
 function adjust(axis:'width'|'height',value:number){const element=sidebar.current;if(!element)return;const available=axis==='width'?(element.parentElement?.getBoundingClientRect().width||1100):element.getBoundingClientRect().height;const minimum=axis==='width'?260:140,maximum=axis==='width'?Math.max(minimum,available*.45):Math.max(minimum,available-180);if(axis==='width')setWidth(Math.max(minimum,Math.min(maximum,value)));else setHeight(Math.max(minimum,Math.min(maximum,value)));}
 /** 每个拖动只由发起的分隔条接收后续指针事件。 */
 function separator(axis:'width'|'height'){
  return <div className={`vis-resizer vis-resizer-${axis}`} role="separator" tabIndex={0} aria-label={axis==='width'?'调整侧栏宽度':'调整资产面板高度'} aria-orientation={axis==='width'?'vertical':'horizontal'} aria-valuemin={axis==='width'?260:140} aria-valuenow={Math.round((axis==='width'?width:height)??(axis==='width'?340:300))}
   onPointerDown={event=>{const box=sidebar.current?.getBoundingClientRect();if(!box)return;event.preventDefault();drag.current={axis,start:axis==='width'?event.clientX:event.clientY,size:axis==='width'?box.width:(sidebar.current!.querySelector('.vis-pipeline')?.getBoundingClientRect().height||300)};event.currentTarget.setPointerCapture(event.pointerId);}}
   onPointerMove={event=>{const current=drag.current;if(current?.axis===axis)adjust(axis,current.size+(axis==='width'?event.clientX:event.clientY)-current.start);}}
   onPointerUp={event=>{drag.current=null;if(event.currentTarget.hasPointerCapture(event.pointerId))event.currentTarget.releasePointerCapture(event.pointerId);}}
   onPointerCancel={()=>{drag.current=null;}}
   onKeyDown={event=>{const negative=axis==='width'?'ArrowLeft':'ArrowUp',positive=axis==='width'?'ArrowRight':'ArrowDown';if(event.key!==negative&&event.key!==positive)return;event.preventDefault();const size=axis==='width'?sidebar.current?.getBoundingClientRect().width:sidebar.current?.querySelector('.vis-pipeline')?.getBoundingClientRect().height;adjust(axis,(size||300)+(event.key===negative?-12:12));}}><span/></div>;
 }
 return <div className="vis-sidebar" ref={sidebar} style={width?{width}:undefined}><div className="vis-pipeline" style={height?{height}:undefined}>{assets}</div>{separator('height')}<div className="vis-properties">{properties}</div>{separator('width')}</div>;
}
/** 启动页示意图复用现有图标，明确两种渲染方式而不加载任何案例。 */
export function LauncherMark(){return <div className="vis-launcher-mark" aria-hidden="true"><Box size={46} strokeWidth={1.2}/><Move3d size={24} strokeWidth={1.4}/><Crosshair size={17}/><Spline size={19}/><ScanLine size={19}/><CircleDot size={12}/></div>;}
