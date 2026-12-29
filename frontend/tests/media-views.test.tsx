// @vitest-environment jsdom
/** 独立图片视口、独立视频视口、点云显示样式与 10 大类案例筛选单测。 */
import {act} from 'react';
import {createRoot,type Root} from 'react-dom/client';
import {afterEach,beforeEach,describe,expect,it,vi} from 'vitest';
import {DataView,defaultDataMode,fitsMode,isDataFile} from '../src/workbench/DataView';
import {DisplayEditor} from '../src/workbench/DisplayEditor';
import {ExamplePicker} from '../src/workbench/ExamplePicker';
import {parseDataAssetMeta,parseSourceMeta} from '../src/workbench/assetMeta';
import FORMATS from '../../server/src/ai4e_viz/resources/formats.json';
import type {ExampleItem,FormatCategory,VisClient} from '../src/api/client';
import type {MediaMeta} from '../src/api/types';

let root:Root,host:HTMLDivElement;

beforeEach(()=>{
 (globalThis as any).IS_REACT_ACT_ENVIRONMENT=true;
 host=document.createElement('div');
 document.body.append(host);
 root=createRoot(host);
});

afterEach(async()=>{
 await act(async()=>root.unmount());
 host.remove();
});

function mockMediaClient(meta:MediaMeta){
 return {
  mediaMeta:vi.fn().mockResolvedValue(meta),
  mediaUrl:vi.fn((item:{root_id:string;path:string;page?:number;download?:boolean})=>`/api/server-files/media?root_id=${item.root_id}&path=${item.path}${item.page?`&page=${item.page}`:''}${item.download?'&download=true':''}`),
 } as unknown as VisClient;
}

describe('格式路由与元信息短标签',()=>{
 it('三维模型与点云不进数据视图，图片与视频分别路由到独立视口',()=>{
  expect(isDataFile('cad/part.step')).toBe(false);
  expect(isDataFile('cad/part.iges')).toBe(false);
  expect(isDataFile('scan/cloud.pcd')).toBe(false);
  expect(isDataFile('scan/cloud.las')).toBe(false);
  expect(isDataFile('plots/result.png')).toBe(true);
  expect(defaultDataMode('plots/result.tif')).toBe('image');
  expect(defaultDataMode('plots/diagram.svg')).toBe('image');
  expect(defaultDataMode('movies/sim.avi')).toBe('video');
  expect(defaultDataMode('movies/sim.wmv')).toBe('video');
  expect(fitsMode('movies/sim.mkv','video')).toBe(true);
  expect(fitsMode('movies/sim.mkv','image')).toBe(false);

  expect(parseDataAssetMeta({key:'k1',name:'thermal.png',root_id:'_examples',path:'image/thermal.png'}).shortType).toBe('图片');
  expect(parseDataAssetMeta({key:'k2',name:'sim.avi',root_id:'_examples',path:'video/sim.avi'}).shortType).toBe('视频');
  expect(parseSourceMeta({id:'s1',name:'cad_frustum.step'}).shortType).toBe('模型');
  expect(parseSourceMeta({id:'s2',name:'urban_lidar.las'}).shortType).toBe('点云');
 });
});

describe('ImageView 独立图片视口',()=>{
 it('渲染多页 TIFF 与 SVG（严格走 <img> 沙箱）并支持缩放、旋转和翻页',async()=>{
  const client=mockMediaClient({
   kind:'image',format:'TIFF',mime_type:'image/tiff',size_bytes:8144,
   width:48,height:48,color_mode:'I;16',frames:2,animated:false,needs_transcode:true,
  });
  const onLoading=vi.fn();
  await act(async()=>root.render(<DataView client={client} source={{key:'_examples:image/microscopy_slices.tif',name:'显微切片',root_id:'_examples',path:'image/microscopy_slices.tif',mode:'image'}} onMode={vi.fn()} onLoadingChange={onLoading}/>));
  expect(host.textContent).toContain('TIFF · 48×48');
  expect(host.textContent).toContain('1 / 2');

  const img=host.querySelector('img[alt="显微切片"]') as HTMLImageElement;
  expect(img).toBeTruthy();
  expect(img.getAttribute('src')).toContain('path=image/microscopy_slices.tif');
  await act(async()=>{img.dispatchEvent(new Event('load'));});
  expect(onLoading).toHaveBeenLastCalledWith(false);

  await act(async()=>(host.querySelector('button[aria-label="放大"]') as HTMLButtonElement).click());
  expect(host.textContent).toContain('125%');
  await act(async()=>(host.querySelector('button[aria-label="旋转 90 度"]') as HTMLButtonElement).click());
  expect(img.style.transform).toContain('rotate(90deg)');
  await act(async()=>(host.querySelector('button[aria-label="下一页"]') as HTMLButtonElement).click());
  expect(host.textContent).toContain('2 / 2');
  expect(img.getAttribute('src')).toContain('page=1');
 });
});

