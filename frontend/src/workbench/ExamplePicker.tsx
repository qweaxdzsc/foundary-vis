/** 内置案例选择：按大类分组（三维网格、张量、二维表格、折线图、文本），每项标出后缀、大小与打开方式。 */
import {Box,Boxes,ChartLine,FileText,Table2} from 'lucide-react';
import {useState} from 'react';
import type {ExampleItem} from '../api/client';

const CATEGORIES:{value:ExampleItem['category'];label:string;icon:typeof Box;opens:string}[]=[
 {value:'mesh',label:'三维网格',icon:Box,opens:'三维视口'},
 {value:'tensor',label:'张量',icon:Boxes,opens:'张量视图'},
 {value:'table',label:'二维表格',icon:Table2,opens:'表格视图'},
 {value:'chart',label:'折线图',icon:ChartLine,opens:'折线视图'},
 {value:'text',label:'文本',icon:FileText,opens:'文本视图'},
];

export function formatBytes(size:number){return size<1024?`${size} B`:size<1024*1024?`${(size/1024).toFixed(1)} KB`:`${(size/1024/1024).toFixed(1)} MB`;}

export function ExamplePicker({items,value,onChange,onOpen}:{items:ExampleItem[];value:string;onChange:(id:string)=>void;onOpen:(id:string)=>void}){
 const [filter,setFilter]=useState<string>('all');
 const groups=CATEGORIES.map(category=>({...category,items:items.filter(item=>item.category===category.value)})).filter(group=>group.items.length);
 const shown=groups.filter(group=>filter==='all'||group.value===filter);
 return <div className="vis-examples">
  <div className="vis-segmented vis-examples-filter" role="group" aria-label="案例类别">
   <button type="button" aria-pressed={filter==='all'} onClick={()=>setFilter('all')}>全部<small>{items.length}</small></button>
   {groups.map(group=><button key={group.value} type="button" aria-pressed={filter===group.value} onClick={()=>setFilter(group.value)}><group.icon size={13} aria-hidden="true"/>{group.label}<small>{group.items.length}</small></button>)}
  </div>
  <div className="vis-examples-list" role="radiogroup" aria-label="内置案例">
   {shown.map(group=><section key={group.value} aria-label={`${group.label}案例`}>
    <h3><group.icon size={14} aria-hidden="true"/>{group.label}<span>在{group.opens}中打开</span></h3>
    {group.items.map(item=><button key={item.id} type="button" role="radio" aria-checked={value===item.id} className="vis-example" onClick={()=>onChange(item.id)} onDoubleClick={()=>onOpen(item.id)}>
     <span className="vis-example-name">{item.name}</span>
     <code className="vis-example-format">.{item.format}</code>
     <span className="vis-example-size" data-large={item.size>10*1024||undefined}>{formatBytes(item.size)}</span>
    </button>)}
   </section>)}
  </div>
 </div>;
}
