// @vitest-environment jsdom
/** 结果表格视图：探针/线段结果转表、按列排序（缺值恒在最后）、列宽拖动与键盘调整、复制 TSV；工具栏固定与 ⌘K。 */
import {act} from 'react';
import {createRoot,type Root} from 'react-dom/client';
import {afterEach,beforeEach,describe,expect,it,vi} from 'vitest';
import {ResultSheet,toSheet,toTsv} from '../src/workbench/ResultSheet';
import {AllFeatures,PinnedTools,featureId,usePins,type FeatureGroup} from '../src/workbench/layout';
import {isHostMessage} from '../src/frame/protocol';

let root:Root,host:HTMLDivElement;
beforeEach(()=>{(globalThis as any).IS_REACT_ACT_ENVIRONMENT=true;host=document.createElement('div');document.body.append(host);root=createRoot(host);localStorage.clear();});
afterEach(async()=>{await act(async()=>root.unmount());host.remove();vi.restoreAllMocks();});
const line={headers:['arc_length','p','T'],body:[[0,3,300],[.5,null,310],[1,1,290],[1.5,2,null]]};
const column=(index:number)=>[...host.querySelectorAll('tbody tr')].map(row=>row.querySelectorAll('td')[index]?.textContent);
const header=(name:string)=>[...host.querySelectorAll<HTMLButtonElement>('thead .vis-rsheet-sort')].find(b=>b.textContent===name)!;

describe('结果表格',()=>{
 it('线段结果原样成表，探针按字段展开并带位置与状态',()=>{
  expect(toSheet(line)).toMatchObject({headers:['arc_length','p','T'],rows:line.body});
  const probe=toSheet({rows:[{position:[0,1,2],fields:{p:101325,U:[1,2,3]},valid:true,time:.5}]});
  expect(probe.headers).toEqual(['字段','X','Y','Z']);
  expect(probe.rows).toEqual([['p',101325],['U',1,2,3]]);
  expect(probe.note).toContain('位置 (0, 1, 2)');expect(probe.note).toContain('t = 0.5');expect(probe.note).toContain('有效');
  expect(toSheet({position:[0,0,0],values:{p:1},valid:false,status:'missing_frame'}).note).toContain('缺帧');
  expect(toSheet(undefined).headers).toEqual([]);
 });
 it('点表头升序、降序、恢复；缺值始终排最后',async()=>{
  await act(async()=>root.render(<ResultSheet label="线段1 表格" sheet={toSheet(line)}/>));
  expect(column(1)).toEqual(['3','—','1','2']);
  await act(async()=>header('p').click());
  expect(column(1)).toEqual(['1','2','3','—']);
  expect(header('p').closest('th')?.getAttribute('aria-sort')).toBe('ascending');
  await act(async()=>header('p').click());
  expect(column(1)).toEqual(['3','2','1','—']);
  await act(async()=>header('p').click());
  expect(column(1)).toEqual(['3','—','1','2']);
  expect(header('p').closest('th')?.getAttribute('aria-sort')).toBe('none');
  // 行号保留原始行，排序后仍能对回原数据
  await act(async()=>header('T').click());
  expect([...host.querySelectorAll('tbody th')].map(th=>th.textContent)).toEqual(['3','1','2','4']);
 });
 it('列宽可拖动、可键盘调整、双击恢复',async()=>{
  await act(async()=>root.render(<ResultSheet label="t" sheet={toSheet(line)}/>));
  const resizer=host.querySelector<HTMLElement>('[aria-label="调整「p」列宽"]')!;
  const col=()=>host.querySelectorAll<HTMLTableColElement>('col')[2].style.width;
  expect(col()).toBe('120px');
  await act(async()=>resizer.dispatchEvent(new KeyboardEvent('keydown',{key:'ArrowRight',bubbles:true})));
  expect(col()).toBe('132px');
  for(let i=0;i<10;i++)await act(async()=>resizer.dispatchEvent(new KeyboardEvent('keydown',{key:'ArrowLeft',bubbles:true})));
  expect(col()).toBe('48px');
  await act(async()=>resizer.dispatchEvent(new MouseEvent('dblclick',{bubbles:true})));
  expect(col()).toBe('120px');
 });
 it('复制按当前排序输出制表符分隔的原始值；⌘C 复制选中单元格',async()=>{
  const writeText=vi.fn(async()=>{});Object.defineProperty(navigator,'clipboard',{value:{writeText},configurable:true});
  await act(async()=>root.render(<ResultSheet label="线段1 表格" sheet={toSheet(line)}/>));
  await act(async()=>header('p').click());
  await act(async()=>host.querySelector<HTMLButtonElement>('[aria-label="复制 线段1 表格"]')!.click());
  expect(writeText).toHaveBeenLastCalledWith('arc_length\tp\tT\n1\t1\t290\n1.5\t2\t\n0\t3\t300\n0.5\t\t310');
  expect(host.querySelector('[role=status]')?.textContent).toBe('已复制 4 行');
  await act(async()=>(host.querySelectorAll('tbody td')[2] as HTMLElement).click());
  await act(async()=>host.querySelector('.vis-rsheet-scroll')!.dispatchEvent(new KeyboardEvent('keydown',{key:'c',metaKey:true,bubbles:true})));
  expect(writeText).toHaveBeenLastCalledWith('290');
  expect(toTsv(['a'],[['x\ty']])).toBe('a\nx y');
 });
 it('没有结果时提示先取样',async()=>{
  await act(async()=>root.render(<ResultSheet label="t" sheet={toSheet(null)}/>));
  expect(host.textContent).toContain('尚无结果');
 });
});

