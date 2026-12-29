// @vitest-environment jsdom
/** 工作台独立 ui_revision 双向同步、渲染就绪栅栏、外部草稿保护及新增客户端接口验收。 */
import {act} from 'react';
import {createRoot,type Root} from 'react-dom/client';
import {beforeEach,afterEach,describe,it,expect,vi} from 'vitest';
import {createVisClient} from '../src/api/client';

const mocked=vi.hoisted(()=>({
 workspace:null as any,
 force:()=>{},
 viewportProps:{} as Record<number,any>,
}));
vi.mock('../src/session/useSession',async()=>{
 const {useReducer}=await import('react');
 return {
  useVisSession:()=>{
   const [,update]=useReducer((value:number)=>value+1,0);
   mocked.force=()=>update();
   return mocked.workspace;
  },
 };
});
vi.mock('../src/render/RenderViewport',()=>({
 RenderViewport:(props:any)=>{
  mocked.viewportProps[props.view.id]=props;
  return null;
 },
}));
vi.mock('../src/file-browser/ServerFileBrowser',()=>({
 ServerFileBrowser:()=>null,
}));

import {VisWorkbench} from '../src/workbench/Workbench';

const deferred=<T,>()=>{
 let resolve!:(value:T)=>void,reject!:(error:Error)=>void;
 return {promise:new Promise<T>((yes,no)=>{resolve=yes;reject=no;}),resolve,reject};
};

function makeState(overrides:Record<string,any>={}){
 return {
  scene_revision:1,
  presentation_revision:0,
  ui_revision:0,
  event_seq:1,
  status:'ready',
  presentation:{},
  workspace_ui:{},
  snapshot:{
   spec:{
    schema_version:2,
    kind:'phys_field',
    renderer:'local',
    sources:[{id:'source',name:'流场',ref:{asset_id:'asset-1'}}],
    pipeline:[
     {id:'base',name:'基础显示',input:'source',type:'surface',parameters:{}},
     {id:'slice-1',name:'切面1',input:'base',type:'slice',parameters:{origin:[0,0,0],normal:[1,0,0]}},
    ],
    probes:[],
    views:[
     {id:0,name:'RenderView1',type:'render',axes:true,shadows:false,renderer:'local'},
     {id:1,name:'RenderView2',type:'render',axes:true,shadows:false,renderer:'local'},
    ],
    layers:[
     {id:'l0',input:'base',view:0,visible:true,color:{},style:{},helpers:{}},
     {id:'l1',input:'base',view:1,visible:true,color:{},style:{},helpers:{}},
     {id:'l2',input:'slice-1',view:0,visible:true,color:{},style:{},helpers:{}},
    ],
    layout:{direction:'horizontal',ratio:.5,children:[{view:0},{view:1}]},
    time:{value:0},
    link_groups:[],
   },
   datasets:{
    base:{points:10,cells:5,fields:[{name:'pressure',association:'point',components:1,range:[0,100]}]},
    'slice-1':{points:6,cells:3,fields:[{name:'pressure',association:'point',components:1,range:[0,100]}]},
   },
   times:[],
   missing:[],
   seed_surfaces:[],
  },
  ...overrides,
 };
}

let root:Root,host:HTMLDivElement,client:any;

function button(name:string){
 const found=[...host.querySelectorAll('button')].find(item=>item.textContent===name||item.getAttribute('aria-label')===name);
 if(!found)throw new Error(`找不到按钮: ${name}`);
 return found as HTMLButtonElement;
}

function control(name:string){
 const found=host.querySelector(`[aria-label="${name}"]`);
 if(!found)throw new Error(`找不到控件: ${name}`);
 return found as HTMLInputElement;
}

async function edit(name:string,value:string){
 await act(async()=>{
  const input=control(name);
  const proto=input.tagName==='SELECT'?HTMLSelectElement.prototype:HTMLInputElement.prototype;
  Object.getOwnPropertyDescriptor(proto,'value')!.set!.call(input,value);
  input.dispatchEvent(new Event(input.tagName==='SELECT'?'change':'input',{bubbles:true}));
 });
}