describe('VideoView 独立视频视口',()=>{
 it('渲染传统视频转码提示、倍速切换、循环与下载原视频链接',async()=>{
  const client=mockMediaClient({
   kind:'video',format:'AVI',mime_type:'video/x-msvideo',size_bytes:9576,
   width:128,height:96,duration:2.0,fps:8,codec:'mpeg4',needs_transcode:true,
  });
  await act(async()=>root.render(<DataView client={client} source={{key:'_examples:video/heat_diffusion.avi',name:'热传导动画',root_id:'_examples',path:'video/heat_diffusion.avi',mode:'video'}} onMode={vi.fn()}/>));
  expect(host.textContent).toContain('AVI · 128×96 · 2.0s · 8 fps · 已转码 H.264');

  const rate=host.querySelector('select[aria-label="播放倍速"]') as HTMLSelectElement;
  await act(async()=>{
   Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype,'value')!.set!.call(rate,'1.5');
   rate.dispatchEvent(new Event('change',{bubbles:true}));
  });
  expect(rate.value).toBe('1.5');

  const loopBtn=host.querySelector('button[aria-label="循环播放"]') as HTMLButtonElement;
  await act(async()=>loopBtn.click());
  expect(loopBtn.getAttribute('aria-pressed')).toBe('true');

  const dl=host.querySelector('a[aria-label="下载原视频"]') as HTMLAnchorElement;
  expect(dl.getAttribute('href')).toContain('download=true');
 });
});

describe('DisplayEditor 点云模式与 ExamplePicker 10 大类',()=>{
 it('切换点云模式后显示点大小调节项',async()=>{
  const onChange=vi.fn();
  await act(async()=>root.render(<DisplayEditor layer={{style:{mode:'surface'}}} fields={[]} kind="source" mode="local" onChange={onChange}/>));
  const sel=host.querySelector('select[aria-label="显示模式"]') as HTMLSelectElement;
  await act(async()=>{
   Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype,'value')!.set!.call(sel,'points');
   sel.dispatchEvent(new Event('change',{bubbles:true}));
  });
  expect(onChange).toHaveBeenCalledWith({style:{mode:'points'}});

  await act(async()=>root.render(<DisplayEditor layer={{style:{mode:'points',point_size:6}}} fields={[]} kind="source" mode="local" onChange={onChange}/>));
  expect(host.querySelector('input[aria-label="点大小"]')).toBeTruthy();
 });

 it('ExamplePicker 展示全部 10 大类并支持按三维模型/点云/图片/视频筛选',async()=>{
  const formats=(FORMATS as {categories:FormatCategory[]}).categories;
  const items:ExampleItem[]=formats.map(cat=>({
   id:`ex-${cat.id}`,name:`${cat.label}样例`,category:cat.id,category_label:cat.label,
   view:cat.view,format:cat.suffixes[0].slice(1),size:2048,
  }));
  await act(async()=>root.render(<ExamplePicker items={items} formats={formats} value="" onChange={vi.fn()} onOpen={vi.fn()}/>));
  expect(formats).toHaveLength(10);
  const buttons=[...host.querySelectorAll('.vis-examples-filter button')] as HTMLButtonElement[];
  await act(async()=>buttons.find(b=>b.textContent?.includes('三维模型'))!.click());
  expect(host.textContent).toContain('三维模型样例');
  expect(host.textContent).not.toContain('图片样例');
  await act(async()=>buttons.find(b=>b.textContent?.includes('视频'))!.click());
  expect(host.textContent).toContain('视频样例');
 });
});