function Toolbar({groups}:{groups:FeatureGroup[]}){
 const pins=usePins(['分析/slice']);
 return <div className="vis-workbench"><AllFeatures groups={groups} pins={pins.pins} onPin={pins.toggle} onResetPins={pins.reset} customized={pins.customized}/><PinnedTools groups={groups.filter(g=>g.name!=='分析')} pins={pins.pins}/><input aria-label="别处"/></div>;
}
describe('工具栏扩展',()=>{
 const run={slice:vi.fn(),split:vi.fn(),fit:vi.fn()};
 const groups:FeatureGroup[]=[{name:'分析',items:[{id:'slice',label:'Slice 切面',run:run.slice}]},{name:'视图',items:[{label:'左右分割',run:run.split},{label:'禁用项',disabled:true,run:vi.fn()},{label:'适窗',run:run.fit}]}];
 it('固定到工具栏、取消、恢复默认，并存到本地',async()=>{
  await act(async()=>root.render(<Toolbar groups={groups}/>));
  expect(host.querySelector('.vis-pinned-tools')).toBeNull();
  await act(async()=>host.querySelector<HTMLButtonElement>('.vis-all-features-trigger')!.click());
  await act(async()=>host.querySelector<HTMLButtonElement>('[aria-label="固定到工具栏：左右分割"]')!.click());
  expect(JSON.parse(localStorage.getItem('vis.toolbar.pins')!)).toEqual(['分析/slice','视图/左右分割']);
  await act(async()=>host.querySelector<HTMLButtonElement>('[aria-label="左右分割（已固定）"]')!.click());
  expect(run.split).toHaveBeenCalledTimes(1);
  expect(host.querySelector('[aria-label="取消固定：左右分割"]')?.getAttribute('aria-pressed')).toBe('true');
  await act(async()=>host.querySelector<HTMLButtonElement>('[aria-label="取消固定：Slice 切面"]')!.click());
  expect(JSON.parse(localStorage.getItem('vis.toolbar.pins')!)).toEqual(['视图/左右分割']);
  await act(async()=>[...host.querySelectorAll<HTMLButtonElement>('.vis-all-features-footer button')].find(b=>b.textContent==='恢复默认工具栏')!.click());
  expect(localStorage.getItem('vis.toolbar.pins')).toBeNull();
  expect(host.querySelector('.vis-pinned-tools')).toBeNull();
  expect(featureId('文件',{id:'录制',label:'停止录制',run(){}})).toBe('文件/录制');
 });
 it('⌘K 打开，方向键跳过禁用项，回车执行',async()=>{
  await act(async()=>root.render(<Toolbar groups={groups}/>));
  const elsewhere=host.querySelector<HTMLInputElement>('[aria-label="别处"]')!;
  await act(async()=>elsewhere.dispatchEvent(new KeyboardEvent('keydown',{key:'k',metaKey:true,bubbles:true})));
  const search=host.querySelector<HTMLInputElement>('[aria-label="搜索功能"]')!;
  expect(search).not.toBeNull();expect(document.activeElement).toBe(search);
  const key=(name:string)=>act(async()=>search.dispatchEvent(new KeyboardEvent('keydown',{key:name,bubbles:true})));
  await key('ArrowDown');await key('ArrowDown');
  expect(host.querySelector('.vis-feature-row[data-current]')?.textContent).toBe('适窗');
  await key('Enter');
  expect(run.fit).toHaveBeenCalledTimes(1);
  expect(host.querySelector('[aria-label="全部功能列表"]')).toBeNull();
 });
 it('工作台外的 ⌘K 不抢（嵌入 Studio 时留给 Studio）',async()=>{
  const outside=document.createElement('input');document.body.append(outside);
  await act(async()=>root.render(<Toolbar groups={groups}/>));
  await act(async()=>outside.dispatchEvent(new KeyboardEvent('keydown',{key:'k',ctrlKey:true,bubbles:true})));
  expect(host.querySelector('[aria-label="全部功能列表"]')).toBeNull();
  outside.remove();
 });
 it('宿主可下发可导入计数',()=>{
  expect(isHostMessage({type:'vis:import-count',value:3})).toBe(true);
  expect(isHostMessage({type:'vis:import-count',value:-1})).toBe(false);
  expect(isHostMessage({type:'vis:import-count',value:'3'})).toBe(false);
 });
});