beforeEach(async()=>{
 (globalThis as any).IS_REACT_ACT_ENVIRONMENT=true;
 mocked.viewportProps={};
 host=document.createElement('div');
 document.body.append(host);
 root=createRoot(host);
 client={
  contextId:'ctx-1',
  capabilities:vi.fn(async()=>({})),
  query:vi.fn(async()=>({range:[0,100]})),
  assets:vi.fn(async()=>({items:[]})),
  examples:vi.fn(async()=>({items:[]})),
  formats:vi.fn(async()=>({categories:[]})),
  artifacts:vi.fn(async()=>({items:[]})),
  filePreview:vi.fn(async()=>({name:'forces.csv',format:'csv',kind:'table',columns:['time','lift'],rows:[[0,1.2]],total_rows:1,offset:0,text:''})),
  updateWorkspaceUi:vi.fn(async(_sid:string,ui:any,opts?:{clientId?:string})=>({
   ui_revision:(mocked.workspace.state.ui_revision??0)+1,
   event_seq:(mocked.workspace.state.event_seq??1)+1,
   workspace_ui:{...ui,updated_by:opts?.clientId},
  })),
  command:vi.fn(async()=>({})),
  save:vi.fn(),
 };
 mocked.workspace={
  id:'sess-1',
  state:makeState(),
  status:'ready',
  busy:false,
  error:'',
  setError:(message:string)=>{mocked.workspace.error=message;mocked.force();},
  refresh:vi.fn(async()=>mocked.workspace.state),
  whenIdle:async()=>{},
  run:async(action:()=>Promise<any>)=>action(),
  command:vi.fn(async(body:any,_revision?:boolean,onReceipt?:(receipt:any,previous:any)=>void)=>{
   const previous=structuredClone(mocked.workspace.state);
   const bump=!['preview_update','preview_clear','visibility','presentation_update'].includes(body.operation);
   mocked.workspace.state={
    ...mocked.workspace.state,
    scene_revision:mocked.workspace.state.scene_revision+(bump?1:0),
    event_seq:mocked.workspace.state.event_seq+1,
   };
   mocked.force();
   onReceipt?.(mocked.workspace.state,previous);
   return {};
  }),
 };
 await act(async()=>root.render(<VisWorkbench client={client}/>));
});

afterEach(async()=>{
 vi.useRealTimers();
 await act(async()=>root.unmount());
 host.remove();
});

describe('D2 独立 workspace_ui 双向同步与回音过滤',()=>{
 it('外部推送 workspace_ui 自动同步布局与数据窗口，不触发三维修订变化也不回弹 PUT',async()=>{
  vi.useFakeTimers();
  const previewPending=deferred<any>();
  client.filePreview.mockReturnValueOnce(previewPending.promise);

  // 初始挂载不应主动发 PUT
  await act(async()=>{await vi.advanceTimersByTimeAsync(250);});
  expect(client.updateWorkspaceUi).not.toHaveBeenCalled();

  // 外部 Agent 推送 ui_revision=1（不改 scene_revision / presentation_revision）
  await act(async()=>{
   mocked.workspace.state={
    ...mocked.workspace.state,
    ui_revision:1,
    event_seq:2,
    workspace_ui:{
     layout:'rows',
     active_target:'data:data-1',
     data_assets:[{key:'runs:forces.csv',name:'forces.csv',root_id:'runs',path:'forces.csv'}],
     data_windows:[{key:'data-1',mode:'table',assets:['runs:forces.csv']}],
     updated_by:'agent-1',
    },
   };
   mocked.force();
  });

  const wb=host.querySelector('.vis-workbench') as HTMLElement;
  const stage=host.querySelector('.vis-stage') as HTMLElement;
  expect(stage.dataset.layout).toBe('rows');
  expect(host.querySelector('[aria-label="数据视图 forces.csv"]')).not.toBeNull();
  // 三维视口修订未变，不应重绘
  expect(mocked.viewportProps[0].revision).toBe(1);
  expect(mocked.viewportProps[0].presentationRevision).toBe(0);
  // 数据视图仍在加载中：栅栏处于 busy，data-rendered-ui-revision 尚未推进至 1
  expect(wb.dataset.uiRevision).toBe('1');
  expect(wb.dataset.renderedUiRevision).toBe('0');
  expect(wb.dataset.renderBusy).toBe('true');

  // 完成 3D 视口就绪与数据预览返回后，栅栏全部就绪
  await act(async()=>{
   mocked.viewportProps[0].onRenderSettled(1,0);
   mocked.viewportProps[1].onRenderSettled(1,0);
   previewPending.resolve({name:'forces.csv',format:'csv',kind:'table',columns:['time','lift'],rows:[[0,1.2]],total_rows:1,offset:0,text:''});
  });
  expect(wb.dataset.renderedSceneRevision).toBe('1');
  expect(wb.dataset.renderedUiRevision).toBe('1');
  expect(wb.dataset.renderBusy).toBe('false');

  // 外部同步不应反弹回写 PUT /workspace-ui
  await act(async()=>{await vi.advanceTimersByTimeAsync(250);});
  expect(client.updateWorkspaceUi).not.toHaveBeenCalled();

  // 同文件数据窗口从 chart 切换回 table（无需重拉表格页）时，栅栏必须立刻结算 ui_revision=2 且不卡在 busy
  await act(async()=>{
   mocked.workspace.state={
    ...mocked.workspace.state,
    ui_revision:2,
    event_seq:3,
    workspace_ui:{
     layout:'rows',
     active_target:'data:data-1',
     data_assets:[{key:'runs:forces.csv',name:'forces.csv',root_id:'runs',path:'forces.csv'}],
     data_windows:[{key:'data-1',mode:'table',assets:['runs:forces.csv']}],
     updated_by:'agent-1',
    },
   };
   mocked.force();
  });
  expect(wb.dataset.uiRevision).toBe('2');
  expect(wb.dataset.renderedUiRevision).toBe('2');
  expect(wb.dataset.renderBusy).toBe('false');
 });

 it('前端修改布局防抖回写后端，并过滤同 client_id 回音避免死循环',async()=>{
  vi.useFakeTimers();
  await act(async()=>{button('上下排列').click();});
  await act(async()=>{await vi.advanceTimersByTimeAsync(200);});
  expect(client.updateWorkspaceUi).toHaveBeenCalledTimes(1);
  const [sid,payload,opts]=client.updateWorkspaceUi.mock.calls[0];
  expect(sid).toBe('sess-1');
  expect(payload.layout).toBe('rows');
  expect(typeof opts.clientId).toBe('string');

  // 后端把同一个 clientId 的回音推回来，前端不得再次触发 PUT
  await act(async()=>{
   mocked.workspace.state={
    ...mocked.workspace.state,
    ui_revision:2,
    event_seq:3,
    workspace_ui:{...payload,updated_by:opts.clientId},
   };
   mocked.force();
  });
  await act(async()=>{await vi.advanceTimersByTimeAsync(250);});
  expect(client.updateWorkspaceUi).toHaveBeenCalledTimes(1);
 });
});

