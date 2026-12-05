/** 工作台外壳：顶栏菜单、可收起的左右面板与底部时间轴。只管摆放和收起状态，不碰科学场景与命令。 */
import {useCallback,useEffect,useRef,useState,type ReactNode} from 'react';
import {ChevronDown,LayoutGrid,PanelBottom,PanelLeft,PanelRight,Search,type LucideIcon} from 'lucide-react';

export type PanelName='left'|'right'|'bottom';
export type Panels=Record<PanelName,boolean>;
const PANEL_KEY='vis.workbench.panels';
const DEFAULT_PANELS:Panels={left:true,right:true,bottom:true};
/** 浏览器存储可能不可用（隐私窗口、沙箱），读写失败就按默认全展开。 */
function readPanels():Panels{
 try{const value=JSON.parse(localStorage.getItem(PANEL_KEY)||'null');if(value&&typeof value==='object')return {...DEFAULT_PANELS,...Object.fromEntries(Object.entries(value).filter(([k,v])=>k in DEFAULT_PANELS&&typeof v==='boolean'))};}catch{}
 return DEFAULT_PANELS;
}
/** 三个面板各自收起/展开，刷新后保持。纯界面状态，不进会话快照。 */
export function usePanels(){
 const [panels,setPanels]=useState<Panels>(readPanels);
 const toggle=useCallback((name:PanelName)=>setPanels(previous=>{const next={...previous,[name]:!previous[name]};try{localStorage.setItem(PANEL_KEY,JSON.stringify(next));}catch{}return next;}),[]);
 return {panels,toggle};
}

const PANEL_LABELS:Record<PanelName,[string,LucideIcon]>={left:['左侧面板',PanelLeft],bottom:['时间轴面板',PanelBottom],right:['属性面板',PanelRight]};
export function PanelToggles({panels,onToggle}:{panels:Panels;onToggle:(name:PanelName)=>void}){
 return <div className="vis-panel-toggles" role="group" aria-label="面板">{(['left','bottom','right'] as PanelName[]).map(name=>{const [label,Icon]=PANEL_LABELS[name];return <button key={name} type="button" className="vis-icon-button" aria-label={label} title={`${panels[name]?'收起':'展开'}${label}`} aria-pressed={panels[name]} onClick={()=>onToggle(name)}><Icon size={16} strokeWidth={1.7} aria-hidden="true"/></button>;})}</div>;
}

/** 点到菜单外面时收起原生下拉。 */
export function useOutsideClose(menu:{current:HTMLDetailsElement|null}){
 useEffect(()=>{
  const close=(event:PointerEvent)=>{const element=menu.current;if(element?.open&&!element.contains(event.target as Node))element.open=false;};
  document.addEventListener('pointerdown',close,true);
  return ()=>document.removeEventListener('pointerdown',close,true);
 },[menu]);
}
/** 下拉菜单：内容始终挂载（键盘与自动化都能直达），点外部或点菜单项后收起。 */
export function Menu({label,icon:Icon,className='',align='start',children,summaryLabel}:{label:ReactNode;icon?:LucideIcon;className?:string;align?:'start'|'end';children:ReactNode;summaryLabel?:string}){
 const menu=useRef<HTMLDetailsElement>(null);
 useOutsideClose(menu);
 return <details className={`vis-menu ${className}`} data-align={align} ref={menu} onClick={event=>{const target=event.target as HTMLElement;if(target.closest('.vis-menu-panel button')&&menu.current)menu.current.open=false;}}>
  <summary aria-label={summaryLabel}>{Icon&&<Icon size={15} strokeWidth={1.7} aria-hidden="true"/>}{label}<ChevronDown className="vis-menu-caret" size={12} aria-hidden="true"/></summary>
  <div className="vis-menu-panel">{children}</div>
 </details>;
}

