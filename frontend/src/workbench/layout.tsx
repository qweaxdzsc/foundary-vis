/** 工作台外壳：顶栏菜单、可收起的左右面板与底部时间轴。只管摆放和收起状态，不碰科学场景与命令。 */
import {useCallback,useEffect,useRef,useState,type ReactNode} from 'react';
import {ChevronDown,LayoutGrid,PanelBottom,PanelLeft,PanelRight,Pin,PinOff,Search,type LucideIcon} from 'lucide-react';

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

export type FeatureItem={label:string;id?:string;icon?:LucideIcon;disabled?:boolean;run:()=>void};
export type FeatureGroup={name:string;items:FeatureItem[]};
/** 条目身份：组名/稳定id（标签会随状态变化时用 id，如「录制」）。 */
export const featureId=(group:string,item:FeatureItem)=>`${group}/${item.id??item.label}`;
const PIN_KEY='vis.toolbar.pins';
/** 工具栏固定项：存本地，读不到就用默认（分析工具）。只是界面偏好，不进会话快照。 */
export function usePins(defaults:string[]){
 const [stored,setStored]=useState<string[]|null>(()=>{try{const value=JSON.parse(localStorage.getItem(PIN_KEY)||'null');return Array.isArray(value)&&value.every(v=>typeof v==='string')?value:null;}catch{return null;}});
 const save=useCallback((next:string[]|null)=>{setStored(next);try{if(next)localStorage.setItem(PIN_KEY,JSON.stringify(next));else localStorage.removeItem(PIN_KEY);}catch{}},[]);
 const pins=stored??defaults;
 const toggle=useCallback((id:string)=>save(pins.includes(id)?pins.filter(value=>value!==id):[...pins,id]),[pins,save]);
 return {pins,toggle,reset:useCallback(()=>save(null),[save]),customized:stored!==null};
}
const isMac=typeof navigator!=='undefined'&&/Mac|iPhone|iPad/.test(navigator.platform||navigator.userAgent);
/** 全部功能：按类别列出所有入口，可过滤、键盘选择执行，并可固定到工具栏。⌘K / Ctrl+K 在工作台内打开。 */
export function AllFeatures({groups,pins=[],onPin,onResetPins,customized=false}:{groups:FeatureGroup[];pins?:string[];onPin?:(id:string)=>void;onResetPins?:()=>void;customized?:boolean}){
 const [open,setOpen]=useState(false),[filter,setFilter]=useState(''),[cursor,setCursor]=useState(0);
 const box=useRef<HTMLDivElement>(null),input=useRef<HTMLInputElement>(null);
 useEffect(()=>{
  if(!open)return;
  input.current?.focus();
  const close=(event:PointerEvent)=>{if(!box.current?.contains(event.target as Node))setOpen(false);};
  const key=(event:KeyboardEvent)=>{if(event.key==='Escape')setOpen(false);};
  document.addEventListener('pointerdown',close,true);document.addEventListener('keydown',key);
  return ()=>{document.removeEventListener('pointerdown',close,true);document.removeEventListener('keydown',key);};
 },[open]);
 /** 只认发生在本工作台里的 ⌘K（嵌入 Studio 时不抢 Studio 自己的搜索）；独立页面焦点在 body 上也算。 */
 useEffect(()=>{
  const shortcut=(event:KeyboardEvent)=>{
   if(event.altKey||!(event.metaKey||event.ctrlKey)||event.key.toLowerCase()!=='k')return;
   const root=box.current?.closest('.vis-workbench'),target=event.target as Node|null;
   const ownsDocument=!root?.hasAttribute('data-embedded')||window.parent!==window;
   const inside=!!root&&!!target&&(root.contains(target)||(target===document.body&&ownsDocument));
   if(!inside)return;
   event.preventDefault();event.stopPropagation();setFilter('');setCursor(0);setOpen(true);
  };
  document.addEventListener('keydown',shortcut,true);
  return ()=>document.removeEventListener('keydown',shortcut,true);
 },[]);
 const term=filter.trim().toLowerCase();
 const shown=groups.map(group=>({...group,items:group.items.filter(item=>!term||item.label.toLowerCase().includes(term)||group.name.includes(term))})).filter(group=>group.items.length);
 const runnable=shown.flatMap(group=>group.items.filter(item=>!item.disabled));
 const current=runnable[Math.min(cursor,runnable.length-1)];
 const run=(item:FeatureItem)=>{setOpen(false);item.run();};
 return <div className="vis-all-features" ref={box}>
  <button type="button" className="vis-all-features-trigger" aria-expanded={open} aria-haspopup="dialog" title={`全部功能（${isMac?'⌘':'Ctrl+'}K）`} onClick={()=>{setOpen(value=>!value);setFilter('');setCursor(0);}}><LayoutGrid size={15} strokeWidth={1.7} aria-hidden="true"/>全部功能<kbd className="vis-kbd">{isMac?'⌘':'Ctrl '}K</kbd><ChevronDown size={12} aria-hidden="true"/></button>
  {open&&<div className="vis-all-features-panel" role="dialog" aria-label="全部功能列表">
   <label className="vis-all-features-search"><Search size={14} aria-hidden="true"/><input ref={input} aria-label="搜索功能" placeholder="搜索功能…" value={filter} aria-activedescendant={current?`vis-feature-${current.label}`:undefined}
    onChange={event=>{setFilter(event.target.value);setCursor(0);}}
    onKeyDown={event=>{
     if(event.key==='ArrowDown'||event.key==='ArrowUp'){event.preventDefault();if(runnable.length)setCursor(value=>(Math.min(value,runnable.length-1)+(event.key==='ArrowDown'?1:-1)+runnable.length)%runnable.length);}
     else if(event.key==='Enter'&&current){event.preventDefault();run(current);}
    }}/></label>
   <div className="vis-all-features-groups">{shown.map(group=><section key={group.name}><h3>{group.name}</h3>{group.items.map(item=>{const Icon=item.icon,id=featureId(group.name,item),pinned=pins.includes(id);return <div className="vis-feature-row" key={item.label} data-current={item===current||undefined}>
    <button type="button" id={`vis-feature-${item.label}`} disabled={item.disabled} onPointerEnter={()=>{const index=runnable.indexOf(item);if(index>=0)setCursor(index);}} onClick={()=>run(item)}>{Icon&&<Icon size={15} strokeWidth={1.7} aria-hidden="true"/>}<span>{item.label}</span></button>
    {onPin&&<button type="button" className="vis-feature-pin" aria-pressed={pinned} aria-label={`${pinned?'取消固定':'固定到工具栏'}：${item.label}`} title={pinned?'从工具栏移除':'固定到工具栏'} onClick={()=>onPin(id)}>{pinned?<PinOff size={13} aria-hidden="true"/>:<Pin size={13} aria-hidden="true"/>}</button>}
   </div>;})}</section>)}{!shown.length&&<p className="vis-all-features-empty">没有匹配的功能</p>}</div>
   <footer className="vis-all-features-footer"><span>↑↓ 选择 · ↵ 执行 · Esc 关闭</span><span className="vis-topbar-spacer"/>{onResetPins&&<button type="button" disabled={!customized} onClick={onResetPins}>恢复默认工具栏</button>}</footer>
  </div>}
 </div>;
}

