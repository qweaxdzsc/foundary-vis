/** 工作台的工具按钮与启动页示意；面板布局在 layout.tsx。 */
import type {ReactNode,ButtonHTMLAttributes} from 'react';
import {ArrowUpRight,BetweenHorizontalStart,Box,ChartNoAxesCombined,CircleDot,Combine,Crosshair,Layers,MapPin,Move3d,ScanLine,Scissors,Spline,Waves,type LucideIcon} from 'lucide-react';
const analysisIcons:Record<string,LucideIcon>={glyph:ArrowUpRight,slice:BetweenHorizontalStart,clip:Scissors,streamline:Waves,isosurface:Combine,contour:Layers,probe:MapPin,plot_over_line:ChartNoAxesCombined};
/** 对象树与属性卡片按对象类型取同一套图标；基础显示用立方体。 */
export function analysisIcon(kind?:string):LucideIcon{return (kind&&analysisIcons[kind])||Box;}
export const analysisCaptions:Record<string,string>={glyph:'矢量图',slice:'切面',clip:'剖切',streamline:'流线',isosurface:'等值面',contour:'等高线',probe:'Probe',plot_over_line:'线段提取'};
/** 原始功能名始终作为可访问名称；短标题只减少工具带占用。 */
export function ToolButton({label,icon:Icon,caption,children,className='',...props}:{label:string;icon:LucideIcon;caption?:boolean;children?:ReactNode}&ButtonHTMLAttributes<HTMLButtonElement>){return <button type="button" aria-label={label} title={label} className={`vis-tool ${caption?'vis-tool-captioned':''} ${className}`} {...props}><Icon aria-hidden="true" size={16} strokeWidth={1.7}/>{caption&&<span>{children||label}</span>}</button>;}
/** 分析入口使用中性图标和中文名称，标签与统一命令身份保持原样。 */
export function AnalysisTool({kind,label,...props}:{kind:string;label:string}&ButtonHTMLAttributes<HTMLButtonElement>){return <ToolButton icon={analysisIcons[kind]||Box} label={label} caption className="vis-analysis-tool" {...props}><><span className="vis-analysis-caption" aria-hidden="true" data-caption={analysisCaptions[kind]||label}/><span className="vis-sr-only">{label}</span></></ToolButton>;}
/** 启动页示意图复用现有图标，明确两种渲染方式而不加载任何案例。 */
export function LauncherMark(){return <div className="vis-launcher-mark" aria-hidden="true"><Box size={46} strokeWidth={1.2}/><Move3d size={24} strokeWidth={1.4}/><Crosshair size={17}/><Spline size={19}/><ScanLine size={19}/><CircleDot size={12}/></div>;}
