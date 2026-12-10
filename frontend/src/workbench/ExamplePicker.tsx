/** 内置案例选择：大类的顺序、名称、图标与打开方式都来自后端 resources/formats.json，每项标出后缀、大小。 */
import {Box,Boxes,ChartLine,Clock,Cloud,FileText,Film,Image as ImageIcon,Shapes,Table2} from 'lucide-react';
import {useState} from 'react';
import type {ExampleItem,FormatCategory} from '../api/client';

/** formats.json 里 icon 名称到图标组件；未知名称用通用文件图标。 */
export const FORMAT_ICONS:Record<string,typeof Box>={box:Box,boxes:Boxes,clock:Clock,shapes:Shapes,cloud:Cloud,table:Table2,'chart-line':ChartLine,'file-text':FileText,image:ImageIcon,film:Film};

/** 配置尚未取到时按案例自带的大类名称分组，不在前端另写一份格式表。 */
function categoriesOf(items:ExampleItem[],formats?:FormatCategory[]){
 if(formats?.length)return formats.map(item=>({value:item.id,label:item.label,icon:FORMAT_ICONS[item.icon]??FileText,opens:item.opens}));
 const seen=new Map<string,string>();for(const item of items)if(!seen.has(item.category))seen.set(item.category,item.category_label);
 return [...seen].map(([value,label])=>({value,label,icon:FileText,opens:''}));
}

export function formatBytes(size:number){return size<1024?`${size} B`:size<1024*1024?`${(size/1024).toFixed(1)} KB`:`${(size/1024/1024).toFixed(1)} MB`;}

export function ExamplePicker({items,formats,value,onChange,onOpen}:{items:ExampleItem[];formats?:FormatCategory[];value:string;onChange:(id:string)=>void;onOpen:(id:string)=>void}){
 const [filter,setFilter]=useState<string>('all');
 const groups=categoriesOf(items,formats).map(category=>({...category,items:items.filter(item=>item.category===category.value)})).filter(group=>group.items.length);
 const shown=groups.filter(group=>filter==='all'||group.value===filter);
 return <div className="vis-examples">
  <div className="vis-segmented vis-examples-filter" role="group" aria-label="案例类别">
   <button type="button" aria-pressed={filter==='all'} onClick={()=>setFilter('all')}>全部<small>{items.length}</small></button>
   {groups.map(group=><button key={group.value} type="button" aria-pressed={filter===group.value} onClick={()=>setFilter(group.value)}><group.icon size={13} aria-hidden="true"/>{group.label}<small>{group.items.length}</small></button>)}
  </div>
  <div className="vis-examples-list" role="radiogroup" aria-label="内置案例">
   {shown.map(group=><section key={group.value} aria-label={`${group.label}案例`}>
    <h3><group.icon size={14} aria-hidden="true"/>{group.label}{group.opens&&<span>在{group.opens}中打开</span>}</h3>
    {group.items.map(item=><button key={item.id} type="button" role="radio" aria-checked={value===item.id} className="vis-example" onClick={()=>onChange(item.id)} onDoubleClick={()=>onOpen(item.id)}>
     <span className="vis-example-name">{item.name}</span>
     <span className="vis-example-tags">{item.time_steps&&item.time_steps>1&&<span className="vis-example-steps">{item.time_steps} 帧</span>}<code className="vis-example-format">.{item.format}</code></span>
     <span className="vis-example-size" data-large={item.size>10*1024||undefined}>{formatBytes(item.size)}</span>
    </button>)}
   </section>)}
  </div>
 </div>;
}
