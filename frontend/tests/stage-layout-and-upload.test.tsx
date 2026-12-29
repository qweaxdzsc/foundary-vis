// @vitest-environment jsdom
/** 统一舞台布局（方案 A）、新建窗口显式聚焦与 Studio 配色 AntD 上传弹窗测试。 */
import {act} from 'react';
import {createRoot,type Root} from 'react-dom/client';
import {afterEach,beforeEach,describe,expect,it,vi} from 'vitest';
import {computeStageBoxes,layoutButtonInfos,resolveStageLayout} from '../src/workbench/stageLayout';
import {visAntdTheme} from '../src/workbench/themeAntd';

const mocked=vi.hoisted(()=>({workspace:null as any,force:()=>{}}));
vi.mock('../src/session/useSession',async()=>{const {useReducer}=await import('react');return {useVisSession:()=>{const [,update]=useReducer((v:number)=>v+1,0);mocked.force=()=>update();return mocked.workspace;}};});
vi.mock('../src/render/RenderViewport',()=>({RenderViewport:()=>null}));
vi.mock('../src/file-browser/ServerFileBrowser',()=>({ServerFileBrowser:()=>null}));
import {VisWorkbench} from '../src/workbench/Workbench';
import {AssetInfoPanel} from '../src/workbench/AssetInfoPanel';

function makeState(viewCount=1){
 const views=Array.from({length:viewCount},(_,i)=>({id:i,name:`RenderView${i+1}`,type:'render',axes:true,shadows:false,renderer:'local'}));
 return {
  scene_revision:1,presentation_revision:0,event_seq:1,status:'ready',presentation:{},
  snapshot:{
   spec:{schema_version:2,kind:'phys_field',renderer:'local',sources:[],pipeline:[],probes:[],views,layers:[],layout:{view:0},time:{},link_groups:[]},
   datasets:{},times:[],missing:[],seed_surfaces:[],
  },
 };
}

describe('stageLayout 纯函数布局与方案 A 规则',()=>{
 it('按窗口数量准确计算按钮启用状态与引导提示',()=>{
  expect(layoutButtonInfos(0).every(b=>b.disabled&&b.title.includes('请先新建视图'))).toBe(true);
  expect(layoutButtonInfos(1).map(b=>[b.mode,b.disabled])).toEqual([['single',false],['columns',true],['rows',true],['focus',true]]);
  expect(layoutButtonInfos(2).map(b=>[b.mode,b.disabled])).toEqual([['single',false],['columns',false],['rows',false],['focus',true]]);
  expect(layoutButtonInfos(3).every(b=>!b.disabled)).toBe(true);
 });
 it('关窗低于布局门槛时平滑降级',()=>{
  expect(resolveStageLayout('columns',1)).toBe('single');
  expect(resolveStageLayout('focus',2)).toBe('columns');
  expect(resolveStageLayout('rows',2)).toBe('rows');
 });
 it('左右排列与上下排列对任意 2~4 个窗口产出确定性不重叠坐标',()=>{
  expect(computeStageBoxes(['view:0','view:1'],'columns','view:0')).toEqual({'view:0':[0,0,0.5,1],'view:1':[0.5,0,0.5,1]});
  expect(computeStageBoxes(['view:0','view:1'],'rows','view:0')).toEqual({'view:0':[0,0,1,0.5],'view:1':[0,0.5,1,0.5]});
  expect(computeStageBoxes(['view:0','view:1','data:1'],'focus','data:1')).toEqual({'data:1':[0,0,1,0.62],'view:0':[0,0.62,0.5,0.38],'view:1':[0.5,0.62,0.5,0.38]});
 });
});

describe('AntD Studio Reef 主题配色',()=>{
 it('亮暗两套主色对齐 Studio Reef 色板，不使用默认亮蓝',()=>{
  expect(visAntdTheme('light').token?.colorPrimary).toBe('#146b8c');
  expect(visAntdTheme('dark').token?.colorPrimary).toBe('#6ecbd3');
 });
});