export type FeatureItem={label:string;icon?:LucideIcon;disabled?:boolean;run:()=>void};
export type FeatureGroup={name:string;items:FeatureItem[]};
/** 全部功能：按类别列出所有入口并可按名称过滤。条目只在打开时渲染，不和顶栏按钮重名争抢。 */
export function AllFeatures({groups}:{groups:FeatureGroup[]}){
 const [open,setOpen]=useState(false),[filter,setFilter]=useState('');
 const box=useRef<HTMLDivElement>(null),input=useRef<HTMLInputElement>(null);
 useEffect(()=>{
  if(!open)return;
  input.current?.focus();
  const close=(event:PointerEvent)=>{if(!box.current?.contains(event.target as Node))setOpen(false);};
  const key=(event:KeyboardEvent)=>{if(event.key==='Escape')setOpen(false);};
  document.addEventListener('pointerdown',close,true);document.addEventListener('keydown',key);
  return ()=>{document.removeEventListener('pointerdown',close,true);document.removeEventListener('keydown',key);};
 },[open]);
 const term=filter.trim().toLowerCase();
 const shown=groups.map(group=>({...group,items:group.items.filter(item=>!term||item.label.toLowerCase().includes(term)||group.name.includes(term))})).filter(group=>group.items.length);
 return <div className="vis-all-features" ref={box}>
  <button type="button" className="vis-all-features-trigger" aria-expanded={open} aria-haspopup="dialog" onClick={()=>{setOpen(value=>!value);setFilter('');}}><LayoutGrid size={15} strokeWidth={1.7} aria-hidden="true"/>全部功能<ChevronDown size={12} aria-hidden="true"/></button>
  {open&&<div className="vis-all-features-panel" role="dialog" aria-label="全部功能列表">
   <label className="vis-all-features-search"><Search size={14} aria-hidden="true"/><input ref={input} aria-label="搜索功能" placeholder="搜索功能…" value={filter} onChange={event=>setFilter(event.target.value)}/></label>
   <div className="vis-all-features-groups">{shown.map(group=><section key={group.name}><h3>{group.name}</h3>{group.items.map(item=>{const Icon=item.icon;return <button type="button" key={item.label} disabled={item.disabled} onClick={()=>{setOpen(false);item.run();}}>{Icon&&<Icon size={15} strokeWidth={1.7} aria-hidden="true"/>}<span>{item.label}</span></button>;})}</section>)}{!shown.length&&<p className="vis-all-features-empty">没有匹配的功能</p>}</div>
  </div>}
 </div>;
}

/** 侧面板：可拖动宽度（指针与键盘），收起后只留展开按钮。宽度只是呈现状态。 */
export function SidePanel({side,open,onToggle,label,className='',children,defaultWidth,minWidth=220}:{side:'left'|'right';open:boolean;onToggle:()=>void;label:string;className?:string;children:ReactNode;defaultWidth:number;minWidth?:number}){
 const panel=useRef<HTMLElement>(null),[width,setWidth]=useState(defaultWidth),drag=useRef<{start:number;size:number}|null>(null);
 const direction=side==='left'?1:-1;
 function adjust(value:number){const available=panel.current?.parentElement?.getBoundingClientRect().width||1200;setWidth(Math.round(Math.max(minWidth,Math.min(Math.max(minWidth,available*.4),value))));}
 const Icon=side==='left'?PanelLeft:PanelRight;
 return <aside ref={panel} className={`vis-side vis-side-${side} ${className}`} data-collapsed={!open||undefined} style={open?{width}:undefined} aria-label={label}>
  {open?children:<button type="button" className="vis-icon-button vis-side-expand" aria-label={`展开${label}`} title={`展开${label}`} onClick={onToggle}><Icon size={16} strokeWidth={1.7} aria-hidden="true"/></button>}
  {open&&<div className="vis-resizer" role="separator" tabIndex={0} aria-label={side==='left'?'调整侧栏宽度':'调整属性栏宽度'} aria-orientation="vertical" aria-valuemin={minWidth} aria-valuenow={width}
   onPointerDown={event=>{event.preventDefault();drag.current={start:event.clientX,size:width};event.currentTarget.setPointerCapture(event.pointerId);}}
   onPointerMove={event=>{const current=drag.current;if(current)adjust(current.size+(event.clientX-current.start)*direction);}}
   onPointerUp={event=>{drag.current=null;if(event.currentTarget.hasPointerCapture(event.pointerId))event.currentTarget.releasePointerCapture(event.pointerId);}}
   onPointerCancel={()=>{drag.current=null;}}
   onKeyDown={event=>{if(event.key!=='ArrowLeft'&&event.key!=='ArrowRight')return;event.preventDefault();adjust(width+(event.key==='ArrowRight'?12:-12)*direction);}}><span/></div>}
 </aside>;
}

/** 面板页签：只渲染当前页，避免不同页里的同名入口同时出现。 */
export function PanelTabs<T extends string>({tabs,value,onChange,actions}:{tabs:{value:T;label:string}[];value:T;onChange:(value:T)=>void;actions?:ReactNode}){
 return <div className="vis-panel-tabs" role="tablist">{tabs.map(tab=><button key={tab.value} type="button" role="tab" aria-selected={value===tab.value} onClick={()=>onChange(tab.value)}>{tab.label}</button>)}<span className="vis-panel-tabs-actions">{actions}</span></div>;
}
