// @vitest-environment jsdom
/** 任务级共享工作区持久化、四重自动保存引擎、10s 租约续期与四态锁交互前端单元测试。 */
import {afterEach,beforeEach,describe,expect,it,vi} from 'vitest';
import {act} from 'react';
import {createRoot,type Root} from 'react-dom/client';
import {AutoSaveController,classifyFrontendOperation} from '../src/session/autoSave';
import {VisWorkbench} from '../src/workbench/Workbench';
import {Launcher} from '../src/workbench/Launcher';
import type {VisClient} from '../src/api/client';
import type {WorkspaceLockSnapshot} from '../src/api/types';

vi.mock('../src/render/RenderViewport',()=>({
 RenderViewport:({onRenderSettled}:{onRenderSettled?:(r:number,p:number)=>void})=>{
  void onRenderSettled;
  return <div data-testid="mock-viewport"/>;
 },
}));

class MockSocket {
 static all:MockSocket[]=[];
 onopen?:()=>void;
 onmessage?:(event:MessageEvent)=>void;
 onclose?:()=>void;
 constructor(_url:string){MockSocket.all.push(this);}
 close(){this.onclose?.();}
 emit(payload:unknown){this.onmessage?.({data:JSON.stringify(payload)} as MessageEvent);}
}

function makeLock(overrides:Partial<WorkspaceLockSnapshot>={}):WorkspaceLockSnapshot{
 return {
  task_key:'p/t',project_id:'p',task_id:'t',locked:false,is_owner:false,
  holder_session_id:null,holder_user_id:null,holder_username:null,holder_source:null,
  fencing_token:0,acquired_at:null,expires_at:null,last_edit_at:null,dirty:false,
  saved_revision:0,expires_in_seconds:0,idle_seconds:0,lease_ttl_seconds:30,idle_release_seconds:30,
  ...overrides,
 };
}

function makeState(overrides:Record<string,any>={}){
 return {
  scene_revision:1,presentation_revision:0,ui_revision:0,event_seq:1,status:'ready' as const,
  presentation:{},workspace_ui:{},workspace_revision:0,restore_warnings:[],
  lock:makeLock(),
  snapshot:{
   spec:{
    schema_version:2,kind:'phys_field',renderer:'local',
    sources:[{id:'s1',name:'field.vti',ref:{asset_id:'a1',revision:'rev1'}}],
    pipeline:[{id:'base-s1',input:'s1',type:'surface',name:'field.vti',parameters:{}}],
    probes:[],
    layers:[{id:'l1',input:'base-s1',view:0,visible:true,color:{},style:{mode:'surface',opacity:1},helpers:{}}],
    views:[{id:0,name:'RenderView1',type:'render',axes:true,shadows:false}],
    layout:{view:0},link_groups:[],time:{},
   },
   datasets:{'base-s1':{points:64,cells:27,bounds:[0,3,0,3,0,3],dimension:3,fields:[{name:'pressure',association:'point',components:1,range:[0,63]}]}},
   times:[],source_times:{},missing:[],seed_surfaces:[],
  },
  ...overrides,
 };
}

function createMockClient(overrides:Partial<Record<keyof VisClient,any>>={}){
 const stateObj=makeState();
 return {
  contextId:'ctx-1',
  initialize:vi.fn(async()=>'ctx-1'),
  context:vi.fn(async()=>({context_id:'ctx-1',username:'bob',target:{project_id:'p',task_id:'t',writable:true}})),
  capabilities:vi.fn(async()=>({platform:'linux'})),
  formats:vi.fn(async()=>({categories:[],limits:{max_session_assets:10,auto_open_windows:4}})),
  createSession:vi.fn(async()=>({...stateObj,session_id:'sid-1',secret:'sec'})),
  state:vi.fn(async()=>stateObj),
  heartbeat:vi.fn(async()=>({status:'alive',workspace_revision:1,idle_released:false,lock:makeLock()})),
  close:vi.fn(async()=>{}),
  settleRendering:vi.fn(async()=>{}),
  command:vi.fn(async()=>({...stateObj,lock:undefined,result:{ok:true}})),
  query:vi.fn(async()=>({range:[0,63]})),
  updateWorkspaceUi:vi.fn(async()=>({ui_revision:1,event_seq:2,workspace_ui:{}})),
  taskWorkspace:vi.fn(async()=>({exists:false,project_id:'p',task_id:'t',writable:true,workspace_revision:0,latest_revision:0,source_count:0,data_asset_count:0,lock:makeLock(),revisions:[]})),
  workspaceLock:vi.fn(async()=>({acquired:true,renewed:false,idle_released:false,fencing_token:2,lock:makeLock({locked:true,is_owner:true,holder_session_id:'sid-1',holder_username:'bob',fencing_token:2,saved_revision:2}),synced_revision:2,state:makeState({workspace_revision:2,lock:makeLock({locked:true,is_owner:true,holder_session_id:'sid-1',holder_username:'bob',fencing_token:2,saved_revision:2})}),restore_warnings:[]})),
  workspaceSave:vi.fn(async()=>({workspace_revision:3,content_hash:'h3',deduplicated:false,lock:makeLock({locked:true,is_owner:true,holder_session_id:'sid-1',fencing_token:2,saved_revision:3})})),
  workspaceRelease:vi.fn(async()=>({released:true,workspace_revision:3,lock:makeLock({locked:false,is_owner:false,fencing_token:3,saved_revision:3})})),
  workspaceRestore:vi.fn(async()=>({restored:true,workspace_revision:4,restore_warnings:[],state:makeState({workspace_revision:4}),lock:makeLock({saved_revision:4})})),
  assets:vi.fn(async()=>({items:[]})),
  eventsUrl:vi.fn(()=>'ws://localhost/api/phys/sessions/sid-1/events'),
  ...overrides,
 } as unknown as VisClient;
}