/** 固定到工具栏的非分析功能：图标+名字的紧凑按钮，跟随条目的可用状态。 */
export function PinnedTools({groups,pins}:{groups:FeatureGroup[];pins:string[]}){
 const items=pins.map(id=>{for(const group of groups){const item=group.items.find(value=>featureId(group.name,value)===id);if(item)return item;}return null;}).filter((item):item is FeatureItem=>!!item);
 if(!items.length)return null;
 return <div className="vis-pinned-tools" role="group" aria-label="已固定的功能">{items.map(item=>{const Icon=item.icon??Pin;return <button type="button" key={item.label} className="vis-pinned-tool" aria-label={`${item.label}（已固定）`} title={item.label} disabled={item.disabled} onClick={item.run}><Icon size={15} strokeWidth={1.7} aria-hidden="true"/><span>{item.label}</span></button>;})}</div>;
}

/** 侧面板：可拖动宽度（指针与键盘），收起后只留展开按钮。宽度只是呈现状态。 */
export function SidePanel({side,open,onToggle,label,className='',children,defaultWidth,minWidth=220,onResize}:{side:'left'|'right';open:boolean;onToggle:()=>void;label:string;className?:string;children:ReactNode;defaultWidth:number;minWidth?:number;onResize?:(width:number)=>void}){
 const panel=useRef<HTMLElement>(null),[width,setWidth]=useState(defaultWidth),drag=useRef<{start:number;size:number}|null>(null);
 const direction=side==='left'?1:-1;
 function adjust(value:number){const available=panel.current?.parentElement?.getBoundingClientRect().width||1200;const next=Math.round(Math.max(minWidth,Math.min(Math.max(minWidth,available*.4),value)));setWidth(next);onResize?.(next);}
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