describe('E 渲染就绪栅栏（三维视口聚合）',()=>{
 it('所有可见三维视口都完成目标修订绘制后，data-rendered-scene-revision 才推进并清除 data-render-busy',async()=>{
  const wb=host.querySelector('.vis-workbench') as HTMLElement;
  expect(wb.dataset.sceneRevision).toBe('1');
  expect(wb.dataset.renderedSceneRevision).toBeUndefined();
  expect(wb.dataset.renderBusy).toBe('true');

  // 仅视图 0 完成，视图 1 未完成 -> 仍为 busy
  await act(async()=>{mocked.viewportProps[0].onRenderSettled(1,0);});
  expect(wb.dataset.renderBusy).toBe('true');

  // 视图 1 也完成 -> 全部就绪
  await act(async()=>{mocked.viewportProps[1].onRenderSettled(1,0);});
  expect(wb.dataset.renderedSceneRevision).toBe('1');
  expect(wb.dataset.renderBusy).toBe('false');

  // 外部推进到 scene_revision=2 -> 栅栏重新置忙，直到两个视口都完成 r2
  await act(async()=>{
   mocked.workspace.state={...mocked.workspace.state,scene_revision:2,event_seq:2};
   mocked.force();
  });
  expect(wb.dataset.sceneRevision).toBe('2');
  expect(wb.dataset.renderedSceneRevision).toBe('1');
  expect(wb.dataset.renderBusy).toBe('true');

  await act(async()=>{
   mocked.viewportProps[0].onRenderSettled(2,0);
   mocked.viewportProps[1].onRenderSettled(2,0);
  });
  expect(wb.dataset.renderedSceneRevision).toBe('2');
  expect(wb.dataset.renderBusy).toBe('false');
 });
});