describe('四重混合自动保存控制器（AutoSaveController）',()=>{
 beforeEach(()=>{vi.useFakeTimers();});
 afterEach(()=>{vi.useRealTimers();});

 it('操作三分类与后端保持一致：视口探索免锁、关键结构 milestone、微调 debounced',()=>{
  expect(classifyFrontendOperation('camera')).toBe('readonly');
  expect(classifyFrontendOperation('playback')).toBe('readonly');
  expect(classifyFrontendOperation('preview_update')).toBe('readonly');
  expect(classifyFrontendOperation('object_create')).toBe('milestone');
  expect(classifyFrontendOperation('source_remove')).toBe('milestone');
  expect(classifyFrontendOperation('display')).toBe('debounced');
  expect(classifyFrontendOperation('time')).toBe('debounced');
 });

 it('2s 防抖合并连续微调，15s maxWait 兜底上限，切页 keepalive 强刷，只读模式零落盘',async()=>{
  const calls:Array<{reason:string;keepalive?:boolean}>=[];
  let rev=0;
  let writable=true;
  const ctrl=new AutoSaveController({
   enabled:()=>writable,
   onSave:async(reason,opts)=>{calls.push({reason,keepalive:opts?.keepalive});return {workspace_revision:++rev};},
  });

  // 连续 3 次微调在 1.5s 内 -> 合并为 2s 后单次 debounce 保存
  ctrl.markDirty();
  await vi.advanceTimersByTimeAsync(700);
  ctrl.markDirty();
  await vi.advanceTimersByTimeAsync(700);
  ctrl.markDirty();
  expect(calls).toHaveLength(0);
  await vi.advanceTimersByTimeAsync(2000);
  expect(calls).toEqual([{reason:'debounce',keepalive:undefined}]);
  expect(ctrl.isDirty()).toBe(false);

  // 持续每隔 1s 微调超过 15s -> maxWait 在第 15s 强制落盘一次
  calls.length=0;
  for(let i=0;i<16;i++){
   ctrl.markDirty();
   await vi.advanceTimersByTimeAsync(1000);
  }
  expect(calls.some(c=>c.reason==='max_wait')).toBe(true);

  // 后端关键点 0s 落盘调用 markSaved 取消待触发防抖
  calls.length=0;
  ctrl.markDirty();
  ctrl.markSaved(10);
  await vi.advanceTimersByTimeAsync(5000);
  expect(calls).toHaveLength(0);
  expect(ctrl.getStatus().lastSavedRevision).toBe(10);

  // 切页 keepalive 立即落盘
  ctrl.markDirty();
  await ctrl.flush('visibility_hidden',{keepalive:true});
  expect(calls).toEqual([{reason:'visibility_hidden',keepalive:true}]);

  // 只读权限下零落盘
  calls.length=0;
  writable=false;
  ctrl.markDirty();
  await vi.advanceTimersByTimeAsync(35000);
  await ctrl.flush('pagehide',{keepalive:true});
  expect(calls).toHaveLength(0);
  ctrl.dispose();
 });
});

