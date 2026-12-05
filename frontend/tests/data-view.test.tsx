// @vitest-environment jsdom
/** 数据视图：表格分页与单元格、文本、折线三种方式共用同一份按页读取；服务器文件对话框按后缀分流。 */
import {act} from 'react';
import {createRoot,type Root} from 'react-dom/client';
import {afterEach,beforeEach,describe,expect,it,vi} from 'vitest';
import {DataView,columnLetter,isDataFile,type DataSource} from '../src/workbench/DataView';

let root:Root,host:HTMLDivElement;
const table={name:'m.csv',format:'csv',offset:0,kind:'table',columns:['t','p','label'],rows:[[0,1,'a'],[1,3,'b']],total_rows:450,text:'t,p,label\n0,1,a\n1,3,b'};
function render(client:any,source:Partial<DataSource>={},onMode=vi.fn()){return act(async()=>root.render(<DataView client={client} source={{key:'k',name:'m.csv',root_id:'runs',path:'data/m.csv',mode:'table',...source}} onMode={onMode}/>));}
beforeEach(()=>{(globalThis as any).IS_REACT_ACT_ENVIRONMENT=true;host=document.createElement('div');document.body.append(host);root=createRoot(host);});
afterEach(async()=>{await act(async()=>root.unmount());host.remove();});

describe('数据视图',()=>{
 it('后缀分流与列号',()=>{expect(isDataFile('a/B.NPZ')).toBe(true);expect(isDataFile('x.pt')).toBe(true);expect(isDataFile('mesh.vtu')).toBe(false);expect([0,25,26,701].map(columnLetter)).toEqual(['A','Z','AA','ZZ']);});
 it('表格按页读取，点格显示引用与列统计，翻页带偏移',async()=>{const filePreview=vi.fn(async(q:any)=>({...table,offset:q.offset}));await render({filePreview});
  expect(filePreview).toHaveBeenCalledWith(expect.objectContaining({root_id:'runs',path:'data/m.csv',offset:0,limit:200}),expect.anything());
  const cells=host.querySelectorAll('.vis-sheet tbody td');expect(cells).toHaveLength(6);
  await act(async()=>(cells[4] as HTMLElement).click());
  expect(host.querySelector('.vis-cell-ref')?.textContent).toBe('B2');expect(host.querySelector('.vis-cell-value')?.textContent).toBe('3');expect(host.querySelector('.vis-sheet-stats')?.textContent).toContain('平均 2');
  await act(async()=>(host.querySelector('[aria-label="下一页"]') as HTMLButtonElement).click());
  expect(filePreview).toHaveBeenLastCalledWith(expect.objectContaining({offset:200}),expect.anything());});
 it('方式切换只回报给宿主，文本带行号',async()=>{const onMode=vi.fn();await render({filePreview:vi.fn(async()=>table)},{mode:'text'},onMode);
  expect(host.querySelectorAll('.vis-text-scroll pre > span')).toHaveLength(3);
  await act(async()=>([...host.querySelectorAll('[aria-label="数据视图方式"] button')].find(b=>b.textContent==='折线') as HTMLElement).click());
  expect(onMode).toHaveBeenCalledWith('chart');});
 it('折线只取数值列作为 Y，另取更多行',async()=>{const filePreview=vi.fn(async()=>table);await render({filePreview},{mode:'chart'});
  expect(filePreview).toHaveBeenCalledWith(expect.objectContaining({limit:5000}),expect.anything());
  // 递增的 t 自动当 X，Y 只剩 p；改回行号后 t 也可作 Y。
  expect((host.querySelector('[aria-label="折线 X 轴"]') as HTMLSelectElement).value).toBe('0');
  expect([...host.querySelectorAll('[aria-label="折线 Y 列"] button')].map(b=>b.textContent)).toEqual(['p']);
  await act(async()=>{const s=host.querySelector('[aria-label="折线 X 轴"]') as HTMLSelectElement;Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype,'value')!.set!.call(s,'-1');s.dispatchEvent(new Event('change',{bubbles:true}));});
  expect([...host.querySelectorAll('[aria-label="折线 Y 列"] button')].map(b=>b.textContent)).toEqual(['t','p']);});
 it('数组集合可切换成员，读取失败给出提示',async()=>{const filePreview=vi.fn(async(q:any)=>({...table,members:[{name:'a',shape:[2,3],dtype:'float32'},{name:'b',shape:[4],dtype:'int64'}],member:q.member||'a'}));await render({filePreview});
  await act(async()=>{const s=host.querySelector('[aria-label="数组成员"]') as HTMLSelectElement;Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype,'value')!.set!.call(s,'b');s.dispatchEvent(new Event('change',{bubbles:true}));});
  expect(filePreview).toHaveBeenLastCalledWith(expect.objectContaining({member:'b',offset:0}),expect.anything());
  await act(async()=>root.unmount());root=createRoot(host);await render({filePreview:vi.fn(async()=>{throw new Error('请选择支持的数据文件');})});
  expect(host.querySelector('[role="alert"]')?.textContent).toBe('请选择支持的数据文件');});
});
