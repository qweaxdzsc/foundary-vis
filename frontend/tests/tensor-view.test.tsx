// @vitest-environment jsdom
/** 张量视图：默认映射、维度角色互换、滑块下标、曲线/多图请求参数、色板与色标范围。 */
import {act} from 'react';
import {createRoot,type Root} from 'react-dom/client';
import {afterEach,beforeEach,describe,expect,it,vi} from 'vitest';
import {TensorView,colorAt,colorRange} from '../src/workbench/TensorView';
import {DataView} from '../src/workbench/DataView';

let root:Root,host:HTMLDivElement;
const stats={min:0,max:9,mean:4.5,std:1,missing:0,count:10};
/** 模拟后端：按请求回显映射，形状 [4,3,6,5]。 */
function slice(q:any){const n=4,x=q.x??3,y=q.y===-1?null:(q.y??2);const index=(q.index||[]).length?q.index:[0,0,0,0];
 return {member:q.member||'u',members:[{name:'u',shape:[4,3,6,5],dtype:'float32'},{name:'p',shape:[8],dtype:'float64'}],shape:[4,3,6,5],dtype:'float32',x,y,facet:q.facet??null,index,
  values:y===null?[[1,2,null]]:[[0,1],[2,null]],stride:[1,1],slice_stats:stats,global:{...stats,histogram:{edges:[0,5,10],counts:[3,7]},sampled:false},
  facets:q.facet!==undefined&&q.facet!==null?Array.from({length:n},(_,i)=>({index:i,values:[[i]],stride:[1,1],stats:{...stats,min:i,max:i}})):[],note:''};}
const source={root_id:'runs',path:'job/fields.npz',name:'fields.npz'};
const click=(el:Element|null|undefined)=>act(async()=>(el as HTMLElement).click());
const button=(label:string,group:string)=>[...host.querySelectorAll(`[aria-label="${group}"] button`)].find(b=>b.textContent===label);
function setValue(el:HTMLInputElement|HTMLSelectElement,value:string){const proto=el instanceof HTMLSelectElement?HTMLSelectElement.prototype:HTMLInputElement.prototype;Object.getOwnPropertyDescriptor(proto,'value')!.set!.call(el,value);el.dispatchEvent(new Event(el instanceof HTMLSelectElement?'change':'input',{bubbles:true}));}

beforeEach(()=>{(globalThis as any).IS_REACT_ACT_ENVIRONMENT=true;HTMLCanvasElement.prototype.getContext=(()=>null) as any;host=document.createElement('div');document.body.append(host);root=createRoot(host);});
afterEach(async()=>{await act(async()=>root.unmount());host.remove();vi.useRealTimers();});