describe('F 外部变更保护未应用草稿',()=>{
 it('外部删除部分对象并更新其他对象时：自动清理失效草稿、保留冲突草稿并温和提示，不静默覆盖用户输入',async()=>{
  // 1. 先给 base 制造未应用草稿（修改显示颜色范围下限），再给 slice-1 制造未应用草稿
  await edit('云图物理量','point|pressure');
  await edit('颜色范围','custom');
  await edit('显示范围下限','15');

  await act(async()=>{button('切面1').click();});
  await edit('原点 X','2.5');
  expect(host.textContent).toContain('项修改未应用');

  // 2. 模拟外部 Agent 更新场景（scene_revision 1 -> 2），删除 slice-1，保留并修改 base
  await act(async()=>{
   const nextState=structuredClone(mocked.workspace.state);
   nextState.scene_revision=2;
   nextState.event_seq=2;
   nextState.snapshot.spec.pipeline=nextState.snapshot.spec.pipeline.filter((n:any)=>n.id!=='slice-1');
   nextState.snapshot.spec.layers=nextState.snapshot.spec.layers.filter((l:any)=>l.input!=='slice-1');
   mocked.workspace.state=nextState;
   mocked.force();
  });

  // 温和提示出现，且仅保留仍存在的 base 草稿（1 项），失效的 slice-1 草稿已自动清理
  expect(host.querySelector('.vis-notice')?.textContent).toContain('失效草稿');
  await act(async()=>{button('基础显示 *').click();});
  expect(control('显示范围下限').value).toBe('15');
 });

 it('前端自身提交应用命令不误报外部冲突提示',async()=>{
  await edit('云图物理量','point|pressure');
  await act(async()=>{button('应用属性').click();});
  expect(host.querySelector('.vis-notice')?.textContent||'').not.toContain('外部更新');
 });

 it('编辑参数触发 preview_update 与外部更新并发到达时，不得吞掉外部冲突提示',async()=>{
  vi.useFakeTimers();
  await act(async()=>{button('切面1').click();});
  await edit('原点 X','3.25');
  // 模拟外部修改恰好在 preview_update 返回前推进 scene_revision 1 -> 2
  mocked.workspace.command.mockImplementationOnce(async(_body:any,_rev:boolean,onReceipt?:(r:any,p:any)=>void)=>{
   const prev=structuredClone(mocked.workspace.state);
   mocked.workspace.state={...mocked.workspace.state,scene_revision:2,event_seq:2};
   mocked.force();
   onReceipt?.(mocked.workspace.state,prev);
   return {};
  });
  await act(async()=>{await vi.advanceTimersByTimeAsync(120);});
  expect(host.querySelector('.vis-notice')?.textContent).toContain('当前对象已被外部更新');
  expect(control('原点 X').value).toBe('3.25');
 });
});

describe('新增 VisClient 协同接口方法',()=>{
 it('listSessions / commandBatch / renderImage / updateWorkspaceUi 走精确契约路径与响应头解析',async()=>{
  const calls:{url:string;init?:RequestInit}[]=[];
  const transport=vi.fn(async(url:string,init?:RequestInit)=>{
   calls.push({url,init});
   if(url.endsWith('/render')){
    return new Response(new Uint8Array([137,80,78,71]),{
     status:200,
     headers:{
      'Content-Type':'image/png',
      'X-VIS-Scene-Revision':'3',
      'X-VIS-Presentation-Revision':'2',
      'X-VIS-Ui-Revision':'4',
     },
    });
   }
   if(url.includes('/workspace-ui')){
    return new Response(JSON.stringify({ui_revision:5,event_seq:9,workspace_ui:{layout:'rows'}}),{status:200,headers:{'Content-Type':'application/json'}});
   }
   if(url.includes('/commands/batch')){
    return new Response(JSON.stringify({scene_revision:4,aliases:{},step_results:[],applied_count:1}),{status:200,headers:{'Content-Type':'application/json'}});
   }
   return new Response(JSON.stringify({items:[{session_id:'s1',status:'ready',scene_revision:1,presentation_revision:0,ui_revision:0,source_count:1,view_count:1,last_active_seconds_ago:0.2}]}),{status:200,headers:{'Content-Type':'application/json'}});
  });
  const api=createVisClient({baseUrl:'http://vis.local',contextId:'ctx-9',transport});

  const listed=await api.listSessions();
  expect(listed.items?.[0]?.session_id).toBe('s1');
  expect(calls[0].url).toBe('http://vis.local/api/phys/sessions?context_id=ctx-9');

  const batch=await api.commandBatch('s1',[{operation:'camera',view:0,direction:'iso'}],{requestId:'req-1',atomicity:'rollback',expectedSceneRevision:3});
  expect(batch.applied_count).toBe(1);
  expect(calls[1].url).toBe('http://vis.local/api/phys/sessions/s1/commands/batch');
  expect(JSON.parse(String(calls[1].init?.body))).toMatchObject({context_id:'ctx-9',protocol_version:2,request_id:'req-1',expected_scene_revision:3,atomicity:'rollback'});

  const rendered=await api.renderImage('s1',{view_id:0,width:640,height:480,transparent:true});
  expect(rendered.sceneRevision).toBe(3);
  expect(rendered.presentationRevision).toBe(2);
  expect(rendered.uiRevision).toBe(4);
  expect(rendered.blob.size).toBe(4);

  const synced=await api.updateWorkspaceUi('s1',{layout:'rows'},{clientId:'tab-a',expectedUiRevision:4});
  expect(synced.ui_revision).toBe(5);
  expect(calls[3].init?.method).toBe('PUT');
 });
});