describe('工作台集成：新建窗口、左右/上下布局与 AntD 上传弹窗',()=>{
 let root:Root,host:HTMLDivElement,client:any;
 const button=(name:string)=>[...host.querySelectorAll('button')].find(b=>b.textContent===name||b.textContent?.replace(/\s+/g,'')===name||b.getAttribute('aria-label')===name) as HTMLButtonElement;

 beforeEach(async()=>{
  (globalThis as any).IS_REACT_ACT_ENVIRONMENT=true;
  host=document.createElement('div');document.body.append(host);root=createRoot(host);
  client={
   capabilities:vi.fn(async()=>({})),
   query:vi.fn(async()=>({})),
   formats:vi.fn(async()=>({categories:[]})),
   examples:vi.fn(async()=>({items:[]})),
   artifacts:vi.fn(async()=>({items:[]})),
   assets:vi.fn(async()=>({items:[]})),
   filePreview:vi.fn(async()=>({name:'forces.csv',format:'csv',offset:0,kind:'table',columns:['step','cl'],rows:[[1,0.1]],total_rows:1,text:''})),
   upload:vi.fn(async()=>({items:[{artifact_id:'data-csv1',view:'table',root_id:'_uploads',path:'data-csv1',artifact:{id:'data-csv1',artifact_id:'data-csv1',name:'forces.csv',view:'table'}}]})),
   appendAsset:vi.fn(async()=>({})),
  };
  mocked.workspace={
   id:'s',state:makeState(1),status:'ready',busy:false,error:'',
   setError:(m:string)=>{mocked.workspace.error=m;mocked.force();},
   refresh:vi.fn(async()=>mocked.workspace.state),
   whenIdle:async()=>{},
   run:async(fn:()=>Promise<any>)=>fn(),
   command:vi.fn(async(body:any)=>{
    if(body.operation==='view_create'){
     const views=mocked.workspace.state.snapshot.spec.views;
     const nextId=views.length?Math.max(...views.map((v:any)=>v.id))+1:0;
     views.push({id:nextId,name:`RenderView${nextId+1}`,type:body.view_type||'render',axes:true,shadows:false,renderer:'local'});
     mocked.workspace.state={...mocked.workspace.state,scene_revision:mocked.workspace.state.scene_revision+1};
     mocked.force();
     return mocked.workspace.state;
    }
    return mocked.workspace.state;
   }),
  };
  await act(async()=>root.render(<VisWorkbench client={client}/>));
 });
 afterEach(async()=>{await act(async()=>root.unmount());host.remove();});

 it('1 个窗口时左右/上下/一大两小按钮禁用；新建第 2 个三维视图后自动退出单视图并可切换左右与上下排列',async()=>{
  expect(button('单视图').disabled).toBe(false);
  expect(button('左右排列').disabled).toBe(true);
  expect(button('上下排列').disabled).toBe(true);
  expect(button('一大两小').disabled).toBe(true);

  await act(async()=>button('空白三维视图（左右）').click());
  const windows=[...host.querySelectorAll<HTMLElement>('.vis-view-grid>.vis-window')];
  expect(windows).toHaveLength(2);
  expect(windows.every(w=>w.style.display!=='none')).toBe(true);
  expect(windows.map(w=>[w.style.left,w.style.width,w.style.height])).toEqual([['0%','50%','100%'],['50%','50%','100%']]);
  expect(button('左右排列').disabled).toBe(false);
  expect(button('上下排列').disabled).toBe(false);
  expect(button('一大两小').disabled).toBe(true);

  // 点击上下排列：两个纯三维窗口真实切为上下堆叠
  await act(async()=>button('上下排列').click());
  const afterRows=[...host.querySelectorAll<HTMLElement>('.vis-view-grid>.vis-window')];
  expect(afterRows.map(w=>[w.style.top,w.style.width,w.style.height])).toEqual([['0%','100%','50%'],['50%','100%','50%']]);

  // 切到单视图后再新建一个数据窗口：立即退出单视图，3 个窗口均可见且解锁一大两小
  await act(async()=>button('单视图').click());
  await act(async()=>button('空白表格视图').click());
  expect(button('一大两小').disabled).toBe(false);
  expect(host.querySelector('.vis-stage')?.getAttribute('data-layout')).not.toBe('single');
 });

 it('AntD 上传弹窗拦截孤立 .vtm 提示缺失子块，上传 CSV 自动路由到表格视图',async()=>{
  await act(async()=>button('上传文件并打开').click());
  const input=host.querySelector<HTMLInputElement>('[aria-label="上传文件"]')!;
  const loneVtm=new File(['<VTKFile><vtkMultiBlockDataSet><DataSet file="cases/part_0.vti"/></vtkMultiBlockDataSet></VTKFile>'],'cases.vtm');
  (loneVtm as any).text=async()=>'<VTKFile><vtkMultiBlockDataSet><DataSet file="cases/part_0.vti"/></vtkMultiBlockDataSet></VTKFile>';
  await act(async()=>{
   Object.defineProperty(input,'files',{configurable:true,value:[loneVtm]});
   input.dispatchEvent(new Event('change',{bubbles:true}));
  });
  expect(client.upload).not.toHaveBeenCalled();
  expect(host.textContent).toContain('cases/part_0.vti');

  const csv=new File(['step,cl\n1,0.1\n'],'forces.csv');
  await act(async()=>{
   const nextInput=host.querySelector<HTMLInputElement>('[aria-label="上传文件"]')!;
   Object.defineProperty(nextInput,'files',{configurable:true,value:[csv]});
   nextInput.dispatchEvent(new Event('change',{bubbles:true}));
  });
  expect(client.upload).toHaveBeenCalledOnce();
  expect(client.appendAsset).not.toHaveBeenCalled();
  expect(host.querySelector('[aria-label="数据视图 forces.csv"]')).not.toBeNull();
 });

 it('上传弹窗实时展示字节进度、服务端校验阶段，并支持取消在途上传解锁弹窗',async()=>{
  let onProgressCb:((p:any)=>void)|undefined;
  let activeSignal:AbortSignal|undefined;
  let resolveUpload!:(v:any)=>void;
  client.upload.mockImplementation((_files:File[],signal?:AbortSignal,extra?:any)=>{
   activeSignal=signal;
   onProgressCb=extra?.onProgress;
   return new Promise((resolve,reject)=>{
    resolveUpload=resolve;
    signal?.addEventListener('abort',()=>reject(new DOMException('上传已取消','AbortError')),{once:true});
   });
  });

  await act(async()=>button('上传文件并打开').click());
  const bigFile=new File([new Uint8Array(1024)],'trans-Sample001.vtp');
  await act(async()=>{
   const input=host.querySelector<HTMLInputElement>('[aria-label="上传文件"]')!;
   Object.defineProperty(input,'files',{configurable:true,value:[bigFile]});
   input.dispatchEvent(new Event('change',{bubbles:true}));
  });
  expect(host.textContent).toContain('trans-Sample001.vtp');
  expect(host.textContent).toContain('上传中 0%');
  expect(button('取消上传').disabled).toBe(false);
  expect(button('关闭').disabled).toBe(true);

  // 上报真实上传进度：百分比与 MB/MB 同步更新（AntD Progress 内置 300ms 延迟显现）
  await act(async()=>{onProgressCb?.({loaded:25*1024*1024,total:70*1024*1024,percent:36,phase:'uploading'});});
  expect(host.textContent).toContain('上传中 36%（25.0 MB / 70.0 MB）');
  await vi.waitFor(()=>expect(host.querySelector('[role="progressbar"]')?.getAttribute('aria-valuenow')).toBe('36'));

  // 字节传完切到服务端校验阶段
  await act(async()=>{onProgressCb?.({loaded:70*1024*1024,total:70*1024*1024,percent:99,phase:'processing'});});
  expect(host.textContent).toContain('服务端校验并打开中…');

  // 点击取消上传：立即中断 AbortSignal、标记已取消、解锁关闭按钮且不报错
  await act(async()=>{button('取消上传').click();});
  expect(activeSignal?.aborted).toBe(true);
  expect(host.textContent).toContain('trans-Sample001.vtp · 已取消上传');
  expect(button('关闭').disabled).toBe(false);
  expect(button('取消上传')).toBeUndefined();
  expect(mocked.workspace.error).toBe('');
  expect(client.appendAsset).not.toHaveBeenCalled();

  // 再次上传正常完成并自动关闭弹窗
  const nextFile=new File(['vtp'],'ok.vtp');
  await act(async()=>{
   const input=host.querySelector<HTMLInputElement>('[aria-label="上传文件"]')!;
   Object.defineProperty(input,'files',{configurable:true,value:[nextFile]});
   input.dispatchEvent(new Event('change',{bubbles:true}));
  });
  await act(async()=>{resolveUpload({items:[{artifact_id:'art-2',view:'mesh',artifact:{id:'art-2',name:'ok.vtp',view:'mesh'}}]});});
  expect(client.appendAsset).toHaveBeenCalledWith('s','art-2');
  expect(host.querySelector('.ant-modal')).toBeNull();
 });

 it('来源面板仅对多时间步资产展示帧数与物理时间范围',async()=>{
  const box=document.createElement('div');
  document.body.appendChild(box);
  const subRoot=createRoot(box);
  const meta={displayName:'solution.pvd',fileName:'solution.pvd',suffix:'.pvd',shortType:'三维',fullType:'三维网格',sourceKind:'作业结果',versionId:'v1',jobId:'run-1',relativePath:'v1/run-1/solution.pvd'};
  try{
   await act(async()=>subRoot.render(<AssetInfoPanel meta={meta} times={[0,0.25,0.5,1]}/>));
   expect(box.textContent).toContain('瞬态 · 4 帧 (0 ~ 1)');
   await act(async()=>subRoot.render(<AssetInfoPanel meta={meta} times={[]}/>));
   expect(box.textContent).not.toContain('瞬态');
  }finally{
   await act(async()=>subRoot.unmount());
   box.remove();
  }
 });
});