describe('张量视图',()=>{
 it('色板插值与发散色标对称',()=>{expect(colorAt('gray',0)).toEqual([0,0,0]);expect(colorAt('gray',1)).toEqual([255,255,255]);expect(colorAt('gray',.5)).toEqual([128,128,128]);
  expect(colorRange('coolwarm',-2,5)).toEqual([-5,5]);expect(colorRange('viridis',-2,5)).toEqual([-2,5]);expect(colorRange('viridis',3,3)).toEqual([2.5,3.5]);});

 it('首次按后端默认映射，X/Y 互换与滑块只改映射参数',async()=>{const tensorSlice=vi.fn(async(q:any)=>slice(q));await act(async()=>root.render(<TensorView client={{tensorSlice} as any} source={source}/>));
  expect(tensorSlice).toHaveBeenCalledTimes(1);expect(tensorSlice.mock.calls[0][0]).toEqual(expect.objectContaining({root_id:'runs',path:'job/fields.npz',member:''}));
  // 四维：d3=X、d2=Y，d0/d1 是滑块。
  expect([...host.querySelectorAll('.vis-dim')].map(d=>d.getAttribute('data-role'))).toEqual(['slice','slice','y','x']);
  await click(host.querySelector('[aria-label="d2 的角色"] button'));
  expect(tensorSlice).toHaveBeenLastCalledWith(expect.objectContaining({x:2,y:3}),expect.anything());
  await act(async()=>setValue(host.querySelector('[aria-label="d0 下标"]') as HTMLInputElement,'3'));
  expect(tensorSlice).toHaveBeenLastCalledWith(expect.objectContaining({index:[3,0,0,0]}),expect.anything());
  expect(host.querySelector('.vis-tensor-side')?.textContent).toContain('[3, 0, :, :]');
  expect(host.querySelector('canvas[role="img"]')).not.toBeNull();expect(host.querySelector('.vis-colorbar')).not.toBeNull();});

 it('曲线只取一维，多图默认沿第一个滑块维展开，点小图回到热图并定位',async()=>{const tensorSlice=vi.fn(async(q:any)=>slice(q));await act(async()=>root.render(<TensorView client={{tensorSlice} as any} source={source}/>));
  await click(button('曲线','张量显示方式'));
  expect(tensorSlice).toHaveBeenLastCalledWith(expect.objectContaining({y:-1,facet:null}),expect.anything());
  expect(host.querySelector('.vis-chart')).not.toBeNull();
  await click(button('多图','张量显示方式'));
  expect(tensorSlice).toHaveBeenLastCalledWith(expect.objectContaining({facet:0,y:2}),expect.anything());
  const panels=host.querySelectorAll('.vis-tensor-grid .vis-heatmap');expect(panels).toHaveLength(4);
  expect(panels[2].textContent).toContain('d0 = 2');
  await click(panels[2].querySelector('canvas'));
  expect(tensorSlice).toHaveBeenLastCalledWith(expect.objectContaining({index:[2,0,0,0],facet:null}),expect.anything());
  expect(button('热图','张量显示方式')?.getAttribute('aria-pressed')).toBe('true');});

 it('矩阵列出数值与缺测，自定义色标与成员切换',async()=>{const tensorSlice=vi.fn(async(q:any)=>slice(q));await act(async()=>root.render(<TensorView client={{tensorSlice} as any} source={source}/>));
  await click(button('矩阵','张量显示方式'));
  const cells=[...host.querySelectorAll('.vis-tensor-matrix td')].map(td=>td.textContent);expect(cells).toEqual(['0','1','2','缺测']);
  await act(async()=>setValue(host.querySelector('[aria-label="色标范围"]') as HTMLSelectElement,'custom'));
  expect((host.querySelector('[aria-label="色标上限"]') as HTMLInputElement).value).toBe('9');
  await act(async()=>setValue(host.querySelector('[aria-label="数组成员"]') as HTMLSelectElement,'p'));
  expect(tensorSlice).toHaveBeenLastCalledWith(expect.objectContaining({member:'p'}),expect.not.objectContaining({x:expect.anything()}));});

 it('播放沿滑块维前进，读取失败给出提示',async()=>{vi.useFakeTimers();const tensorSlice=vi.fn(async(q:any)=>slice(q));await act(async()=>root.render(<TensorView client={{tensorSlice} as any} source={source}/>));
  await click(host.querySelector('[aria-label="播放 d0"]'));
  await act(async()=>{vi.advanceTimersByTime(720);});
  expect(tensorSlice).toHaveBeenLastCalledWith(expect.objectContaining({index:[2,0,0,0]}),expect.anything());
  await click(host.querySelector('[aria-label="暂停 d0"]'));
  vi.useRealTimers();
  await act(async()=>root.unmount());root=createRoot(host);
  await act(async()=>root.render(<TensorView client={{tensorSlice:vi.fn(async()=>{throw new Error('该数组不是数值类型，无法按张量显示');})} as any} source={source}/>));
  expect(host.querySelector('[role="alert"]')?.textContent).toBe('该数组不是数值类型，无法按张量显示');});

 it('数据视图对数组文件提供「张量」方式，表格文件没有',async()=>{const tensorSlice=vi.fn(async(q:any)=>slice(q)),filePreview=vi.fn(async()=>({name:'a',format:'csv',offset:0,kind:'table',columns:['a'],rows:[[1]],total_rows:1,text:''}));
  await act(async()=>root.render(<DataView client={{tensorSlice,filePreview} as any} source={{key:'k',...source,mode:'tensor'}} onMode={vi.fn()}/>));
  expect(filePreview).not.toHaveBeenCalled();expect(tensorSlice).toHaveBeenCalled();
  expect(button('张量','数据视图方式')?.getAttribute('aria-pressed')).toBe('true');
  await act(async()=>root.render(<DataView client={{tensorSlice,filePreview} as any} source={{key:'c',name:'m.csv',root_id:'runs',path:'m.csv',mode:'table'}} onMode={vi.fn()}/>));
  expect(button('张量','数据视图方式')).toBeUndefined();});
});