describe('工作台四态锁交互、10s 租约续期、新版本广播与启动页续接',()=>{
 let root:Root,host:HTMLDivElement;
 beforeEach(()=>{
  (globalThis as any).IS_REACT_ACT_ENVIRONMENT=true;
  MockSocket.all=[];
  vi.stubGlobal('WebSocket',MockSocket);
  host=document.createElement('div');
  document.body.appendChild(host);
  root=createRoot(host);
 });
 afterEach(async()=>{
  await act(async()=>root.unmount());
  host.remove();
  vi.unstubAllGlobals();
  vi.useRealTimers();
 });

 it('他人持锁展示横幅与接管确认，接管后切换编辑中并支持完成编辑释放与 10s 续约空闲释锁',async()=>{
  vi.useFakeTimers();
  const aliceLock=makeLock({locked:true,is_owner:false,holder_session_id:'sid-alice',holder_username:'alice',fencing_token:1,saved_revision:2});
  const initial=makeState({workspace_revision:2,restore_warnings:['部分旧文件已跳过'],lock:aliceLock});
  const client=createMockClient({
   createSession:vi.fn(async()=>({...initial,session_id:'sid-1',secret:'sec'})),
   state:vi.fn(async()=>initial),
   heartbeat:vi.fn(async()=>({status:'alive',workspace_revision:2,idle_released:true,lock:makeLock({locked:false,is_owner:false,fencing_token:3,saved_revision:2})})),
  });

  await act(async()=>{
   root.render(<VisWorkbench client={client} session={{ownership:'owned',restoreTaskWorkspace:true,clientSource:'studio'}}/>);
  });

  // 1. 透传 restoreTaskWorkspace + clientSource='studio'
  expect(client.createSession).toHaveBeenCalledWith('local',undefined,{restoreTaskWorkspace:true,clientSource:'studio'});
  // 2. 显示他人持锁横幅与恢复告警
  expect(host.textContent).toContain('alice');
  expect(host.textContent).toContain('正在编辑');
  expect(host.textContent).toContain('部分旧文件已跳过');
  const wb=host.querySelector('.vis-workbench') as HTMLElement;
  expect(wb.dataset.lockMode).toBe('locked');

  // 3. 点击「接管编辑」打开确认框并确认接管
  const takeoverBtn=Array.from(host.querySelectorAll('button')).find(b=>b.textContent?.includes('接管编辑'))!;
  await act(async()=>{takeoverBtn.click();});
  expect(host.textContent).toContain('接管任务编辑');
  const confirmBtn=Array.from(host.querySelectorAll('button')).find(b=>b.textContent?.includes('确认接管编辑'))!;
  await act(async()=>{confirmBtn.click();});
  expect(client.workspaceLock).toHaveBeenCalledWith('sid-1','takeover');
  expect(wb.dataset.lockMode).toBe('editing');
  expect(host.textContent).toContain('完成编辑');

  // 4. 持锁 10s 触发租约续期心跳，收到 idle_released=true 后自动退回浏览态并给出中文提示
  await act(async()=>{await vi.advanceTimersByTimeAsync(10000);});
  expect(client.heartbeat).toHaveBeenCalledWith('sid-1',2);
  expect(wb.dataset.lockMode).toBe('browsing');
  expect(host.textContent).toContain('30 秒未产生新变更');

  // 5. WS 推送其他协作者保存新版本 r5 -> 出现「加载最新」横幅，点击恢复
  await act(async()=>{
   MockSocket.all[0].emit({type:'workspace_saved',workspace_revision:5,updated_by:'alice'});
  });
  expect(host.textContent).toContain('有新版本');
  expect(host.textContent).toContain('r5');
  const loadLatestBtn=Array.from(host.querySelectorAll('button')).find(b=>b.textContent?.includes('加载最新'))!;
  await act(async()=>{loadLatestBtn.click();});
  expect(client.workspaceRestore).toHaveBeenCalledWith('sid-1',undefined);
 });

 it('只读用户展示只读复查且绝不发出锁或保存请求',async()=>{
  const roState=makeState({workspace_revision:2,lock:makeLock({saved_revision:2})});
  const client=createMockClient({
   context:vi.fn(async()=>({context_id:'ctx-ro',username:'viewer',target:{project_id:'p',task_id:'t',writable:false}})),
   createSession:vi.fn(async()=>({...roState,session_id:'sid-ro',secret:'sec'})),
   state:vi.fn(async()=>roState),
  });
  await act(async()=>{
   root.render(<VisWorkbench client={client} session={{ownership:'owned',restoreTaskWorkspace:true,clientSource:'studio'}}/>);
  });
  const wb=host.querySelector('.vis-workbench') as HTMLElement;
  expect(wb.dataset.lockMode).toBe('readonly');
  expect(host.textContent).toContain('只读复查');
  expect(client.workspaceLock).not.toHaveBeenCalled();
  expect(client.workspaceSave).not.toHaveBeenCalled();
  expect(client.workspaceRelease).not.toHaveBeenCalled();
 });

 it('独立启动页检测到已有 OSS 任务工作区时默认选中继续上次工作区并提示持锁人',async()=>{
  const client=createMockClient({
   taskWorkspace:vi.fn(async()=>({
    exists:true,project_id:'p',task_id:'t',writable:true,
    workspace_revision:3,latest_revision:3,updated_by:'alice',
    source_count:2,data_asset_count:1,
    lock:makeLock({locked:true,holder_username:'alice',saved_revision:3}),
    revisions:[],
   })),
  });
  await act(async()=>{root.render(<Launcher client={client}/>);});
  expect(host.textContent).toContain('已检测到任务工作区 · r3');
  expect(host.textContent).toContain('当前由 alice 正在编辑');
  expect(host.textContent).toContain('继续任务工作区');
 });
});
