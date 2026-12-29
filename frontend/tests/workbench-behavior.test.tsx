// @vitest-environment jsdom
/** 旧UI可见行为迁移回归：只替换VTK/网络边界，实际渲染工作台与控件，不宣称科学计算验收。 */
import {act} from 'react';
import {createRoot,type Root} from 'react-dom/client';
import {beforeEach,afterEach,describe,it,expect,vi} from 'vitest';
const mocked=vi.hoisted(()=>({workspace:null as any,force:()=>{},selection:[] as ((item:any)=>void)[],viewportProps:{} as Record<number,any>}));
vi.mock('../src/session/useSession',async()=>{const {useReducer}=await import('react');return {useVisSession:()=>{const [,update]=useReducer((value:number)=>value+1,0);mocked.force=()=>update();return mocked.workspace;}};});
vi.mock('../src/render/RenderViewport',()=>({RenderViewport:(props:any)=>{mocked.viewportProps[props.view.id]=props;return null;}}));
vi.mock('../src/file-browser/ServerFileBrowser',()=>({ServerFileBrowser:({onSelect}:any)=>{mocked.selection.push(onSelect);return <div aria-label="官方目录边界替身"/>;}}));
import {VisWorkbench} from '../src/workbench/Workbench';
const deferred=<T,>()=>{let resolve!:(value:T)=>void,reject!:(error:Error)=>void;return {promise:new Promise<T>((yes,no)=>{resolve=yes;reject=no;}),resolve,reject};};
let root:Root,host:HTMLDivElement,client:any,intents:any[];
/** 后端替身只保存请求声明，科学正确性由独立后端/真实浏览器测试负责。 */
function snapshot(){return {scene_revision:1,presentation_revision:0,event_seq:1,status:'ready',presentation:{},snapshot:{spec:{schema_version:2,kind:'phys_field',renderer:'local',sources:[{id:'source',name:'来源',ref:{asset_id:'asset'}}],pipeline:[{id:'base',name:'基础显示',input:'source',type:'surface',parameters:{}}],probes:[],views:[{id:0,name:'RenderView1',type:'render',axes:true,shadows:false,renderer:'local'},{id:1,name:'RenderView2',type:'render',axes:true,shadows:false,renderer:'local'}],layers:[{id:'l0',input:'base',view:0,visible:true,color:{},style:{},helpers:{}},{id:'l1',input:'base',view:1,visible:true,color:{},style:{},helpers:{}}],layout:{direction:'horizontal',ratio:.5,children:[{view:0},{view:1}]},time:{value:0},link_groups:[]},datasets:{base:{points:10,cells:5,fields:[{name:'temperature',association:'point',components:1,range:[0,12]},{name:'pressure',association:'point',components:1,range:[20,144]},{name:'velocity',association:'point',components:3,range:[0,4]}]}},times:[0,.5,1],missing:[],seed_surfaces:[]}};}
/** 查找唯一可见行为按钮，避免模糊命中两个Apply入口。 */
function button(name:string){const value=[...host.querySelectorAll('button')].find(item=>item.textContent===name||item.getAttribute('aria-label')===name);if(!value)throw Error(`按钮不存在:${name}`);return value as HTMLButtonElement;}
function control(name:string){const value=host.querySelector(`[aria-label="${name}"]`);if(!value)throw Error(`控件不存在:${name}`);return value as HTMLInputElement;}
async function click(name:string){await act(async()=>button(name).click());}
/** 勾选状态驱动预览显隐；再次设置同值不会用按钮语义强制刷新。 */
async function check(name:string,value:boolean){await act(async()=>{const input=control(name);if(input.checked!==value)input.click();});}
/** 通过原生控件事件编辑，真实React处理状态而非直接修改内部草稿。 */
async function edit(name:string,value:string){await act(async()=>{const input=control(name);Object.getOwnPropertyDescriptor(input.tagName==='SELECT'?HTMLSelectElement.prototype:input.tagName==='TEXTAREA'?HTMLTextAreaElement.prototype:HTMLInputElement.prototype,'value')!.set!.call(input,value);input.dispatchEvent(new Event(input.tagName==='SELECT'?'change':'input',{bubbles:true}));});}
async function menu(name:string){await click(name);}
beforeEach(async()=>{(globalThis as any).IS_REACT_ACT_ENVIRONMENT=true;mocked.selection=[];mocked.viewportProps={};intents=[];host=document.createElement('div');document.body.append(host);root=createRoot(host);client={capabilities:vi.fn(async()=>({})),query:vi.fn(async(_id:string,q:any)=>({range:q.field?.name==='pressure'?[20,144]:[0,12]})),assets:vi.fn(async()=>({items:[]})),examples:vi.fn(async()=>({items:[]})),formats:vi.fn(async()=>({categories:[{"id":"mesh","label":"三维网格","icon":"box","view":"mesh","opens":"三维视口","suffixes":[".vtk",".vtu",".vtp",".vti",".vts",".vtr",".vtkhdf",".vtkh5",".vtm",".pvd"]},{"id":"transient","label":"三维瞬态","icon":"clock","view":"mesh","opens":"三维视口","suffixes":[".pvd",".vtkhdf",".vtkh5"]},{"id":"tensor","label":"张量","icon":"boxes","view":"tensor","opens":"张量视图","suffixes":[".npy",".npz",".pt",".pth"]},{"id":"table","label":"二维表格","icon":"table","view":"table","opens":"表格视图","suffixes":[".csv",".tsv",".txt",".dat"]},{"id":"chart","label":"折线图","icon":"chart-line","view":"chart","opens":"折线视图","suffixes":[".csv",".tsv",".txt",".dat"]},{"id":"text","label":"文本","icon":"file-text","view":"text","opens":"文本视图","suffixes":[".txt",".json"]}]})),artifacts:vi.fn(async()=>({items:[]})),openServerFile:vi.fn(async()=>({})),upload:vi.fn(async()=>({items:[{artifact_id:'mesh-uploaded',artifact:{id:'mesh-uploaded',name:'真实上传.vtk',files:[]}}]})),appendAsset:vi.fn(async()=>({})),command:vi.fn(async()=>({})),save:vi.fn()};mocked.workspace={id:'s',state:snapshot(),status:'ready',busy:false,error:'',setError:(message:string)=>{mocked.workspace.error=message;mocked.force();},refresh:vi.fn(async()=>mocked.workspace.state),whenIdle:async()=>{},run:async(action:()=>Promise<any>)=>action(),command:vi.fn(async(body:any,_revision?:boolean,onReceipt?:(receipt:any,previous:any)=>void)=>{const previous=structuredClone(mocked.workspace.state);intents.push(structuredClone(body));const spec=mocked.workspace.state.snapshot.spec;if(body.operation==='object_create'){spec.pipeline.push({id:body.id,input:body.input,type:body.type,name:body.name,parameters:structuredClone(body.parameters)});}if(body.operation==='object_update'){const node=spec.pipeline.find((item:any)=>item.id===body.id);if(node)node.parameters=body.parameters;}const display=body.operation==='display'?body:body.display;if(display){const layer=spec.layers.find((item:any)=>item.input===body.id&&item.view===body.view);if(layer)for(const key of ['field','color','style','helpers'])if(key in display)layer[key]=structuredClone(display[key]);}mocked.workspace.state={...mocked.workspace.state,scene_revision:mocked.workspace.state.scene_revision+(['preview_update','preview_clear','visibility','presentation_update'].includes(body.operation)?0:1)};if(display?.style?.mode==='surface_lic')spec.views.find((view:any)=>view.id===body.view).renderer='remote';mocked.force();onReceipt?.(mocked.workspace.state,previous);return body.operation==='preview_update'?{}:null;})};await act(async()=>root.render(<VisWorkbench client={client}/>));});
afterEach(async()=>{await act(async()=>root.unmount());host.remove();});
describe('旧工作台行为对等',()=>{
 it('案例按大类分组，数据类案例在对应数据视图打开且同步到左侧可视化资产，网格与瞬态案例进三维场景',async()=>{const items=[{id:'mesh-a',name:'网格甲',category:'mesh',category_label:'三维网格',view:'mesh',format:'vtu',size:3682},{id:'transient-a',name:'瞬态行波',category:'transient',category_label:'三维瞬态',view:'mesh',format:'vtkhdf',size:9100,time_steps:8},{id:'table-a',name:'工况表',category:'table',category_label:'二维表格',view:'table',format:'csv',size:1921,root_id:'_examples',path:'table/cases.csv'},{id:'text-a',name:'作业配置',category:'text',category_label:'文本',view:'text',format:'json',size:1072,root_id:'_examples',path:'text/job.json'}];
  client.examples.mockResolvedValue({items});client.openExample=vi.fn(async()=>({}));client.filePreview=vi.fn(async()=>({name:'x',format:'csv',offset:0,kind:'table',columns:['a','b'],rows:[[1,2]],total_rows:1,text:'{}'}));
  await menu('选择案例导入');
  expect([...host.querySelectorAll('.vis-examples-list h3')].map(h=>h.textContent)).toEqual(['三维网格在三维视口中打开','三维瞬态在三维视口中打开','二维表格在表格视图中打开','文本在文本视图中打开']);
  expect(host.querySelector('.vis-example')?.textContent).toContain('.vtu');
  expect(host.querySelectorAll('.vis-example')[1]?.textContent).toContain('8 帧');
  await act(async()=>[...host.querySelectorAll('[aria-label="案例类别"] button')].find(b=>b.textContent?.startsWith('文本'))!.dispatchEvent(new MouseEvent('click',{bubbles:true})));
  expect(host.querySelectorAll('.vis-example')).toHaveLength(1);
  await act(async()=>(host.querySelector('.vis-example') as HTMLElement).click());await click('打开');
  expect(client.openExample).not.toHaveBeenCalled();expect(client.filePreview).toHaveBeenCalledWith(expect.objectContaining({root_id:'_examples',path:'text/job.json'}),expect.anything());
  expect(host.querySelector('[aria-label="数据视图 作业配置"] .vis-window-kind')?.textContent).toBe('文本');
  // 左侧资产只展示单行「文件名 + 类型」；完整路径归右侧属性与悬停提示
  const dataAsset=host.querySelector('.vis-tree-scroll .vis-data-asset');
  expect(dataAsset?.classList.contains('selected')).toBe(true);
  expect(dataAsset?.querySelector('.vis-asset-name')?.textContent).toBe('作业配置');
  expect(dataAsset?.querySelector('.vis-asset-type')?.textContent).toBe('文本');
  expect(dataAsset?.textContent).not.toContain('text/job.json');
  expect(dataAsset?.querySelector('.vis-data-asset-select')?.getAttribute('title')).toContain('text/job.json');
  await click('移除数据资产 作业配置');
  expect(host.querySelector('.vis-tree-scroll .vis-data-asset')).toBeNull();
  expect(host.querySelector('[aria-label="数据视图 空白文本视图"] .vis-window-blank')).not.toBeNull();
  await click('关闭数据视图 空白文本视图');
  await menu('选择案例导入');await act(async()=>[...host.querySelectorAll('.vis-example')].find(b=>b.textContent?.includes('工况表'))!.dispatchEvent(new MouseEvent('click',{bubbles:true})));await click('打开');
  expect(host.querySelector('.vis-tree-scroll .vis-data-asset')?.textContent).toContain('工况表');
  await click('关闭数据视图 工况表');
  expect(host.querySelector('[aria-label="数据视图 工况表"]')).toBeNull();
  expect(host.querySelector('.vis-tree-scroll .vis-data-asset')?.textContent).toContain('工况表');
  await menu('选择案例导入');await act(async()=>[...host.querySelectorAll('.vis-example')].find(b=>b.textContent?.includes('网格甲'))!.dispatchEvent(new MouseEvent('click',{bubbles:true})));await click('打开');
  expect(client.openExample).toHaveBeenCalledWith('s','mesh-a');});
 it('非法JSON保留原场景和表单，合法配置才提交',async()=>{await menu('场景JSON');const before=structuredClone(mocked.workspace.state.snapshot.spec);await edit('场景JSON编辑器','{broken');await click('应用场景JSON');expect(intents.some(value=>value.operation==='apply')).toBe(false);expect(mocked.workspace.state.snapshot.spec).toEqual(before);expect(host.querySelector('[role="dialog"]')).not.toBeNull();expect(mocked.workspace.error).toBeTruthy();});
 it('旧列表迟到不覆盖新表单或关闭新对话框',async()=>{const old=deferred<any>();client.assets.mockReturnValueOnce(old.promise);await menu('打开保存配置');await click('关闭打开保存配置');await menu('选择案例导入');await act(async()=>old.resolve({items:[{id:'old',name:'旧列表'}]}));expect(host.querySelector('[role="dialog"]')?.getAttribute('aria-label')).toBe('选择案例导入');expect(host.textContent).not.toContain('旧列表');});
 it('服务器提交中的晚选择被锁，失败保留表单，离开后旧选择不可污染新表单',async()=>{const pending=deferred<any>();client.openServerFile.mockReturnValueOnce(pending.promise);await menu('打开服务器文件');const old=mocked.selection.at(-1)!;await act(async()=>old({root_id:'jobs',path:'任务/结果.vtk'}));await edit('复合网格块编号（留空打开整体）','2');await click('打开选中文件');await act(async()=>old({root_id:'other',path:'late.vtk'}));expect(client.openServerFile).toHaveBeenCalledExactlyOnceWith('s',{root_id:'jobs',path:'任务/结果.vtk',block:2});await act(async()=>pending.reject(new Error('资源不存在')));expect(host.querySelector('[role="dialog"]')).not.toBeNull();expect(mocked.workspace.error).toBe('资源不存在');await click('关闭打开服务器文件');await menu('打开服务器文件');await act(async()=>old({root_id:'late',path:'late.vtk'}));expect(button('打开选中文件').disabled).toBe(true);});
 it('快捷field/legend/opacity只提交已保存部分，不消费自定义范围草稿',async()=>{await edit('云图物理量','point|temperature');await edit('颜色范围','custom');expect(control('显示范围下限').value).toBe('0');expect(control('显示范围上限').value).toBe('12');await edit('显示范围下限','3');await edit('显示范围上限','8');await edit('快捷物理量','point|temperature');const quick=intents.find(value=>value.operation==='display');expect(quick.field.name).toBe('temperature');expect(quick.color).toBeUndefined();await act(async()=>control('快捷色标').click());await edit('快捷不透明度','0.5');expect(mocked.workspace.state.snapshot.spec.layers[0].color.range).toBeUndefined();expect(control('显示范围下限').value).toBe('3');expect(control('显示范围上限').value).toBe('8');});
 it('应用一个视图不提交或清理另一个视图范围草稿',async()=>{await edit('云图物理量','point|temperature');await edit('颜色范围','custom');await edit('显示范围下限','2');await edit('显示范围上限','8');await click('RenderView2');await edit('云图物理量','point|temperature');await edit('颜色范围','custom');await edit('显示范围下限','4');await edit('显示范围上限','9');await click('应用属性');const layers=mocked.workspace.state.snapshot.spec.layers;expect(layers[1].color.range).toEqual([4,9]);expect(layers[0].color.range).toBeUndefined();await click('RenderView1');expect(control('显示范围下限').value).toBe('2');expect(control('显示范围上限').value).toBe('8');await click('应用属性');expect(layers[0].color.range).toEqual([2,8]);});
 it('自动范围预填真实字段，切换字段重置，切回记忆原自定义范围',async()=>{await edit('云图物理量','point|temperature');await edit('颜色范围','custom');expect(control('显示范围上限').value).toBe('12');await edit('显示范围下限','3');await edit('显示范围上限','8');await edit('云图物理量','point|pressure');expect(control('显示范围下限').value).toBe('20');expect(control('显示范围上限').value).toBe('144');await edit('云图物理量','point|temperature');expect(control('显示范围下限').value).toBe('3');expect(control('显示范围上限').value).toBe('8');});
 it('visible属性通过同一个会话显式暂停通知，不卸载或丢失草稿',async()=>{await edit('云图物理量','point|temperature');await edit('颜色范围','custom');await edit('显示范围下限','3');await act(async()=>root.render(<VisWorkbench client={client} visible={false}/>));expect(intents.filter(value=>value.operation==='visibility').at(-1)).toMatchObject({operation:'visibility',visible:false});expect(control('显示范围下限').value).toBe('3');await act(async()=>root.render(<VisWorkbench client={client} visible={true}/>));expect(intents.filter(value=>value.operation==='visibility').at(-1)).toMatchObject({operation:'visibility',visible:true});expect(control('显示范围下限').value).toBe('3');});
 it('Probe默认一个标签量、预览点与拾取为checkbox，只有一个应用组',async()=>{client.query.mockImplementation(async(_id:string,q:any)=>q.operation==='object_defaults'?{position:[0,0,0],parameters:{fields:['point:temperature']}}:{});await click('Probe 点采样');expect(control('预览点').type).toBe('checkbox');expect(control('预览点').checked).toBe(true);expect(control('点选拾取').type).toBe('checkbox');expect(control('点选拾取').checked).toBe(true);expect(Array.from((control('标签物理量') as unknown as HTMLSelectElement).selectedOptions).map(v=>v.value)).toEqual(['point:temperature']);expect([...host.querySelectorAll('button')].filter(v=>v.textContent==='应用')).toHaveLength(1);expect([...host.querySelectorAll('button')].some(v=>v.textContent==='应用属性')).toBe(false);await click('应用');expect(intents.find(v=>v.operation==='probe_create').fields).toEqual(['point:temperature']);});
 it('线段预览checkbox默认开启，隐藏后改端点不预览也不执行取样',async()=>{vi.useFakeTimers();try{client.query.mockImplementation(async(_id:string,q:any)=>q.operation==='object_defaults'?{parameters:{point1:[0,0,0],point2:[1,0,0],resolution:10}}:{});await click('线上点采样');await act(async()=>vi.advanceTimersByTimeAsync(100));expect(control('预览线段').checked).toBe(true);expect(intents.at(-1)).toMatchObject({operation:'preview_update',kind:'plot_over_line'});await check('预览线段',false);const count=intents.filter(v=>v.operation==='preview_update').length;await edit('线段终点 X','2');await act(async()=>vi.advanceTimersByTimeAsync(100));expect(intents.filter(v=>v.operation==='preview_update')).toHaveLength(count);await check('预览线段',true);expect(intents.at(-1).parameters.point2).toEqual([2,0,0]);expect(intents.some(v=>v.operation==='object_create'||v.operation==='plot_over_line')).toBe(false);}finally{vi.useRealTimers();}});
 it('录制文件动作立即关闭菜单，即便缺少已保存修订也显示错误不遮挡',async()=>{const menu=host.querySelector('details.vis-file-menu') as HTMLDetailsElement;menu.open=true;await click('录制实际视口');expect(menu.open).toBe(false);expect(mocked.workspace.error).toContain('保存');});
 it('旧版线取样fields保持只读展示，重新应用声明清空旧选择',async()=>{const spec=mocked.workspace.state.snapshot.spec;spec.pipeline.push({id:'line',input:'base',type:'plot_over_line',name:'旧线采样',parameters:{point1:[0,0,0],point2:[1,0,0],resolution:10,fields:['point:temperature']}});await act(async()=>mocked.force());await click('旧线采样');await edit('分辨率','11');await click('应用');expect(intents.find(value=>value.operation==='object_update'&&value.id==='line').parameters.fields).toEqual([]);});
 it('glyph按同计算矢量缩放转换成vector，cone不泄漏旧arrow参数',async()=>{const spec=mocked.workspace.state.snapshot.spec;spec.pipeline.push({id:'glyph',input:'base',type:'glyph',name:'旧矢量',parameters:{field:{name:'velocity',association:'point'},shape:{type:'arrow',tip_length:2},scale_mode:'scalar',scale_field:{name:'temperature',association:'point'},scale:1,stride:1}});await act(async()=>mocked.force());await click('旧矢量');await edit('大小物理量','point|velocity');await edit('符号形状','cone');await click('应用');const parameters=intents.find(value=>value.operation==='object_update'&&value.id==='glyph').parameters;expect(parameters.scale_mode).toBe('vector');expect(parameters).not.toHaveProperty('scale_field');expect(parameters.shape).toEqual({type:'cone'});});
 it('Probe点选开关可见，旋转关闭开关，应用后不持久化拾取模式',async()=>{mocked.workspace.state.snapshot.spec.probes.push({id:'p',name:'采样点',input:'base',position:[0,0,0],fields:[],views:{}});await act(async()=>mocked.force());await click('采样点');expect(String(control('点选拾取').checked)).toBe('false');await act(async()=>control('点选拾取').click());expect(String(control('点选拾取').checked)).toBe('true');await click('旋转');expect(String(control('点选拾取').checked)).toBe('false');await act(async()=>control('点选拾取').click());await edit('空间坐标 X','0.5');await click('应用');expect(String(control('点选拾取').checked)).toBe('false');expect(intents.find(value=>value.operation==='probe_update')).not.toHaveProperty('pick_enabled');});
 it('超出字段范围的等值文本保持，换字段只刷新滑条范围且不修改科学声明',async()=>{const spec=mocked.workspace.state.snapshot.spec;spec.pipeline.push({id:'iso',input:'base',type:'isosurface',name:'等值对象',parameters:{field:{name:'temperature',association:'point'},values:[100]}});await act(async()=>mocked.force());await click('等值对象');expect(control('等值（可越界）').value).toBe('100');expect(control('等值滑条，范围为当前物理量').max).toBe('12');await edit('计算物理量','point|pressure');expect(control('等值滑条，范围为当前物理量').min).toBe('20');expect(control('等值滑条，范围为当前物理量').max).toBe('144');expect(control('等值（可越界）').value).toBe('100');expect(spec.pipeline.at(-1).parameters.field.name).toBe('temperature');expect(intents.some(value=>value.operation==='object_update')).toBe(false);});
 it('色标草稿跟随对象身份，切对象取消不会清除另一个对象草稿',async()=>{const spec=mocked.workspace.state.snapshot.spec;spec.pipeline.push({id:'slice',input:'base',type:'slice',name:'切面',parameters:{origin:[0,0,0],normal:[1,0,0]}});spec.layers.push({id:'slice-layer',input:'slice',view:0,visible:true,color:{},style:{},helpers:{}});await act(async()=>mocked.force());await edit('色标厚度','40');await click('切面');expect(control('色标厚度').value).toBe('25');await edit('色标厚度','8');await click('取消修改');expect(control('色标厚度').value).toBe('25');await click('基础显示 *');expect(control('色标厚度').value).toBe('40');expect(spec.layers[0].color.legend_style).toBeUndefined();await click('应用属性');expect(spec.layers[0].color.legend_style.thickness).toBe(40);expect(spec.layers[2].color.legend_style).toBeUndefined();});

 it('上传接口真实artifact wrapper使用artifact_id追加，名称取artifact.name',async()=>{await menu('上传文件并打开');const input=control('上传文件');await act(async()=>{Object.defineProperty(input,'files',{value:[new File(['vtk'],'真实上传.vtk')]});input.dispatchEvent(new Event('change',{bubbles:true}));});expect(client.appendAsset).toHaveBeenCalledExactlyOnceWith('s','mesh-uploaded');expect(host.textContent).toContain('上传打开：1/1 成功');expect(host.querySelector('[role="dialog"]')).toBeNull();});
 it('合法LIC从Local走同一显示提交，首帧失败按本次精确revision补偿而不另发模式命令',async()=>{await edit('显示模式','surface_lic');expect(mocked.workspace.state.snapshot.spec.views[0].renderer).toBe('local');await click('应用属性');expect(mocked.viewportProps[0].mode).toBe('remote');const commit=mocked.workspace.state.scene_revision;await act(async()=>mocked.viewportProps[0].onError('图像订阅拒绝'));expect(client.command).toHaveBeenCalledExactlyOnceWith('s',expect.objectContaining({operation:'display',id:'base',view:0,style:{}}),commit);expect(intents.some(value=>value.operation==='view_update')).toBe(false);expect(mocked.workspace.error).toContain('已恢复进入LIC前');});
 it('LIC首帧失败遇后续修订只提交原revision一次，409不能刷新后盲重放',async()=>{await edit('显示模式','surface_lic');await click('应用属性');const commit=mocked.workspace.state.scene_revision;mocked.workspace.state.scene_revision++;client.command.mockRejectedValueOnce(new Error('revision_conflict'));await act(async()=>mocked.viewportProps[0].onError('首帧超时'));expect(client.command).toHaveBeenCalledTimes(1);expect(client.command.mock.calls[0][2]).toBe(commit);expect(mocked.workspace.error).toContain('自动回退未执行：revision_conflict');});
 it('LIC真实首帧ready后清理过渡回执，后续普通断线不会回退成功配置',async()=>{await edit('显示模式','surface_lic');await click('应用属性');await act(async()=>mocked.viewportProps[0].onReady());await act(async()=>mocked.viewportProps[0].onError('后续断线'));expect(client.command).not.toHaveBeenCalled();expect(mocked.workspace.error).toBe('后续断线');});

 it('服务器打开旧成功迟到不能关闭或清理新表单',async()=>{const pending=deferred<any>();client.openServerFile.mockReturnValueOnce(pending.promise);await menu('打开服务器文件');await act(async()=>mocked.selection.at(-1)!({root_id:'jobs',path:'a.vtk'}));await click('打开选中文件');await click('关闭打开服务器文件');await menu('选择案例导入');await act(async()=>pending.resolve({}));expect(host.querySelector('[role="dialog"]')?.getAttribute('aria-label')).toBe('选择案例导入');});

 it('线段提取Y轴采用多选勾选列表，连续勾选多个物理量同步提交多曲线且Probe数值传递到对应RenderViewport',async()=>{
  const spec=mocked.workspace.state.snapshot.spec;
  spec.pipeline.push({id:'line-1',input:'base',type:'plot_over_line',name:'线段提取1',parameters:{point1:[0,0,0],point2:[1,0,0],resolution:10}});
  spec.probes.push({id:'probe-1',name:'测点1',input:'base',position:[0.2,0.3,0.4],fields:['point:temperature'],views:{'0':{visible:true,label:true}}});
  mocked.workspace.state.snapshot.probes={'probe-1':{position:[0.2,0.3,0.4],valid:true,fields:{'point:temperature':334.98}}};
  let currentY=['point:temperature'];
  client.query.mockImplementation(async(_id:string,q:any)=>{
   if(q.operation==='chart_data'){
    if(q.chart?.y_arrays)currentY=q.chart.y_arrays;
    return {source:'line-1',x_array:'arc_length',y_arrays:currentY,x_choices:[{value:'arc_length',text:'弧长 (arc_length)'}],y_choices:[{value:'point:temperature',text:'point:temperature'},{value:'point:pressure',text:'point:pressure'},{value:'point:velocity:magnitude',text:'point:velocity 模长'}],headers:['arc_length',...currentY],body:[[0,...currentY.map((_,i)=>i+1)]]};
   }
   return {range:[0,12]};
  });
  await act(async()=>mocked.force());
  // RenderView1 收到已采样的 Probe 数值标注
  expect(mocked.viewportProps[0].probes).toEqual([expect.objectContaining({id:'probe-1',visible:true,labelVisible:true,lines:[{label:'temperature',value:'335'}]})]);
  expect(mocked.viewportProps[1].probes).toEqual([expect.objectContaining({id:'probe-1',visible:false})]);
  // 选中线段提取，勾选第二个和第三个 Y 轴物理量，不需要按 Ctrl/Cmd
  await click('线段提取1');
  const yGroup=host.querySelector('[aria-label="Y 轴物理量"]') as HTMLElement;
  expect(yGroup).not.toBeNull();
  const checkboxes=[...yGroup.querySelectorAll('input[type="checkbox"]')] as HTMLInputElement[];
  expect(checkboxes).toHaveLength(3);
  expect(checkboxes[0].checked).toBe(true);
  expect(checkboxes[1].checked).toBe(false);
  await act(async()=>{checkboxes[1].click();});
  expect(intents.filter(v=>v.operation==='chart_update').at(-1).chart.y_arrays).toEqual(['point:temperature','point:pressure']);
  await act(async()=>{checkboxes[2].click();});
  expect(intents.filter(v=>v.operation==='chart_update').at(-1).chart.y_arrays).toEqual(['point:temperature','point:pressure','point:velocity:magnitude']);
  // 再次点击当前已选中的线段提取节点，右侧 Y 轴物理量勾选列表不会被清空
  await click('线段提取1');
  expect(host.querySelector('[aria-label="Y 轴物理量"]')).not.toBeNull();
 });
 it('折线图窗对象树仅列线采样，切回渲染窗恢复其他节点',async()=>{const spec=mocked.workspace.state.snapshot.spec;spec.pipeline.push({id:'slice',input:'base',type:'slice',name:'切面',parameters:{}},{id:'line',input:'base',type:'plot_over_line',name:'线采样',parameters:{}});spec.views[1].type='line_chart';spec.views[1].chart={source:'line'};spec.views[1].name='LineChartView2';await act(async()=>mocked.force());await click('LineChartView2');expect([...host.querySelectorAll('.vis-tree-label')].map(value=>value.textContent)).toEqual(['线采样']);await click('RenderView1');expect([...host.querySelectorAll('.vis-tree-label')].map(value=>value.textContent)).toEqual(['基础显示','切面','线采样']);});

 it('未保存导出与保存后变更导出都保留对话框并且不创建输出任务',async()=>{client.export=vi.fn();await menu('导出结果');await click('开始导出');expect(mocked.workspace.error).toContain('请先保存配置');expect(client.export).not.toHaveBeenCalled();await click('关闭导出结果');client.save.mockResolvedValueOnce({visualization_id:'A',revision:1,name:'配置A'});await menu('保存配置');await click('保存新配置');mocked.workspace.state.snapshot.spec.pipeline[0].name='保存后的变动';mocked.workspace.state.scene_revision++;await act(async()=>mocked.force());await menu('导出结果');await click('开始导出');expect(mocked.workspace.error).toContain('未保存改动');expect(client.export).not.toHaveBeenCalled();expect(host.querySelector('[role="dialog"]')?.getAttribute('aria-label')).toBe('导出结果');});
 it('保存A后打开B应用失败，再次保存仍延续A的保存身份',async()=>{const saved={visualization_id:'A',revision:4,name:'配置A'};client.save.mockResolvedValueOnce(saved).mockResolvedValueOnce({...saved,revision:5});await menu('保存配置');await click('保存新配置');client.assets.mockResolvedValueOnce({items:[{visualization_id:'B',revision:2,name:'配置B'}]});client.asset=vi.fn(async()=>({visualization_id:'B',revision:2,name:'配置B',spec:structuredClone(mocked.workspace.state.snapshot.spec)}));const originalCommand=mocked.workspace.command.getMockImplementation();let rejectApply=true;mocked.workspace.command.mockImplementation((body:any,...rest:any[])=>{if(body.operation==='apply'&&rejectApply){rejectApply=false;return Promise.reject(new Error('B来源已失效'));}return originalCommand(body,...rest);});await menu('打开保存配置');await edit('选择项目','B');await click('打开');expect(mocked.workspace.error).toBe('B来源已失效');expect(host.querySelector('[role="dialog"]')?.getAttribute('aria-label')).toBe('打开保存配置');await click('关闭打开保存配置');await menu('保存配置');await click('保存后续修订');expect(client.save.mock.calls.at(-1)![2]).toEqual(saved);});
 it('同一输入重复begin复用单个未应用Slice身份和既有参数',async()=>{client.query.mockImplementation(async(_id:string,q:any)=>q.operation==='object_defaults'?{parameters:{origin:[0,0,0],normal:[1,0,0]}}:{range:[0,12]});await click('Slice 切面');await edit('原点 X','0.4');const first=host.querySelector('.vis-properties strong')?.textContent;await click('基础显示');await click('Slice 切面');expect(host.querySelector('.vis-properties strong')?.textContent).toBe(first);expect(control('原点 X').value).toBe('0.4');expect([...host.querySelectorAll('.vis-tree-label')].filter(element=>element.textContent?.includes('Slice 切面'))).toHaveLength(1);expect(client.query.mock.calls.filter(([,query]:any)=>query.operation==='object_defaults')).toHaveLength(1);});
 it('不支持工具的真实reason可见且不建立空草稿',async()=>{client.query.mockImplementation(async(_id:string,q:any)=>q.operation==='object_defaults'?{available:false,reason:'缺少可用标量字段，不能建立等值面'}:{range:[0,12]});await click('Isosurface 等值面');expect(mocked.workspace.error).toBe('缺少可用标量字段，不能建立等值面');expect(host.querySelectorAll('.vis-draft-badge')).toHaveLength(0);expect(intents.some(value=>value.operation==='object_create')).toBe(false);});
 it('画布pointerdown激活对应窗口，随后快捷显示只写该窗口',async()=>{const window=host.querySelectorAll('.vis-window')[1],canvas=document.createElement('canvas');window.appendChild(canvas);await act(async()=>canvas.dispatchEvent(new MouseEvent('pointerdown',{bubbles:true})));expect(window.classList.contains('active')).toBe(true);await edit('快捷不透明度','0.4');expect(intents.find(value=>value.operation==='display')).toMatchObject({id:'base',view:1,style:{opacity:0.4}});});

 it('种子预览显式显示和隐藏，切换形状更新附件，隐藏后编辑和Apply不复活',async()=>{vi.useFakeTimers();try{client.query.mockImplementation(async(_id:string,q:any)=>q.operation==='object_defaults'?{parameters:{field:{name:'velocity',association:'point'},seed_type:'sphere',seed_radius:1,seeds:5,length:2}}:{range:[0,12]});await click('流线');await act(async()=>vi.advanceTimersByTimeAsync(100));expect(intents.some(value=>value.operation==='preview_update'&&value.kind==='streamline')).toBe(false);await click('显示种子');await act(async()=>vi.advanceTimersByTimeAsync(100));expect(button('显示种子')).toBeTruthy();expect(button('隐藏种子')).toBeTruthy();await edit('起点类型','plane');await act(async()=>vi.advanceTimersByTimeAsync(100));expect(intents.filter(value=>value.operation==='preview_update').at(-1).parameters.seed_type).toBe('plane');expect(mocked.viewportProps[0].planeWidget).toBeUndefined();await click('隐藏种子');const count=intents.filter(value=>value.operation==='preview_update').length;await edit('积分长度','3');await act(async()=>vi.advanceTimersByTimeAsync(100));expect(intents.filter(value=>value.operation==='preview_update')).toHaveLength(count);expect(intents.at(-1).operation).toBe('preview_clear');await click('应用');await act(async()=>vi.advanceTimersByTimeAsync(100));expect(intents.filter(value=>value.operation==='preview_update')).toHaveLength(count);expect([...host.querySelectorAll('button')].some(element=>['隐藏种子'].includes(element.textContent||''))).toBe(false);}finally{vi.useRealTimers();}});
 it.each([['Slice 切面','slice'],['Clip 剖切','clip']])('%s辅助平面用单个checkbox显示隐藏，参数变化不重新显示',async(tool,kind)=>{vi.useFakeTimers();try{client.query.mockImplementation(async(_id:string,q:any)=>q.operation==='object_defaults'?{parameters:{origin:[0,0,0],normal:[1,0,0]}}:{range:[0,12]});await click(tool);await act(async()=>vi.advanceTimersByTimeAsync(100));expect(control('辅助平面').type).toBe('checkbox');expect(control('辅助平面').checked).toBe(true);expect([...host.querySelectorAll('button')].some(v=>/平面六手柄/.test(v.textContent||''))).toBe(false);await check('辅助平面',false);expect(control('辅助平面').checked).toBe(false);const count=intents.filter(value=>value.operation==='preview_update').length;await edit('原点 X','.7');await act(async()=>vi.advanceTimersByTimeAsync(100));expect(intents.filter(value=>value.operation==='preview_update')).toHaveLength(count);await check('辅助平面',true);expect(intents.at(-1)).toMatchObject({operation:'preview_update',kind,parameters:{origin:[.7,0,0]}});await click('取消修改');await act(async()=>vi.advanceTimersByTimeAsync(100));expect(intents.at(-1).operation).toBe('preview_clear');}finally{vi.useRealTimers();}});
 it('缺失iso字段显示0到1占位和真实错误解释，不重写原等值',async()=>{client.query.mockRejectedValue(new Error('field_missing: missing'));mocked.workspace.state.snapshot.spec.pipeline.push({id:'missing-iso',input:'base',type:'isosurface',name:'缺场等值面',parameters:{field:{name:'missing',association:'point'},values:[88]}});await act(async()=>mocked.force());await click('缺场等值面');expect(control('等值滑条，范围为当前物理量').min).toBe('0');expect(control('等值滑条，范围为当前物理量').max).toBe('1');expect(host.textContent).toContain('不是物理量');expect(host.textContent).toContain('field_missing: missing');expect(control('等值（可越界）').value).toBe('88');expect(intents.some(value=>value.operation==='object_update')).toBe(false);});
 it('历史Contour显式values可读，再应用转成唯一automatic levels声明',async()=>{mocked.workspace.state.snapshot.spec.pipeline.push({id:'legacy-contour',input:'base',type:'contour',name:'历史等高线',parameters:{field:{name:'temperature',association:'point'},values:[3,6]}});await act(async()=>mocked.force());await click('历史等高线');expect(host.textContent).toContain('历史显式等值：3, 6');expect(control('等值级别数').value).toBe('10');await edit('等值级别数','6');await click('应用');const parameters=intents.find(value=>value.operation==='object_update'&&value.id==='legacy-contour').parameters;expect(parameters.levels).toEqual({mode:'automatic',count:6,range:null});expect(parameters).not.toHaveProperty('values');});
 it('默认色标三项均25，Glyph选择不同标量保留scalar身份与field',async()=>{expect(control('色标厚度').value).toBe('25');expect(control('色标标题字号').value).toBe('25');expect(control('色标刻度字号').value).toBe('25');mocked.workspace.state.snapshot.spec.pipeline.push({id:'vector',input:'base',type:'glyph',name:'标量缩放矢量',parameters:{field:{name:'velocity',association:'point'},scale_mode:'vector',shape:{type:'arrow'},scale:1,stride:1}});await act(async()=>mocked.force());await click('标量缩放矢量');await edit('大小方式','scalar');await edit('大小物理量','point|temperature');await click('应用');expect(intents.find(value=>value.operation==='object_update'&&value.id==='vector').parameters).toMatchObject({scale_mode:'scalar',scale_field:{name:'temperature',association:'point'}});});


 it('Probe候选预览隐藏后修改坐标不复活，取消清除预览和新对象',async()=>{vi.useFakeTimers();try{client.query.mockImplementation(async(_id:string,q:any)=>q.operation==='object_defaults'?{position:[0,0,0]}:{range:[0,12]});await click('Probe 点采样');await act(async()=>vi.advanceTimersByTimeAsync(100));await check('预览点',false);const count=intents.filter(value=>value.operation==='preview_update').length;await edit('空间坐标 X','.8');await act(async()=>vi.advanceTimersByTimeAsync(100));expect(intents.filter(value=>value.operation==='preview_update')).toHaveLength(count);await click('取消修改');await act(async()=>vi.advanceTimersByTimeAsync(100));expect(intents.at(-1).operation).toBe('preview_clear');expect(mocked.workspace.state.snapshot.spec.probes).toHaveLength(0);}finally{vi.useRealTimers();}});
 it('已应用流线保留显示种子按钮，参数修改后再次点击发送最新参数',async()=>{mocked.workspace.state.snapshot.spec.pipeline.push({id:'applied-stream',input:'base',type:'streamline',name:'正式流线',parameters:{field:{name:'velocity',association:'point'},seed_type:'line',length:1}});await act(async()=>mocked.force());await click('正式流线');await edit('积分长度','2');expect([...host.querySelectorAll('button')].some(element=>['隐藏种子'].includes(element.textContent||''))).toBe(false);expect(control('显示种子')).toBeTruthy();await click('显示种子');expect(intents.at(-1)).toMatchObject({operation:'preview_update',kind:'streamline',parameters:{length:2}});await edit('积分长度','3');await click('显示种子');expect(intents.at(-1).parameters.length).toBe(3);});


 it('iso只在实际切字段时采用后端default_value，初始化/重开不改历史越界值',async()=>{client.query.mockImplementation(async(_id:string,q:any)=>({range:q.field?.name==='pressure'?[20,80]:[0,12],default_value:q.field?.name==='pressure'?50:6}));const spec=mocked.workspace.state.snapshot.spec;spec.pipeline.push({id:'iso-follow',input:'base',type:'isosurface',name:'随场等值',parameters:{field:{name:'temperature',association:'point'},values:[0]}});await act(async()=>mocked.force());await click('随场等值');expect(control('等值（可越界）').value).toBe('0');await edit('计算物理量','point|pressure');expect(control('等值滑条，范围为当前物理量').min).toBe('20');expect(control('等值滑条，范围为当前物理量').max).toBe('80');expect(control('等值（可越界）').value).toBe('50');expect(spec.pipeline.at(-1).parameters.values).toEqual([0]);await edit('等值（可越界）','200');expect(control('等值（可越界）').value).toBe('200');await click('应用');expect(intents.find(value=>value.operation==='object_update'&&value.id==='iso-follow').parameters.values).toEqual([200]);});
 it('iso迟到field_info不能覆盖同字段随后手填值',async()=>{const pending=deferred<any>();client.query.mockImplementation(async(_id:string,q:any)=>q.field?.name==='pressure'?pending.promise:{range:[0,12],default_value:6});mocked.workspace.state.snapshot.spec.pipeline.push({id:'iso-late',input:'base',type:'isosurface',name:'迟到等值',parameters:{field:{name:'temperature',association:'point'},values:[0]}});await act(async()=>mocked.force());await click('迟到等值');await edit('计算物理量','point|pressure');await edit('等值（可越界）','777');await act(async()=>pending.resolve({range:[20,80],default_value:50}));expect(control('等值（可越界）').value).toBe('777');expect(control('等值滑条，范围为当前物理量').min).toBe('20');expect(mocked.workspace.state.snapshot.spec.pipeline.at(-1).parameters.values).toEqual([0]);});
 it('iso旧field_info迟到不能覆盖后续字段或新对象',async()=>{const pending=deferred<any>();client.query.mockImplementation(async(_id:string,q:any)=>q.field?.name==='pressure'?pending.promise:{range:[0,12],default_value:6});const spec=mocked.workspace.state.snapshot.spec;spec.pipeline.push({id:'old-iso',input:'base',type:'isosurface',name:'旧对象等值',parameters:{field:{name:'temperature',association:'point'},values:[0]}},{id:'new-iso',input:'base',type:'isosurface',name:'新对象等值',parameters:{field:{name:'temperature',association:'point'},values:[7]}});await act(async()=>mocked.force());await click('旧对象等值');await edit('计算物理量','point|pressure');await edit('计算物理量','point|temperature');await click('新对象等值');await act(async()=>pending.resolve({range:[20,80],default_value:50}));expect(control('等值（可越界）').value).toBe('7');expect(control('等值滑条，范围为当前物理量').max).toBe('12');await click('旧对象等值 *');expect(control('计算物理量').value).toBe('point|temperature');expect(control('等值（可越界）').value).toBe('0');});
 it('切新字段后立即Apply等待同一后端默认值回执，提交该草稿值',async()=>{const pending=deferred<any>();client.query.mockImplementation(async(_id:string,q:any)=>q.field?.name==='pressure'?pending.promise:{range:[0,12],default_value:6});mocked.workspace.state.snapshot.spec.pipeline.push({id:'early-iso',input:'base',type:'isosurface',name:'立即应用等值',parameters:{field:{name:'temperature',association:'point'},values:[0]}});await act(async()=>mocked.force());await click('立即应用等值');await edit('计算物理量','point|pressure');await click('应用');expect(intents.some(value=>value.operation==='object_update')).toBe(false);await act(async()=>pending.resolve({range:[20,80],default_value:50}));expect(intents.find(value=>value.operation==='object_update').parameters).toMatchObject({field:{name:'pressure'},values:[50]});});
 it('常量range沿用后端常量默认值，default_value为空时不猜数值',async()=>{client.query.mockImplementation(async(_id:string,q:any)=>q.field?.name==='pressure'?{range:[25,25],default_value:25}:{range:[0,12],default_value:null});mocked.workspace.state.snapshot.spec.pipeline.push({id:'constant-iso',input:'base',type:'isosurface',name:'常量等值',parameters:{field:{name:'temperature',association:'point'},values:[99]}});await act(async()=>mocked.force());await click('常量等值');expect(control('等值（可越界）').value).toBe('99');await edit('计算物理量','point|pressure');expect(control('等值（可越界）').value).toBe('25');expect(control('等值滑条，范围为当前物理量').min).toBe('25');expect(control('等值滑条，范围为当前物理量').max).toBe('25');await edit('计算物理量','point|temperature');expect(control('等值（可越界）').value).toBe('25');});


 it('Apply等待字段回执时用户再次编辑，旧Apply不能提交旧参数',async()=>{const pending=deferred<any>();client.query.mockImplementation(async(_id:string,q:any)=>q.field?.name==='pressure'?pending.promise:{range:[0,12],default_value:6});mocked.workspace.state.snapshot.spec.pipeline.push({id:'edited-iso',input:'base',type:'isosurface',name:'等待中编辑',parameters:{field:{name:'temperature',association:'point'},values:[0]}});await act(async()=>mocked.force());await click('等待中编辑');await edit('计算物理量','point|pressure');await click('应用');await edit('等值（可越界）','333');await act(async()=>pending.resolve({range:[20,80],default_value:50}));expect(intents.some(value=>value.operation==='object_update')).toBe(false);expect(mocked.workspace.error).toContain('参数已更改');expect(control('等值（可越界）').value).toBe('333');});

 it('混合上传逐项保留成功与失败，失败文件不发追加且后续文件继续',async()=>{
  client.upload.mockImplementation(async(files:File[])=>{if(files[0].name==='bad.txt')throw new Error('不支持的文件格式');return {items:[{artifact_id:files[0].name,artifact:{id:files[0].name,name:files[0].name}}]};});
  await menu('上传文件并打开');await act(async()=>{const input=control('上传文件');Object.defineProperty(input,'files',{value:[new File(['vtk'],'first.vtk'),new File(['bad'],'bad.txt'),new File(['vtk'],'last.vtk')]});input.dispatchEvent(new Event('change',{bubbles:true}));});
  expect(client.upload.mock.calls.map(([files]:any)=>files.map((file:File)=>file.name))).toEqual([['first.vtk'],['bad.txt'],['last.vtk']]);
  expect(client.appendAsset.mock.calls).toEqual([['s','first.vtk'],['s','last.vtk']]);expect(host.textContent).toContain('上传打开：2/3 成功');expect(host.textContent).toContain('bad.txt · 上传失败');expect(host.textContent).toContain('不支持的文件格式');expect(host.querySelector('[role="dialog"]')).not.toBeNull();
 });
 it('默认色板及层数展示与后端缺省一致，不隐式提交显示修改',async()=>{await edit('云图物理量','point|temperature');expect(control('调色板').value).toBe('viridis');expect(control('颜色层数').value).toBe('256');expect(intents.some(value=>value.operation==='display')).toBe(false);});
 it('无字段几何禁用等值工具，纯标量禁用向量工具，三分量点及单元向量可用',async()=>{
  mocked.workspace.state.snapshot.datasets.base.fields=[];await act(async()=>mocked.force());for(const name of ['Isosurface 等值面','Contour 等高线','矢量图','流线'])expect(button(name).disabled).toBe(true);
  mocked.workspace.state.snapshot.datasets.base.fields=[{name:'temperature',association:'point',components:1}];await act(async()=>mocked.force());expect(button('Isosurface 等值面').disabled).toBe(false);expect(button('矢量图').disabled).toBe(true);
  mocked.workspace.state.snapshot.datasets.base.fields=[{name:'velocity',association:'point',components:3}];await act(async()=>mocked.force());expect(button('矢量图').disabled).toBe(false);expect(button('流线').disabled).toBe(false);mocked.workspace.state.snapshot.datasets.base.fields=[{name:'cellVelocity',association:'cell',components:3}];await act(async()=>mocked.force());expect(button('矢量图').disabled).toBe(false);expect(button('流线').disabled).toBe(false);
 });

 /** 保留真实工作台状态与控件，仅在scene_pick网络边界延迟回执。 */
 async function pendingProbePick(){
  mocked.workspace.state.snapshot.spec.probes.push({id:'pick-probe',name:'拾取测试点',input:'base',position:[0,0,0],fields:[],views:{}});
  await act(async()=>mocked.force());await click('拾取测试点');await act(async()=>control('点选拾取').click());
  const pending=deferred<any>();client.query.mockImplementation(async(_id:string,q:any)=>q.operation==='scene_pick'?pending.promise:{range:[0,12]});
  await act(async()=>mocked.viewportProps[0].onPick({x:.5,y:.5,width:640,height:480}));
  expect(client.query).toHaveBeenCalledWith('s',expect.objectContaining({operation:'scene_pick',view:0}));return pending;
 }
 /** 读取当前Probe草稿，科学数值正确性仍由真实VTK拾取验收负责。 */
 function probePosition(){return [...'XYZ'].map(axis=>Number(control(`空间坐标 ${axis}`).value));}
 it('迟到拾取在相机意图发出但命令尚未回执时也不能改Probe草稿',async()=>{
  const pending=await pendingProbePick(),camera=deferred<any>(),original=mocked.workspace.command.getMockImplementation();
  mocked.workspace.command.mockImplementation((body:any,...rest:any[])=>body.operation==='camera'?camera.promise:original(body,...rest));
  await click('顶');await act(async()=>pending.resolve({hit:true,id:'base',position:[1.5,1.5,1.5]}));expect(probePosition()).toEqual([0,0,0]);await act(async()=>camera.resolve(null));
 });
 it('相机权威状态更新后忽略旧拾取，即使选中对象没有变化',async()=>{
  const pending=await pendingProbePick();mocked.workspace.state.snapshot.spec.views[0].camera={position:[0,0,8],focal_point:[0,0,0],view_up:[0,1,0]};await act(async()=>mocked.force());
  await act(async()=>pending.resolve({hit:true,id:'base',position:[1.5,1.5,1.5]}));expect(probePosition()).toEqual([0,0,0]);
 });
 it('切换对象再切回后旧拾取不能复活原Probe草稿或改变新对象',async()=>{
  const pending=await pendingProbePick();mocked.workspace.state.snapshot.spec.probes.push({id:'other-probe',name:'其他采样点',input:'base',position:[3,0,0],fields:[],views:{}});await act(async()=>mocked.force());await click('其他采样点');
  await act(async()=>pending.resolve({hit:true,id:'base',position:[1.5,1.5,1.5]}));expect(probePosition()).toEqual([3,0,0]);await click('拾取测试点');expect(probePosition()).toEqual([0,0,0]);
 });
 it('会话切换意图和实际新会话都隔离旧拾取结果',async()=>{
  const pending=await pendingProbePick();await act(async()=>root.render(<VisWorkbench client={client} session={{ownership:'borrowed',id:'next-session'}}/>));
  await act(async()=>pending.resolve({hit:true,id:'base',position:[1.5,1.5,1.5]}));expect(probePosition()).toEqual([0,0,0]);
  const next=deferred<any>();client.query.mockImplementation(async(_id:string,q:any)=>q.operation==='scene_pick'?next.promise:{range:[0,12]});await act(async()=>mocked.viewportProps[0].onPick({x:.5,y:.5,width:640,height:480}));mocked.workspace.id='next-session';await act(async()=>mocked.force());
  await act(async()=>next.resolve({hit:true,id:'base',position:[2,2,2]}));expect(probePosition()).toEqual([0,0,0]);
 });
 it('活动窗口切换再切回仍使在途旧拾取失效',async()=>{
  const pending=await pendingProbePick();await click('RenderView2');await click('RenderView1');await act(async()=>pending.resolve({hit:true,id:'base',position:[1.5,1.5,1.5]}));expect(probePosition()).toEqual([0,0,0]);
 });
 it('拾取等待期间手填新坐标后旧回执不能覆盖草稿',async()=>{
  const pending=await pendingProbePick();await edit('空间坐标 X','.375');await act(async()=>pending.resolve({hit:true,id:'base',position:[1.5,1.5,1.5]}));expect(probePosition()).toEqual([.375,0,0]);
 });
 it('连续拾取只接受最后一次有效结果，逆序回执不回退坐标',async()=>{
  const old=await pendingProbePick(),latest=deferred<any>();client.query.mockImplementation(async(_id:string,q:any)=>q.operation==='scene_pick'?latest.promise:{range:[0,12]});await act(async()=>mocked.viewportProps[0].onPick({x:.6,y:.6,width:640,height:480}));
  await act(async()=>latest.resolve({hit:true,id:'base',position:[2,2,2]}));expect(probePosition()).toEqual([2,2,2]);await act(async()=>old.resolve({hit:true,id:'base',position:[1,1,1]}));expect(probePosition()).toEqual([2,2,2]);
 });
 it('已过期拾取的网络错误不污染随后对象的错误状态',async()=>{
  const pending=await pendingProbePick();await click('基础显示');await act(async()=>pending.reject(new Error('旧拾取已失效')));expect(mocked.workspace.error).not.toContain('旧拾取已失效');
 });
 it('当前拾取未命中保留坐标，当前网络错误仍由界面真实显示',async()=>{
  const pending=await pendingProbePick();await act(async()=>pending.resolve({hit:false}));expect(probePosition()).toEqual([0,0,0]);
  client.query.mockImplementation(async(_id:string,q:any)=>{if(q.operation==='scene_pick')throw new Error('当前拾取网络不可用');return {range:[0,12]};});await act(async()=>mocked.viewportProps[0].onPick({x:.5,y:.5,width:640,height:480}));expect(mocked.workspace.error).toBe('当前拾取网络不可用');
 });
 it('普通对象选择仍接受当前有效命中，并且相机意图撤销旧选择',async()=>{
  const spec=mocked.workspace.state.snapshot.spec;spec.pipeline.push({id:'select-slice',name:'可拾取切面',type:'slice',input:'base',parameters:{origin:[0,0,0],normal:[1,0,0]}});await act(async()=>mocked.force());
  client.query.mockImplementation(async(_id:string,q:any)=>q.operation==='scene_pick'?{hit:true,id:'select-slice',position:[0,0,0]}:{range:[0,12]});await act(async()=>mocked.viewportProps[0].onPick({x:.5,y:.5,width:640,height:480}));expect(host.querySelector('.vis-current-object strong')?.textContent).toBe('可拾取切面');
  const pending=deferred<any>();client.query.mockImplementation(async(_id:string,q:any)=>q.operation==='scene_pick'?pending.promise:{range:[0,12]});await act(async()=>mocked.viewportProps[0].onPick({x:.5,y:.5,width:640,height:480}));await click('顶');await act(async()=>pending.resolve({hit:true,id:'base',position:[0,0,0]}));expect(host.querySelector('.vis-current-object strong')?.textContent).toBe('可拾取切面');
 });
 /** 延迟真实父级拖动回调的网络边界，保持工作台草稿、选窗和预览行为。 */
 async function pendingPlaneDrag(){
  const spec=mocked.workspace.state.snapshot.spec;
  spec.pipeline.push({id:'drag-slice',name:'拖动测试切面',type:'slice',input:'base',parameters:{origin:[0,0,0],normal:[1,0,0]}});
  for(const view of spec.views)spec.layers.push({id:`drag-layer-${view.id}`,input:'drag-slice',view:view.id,visible:true});
  await act(async()=>mocked.force());await click('拖动测试切面');
  const pending=deferred<any>(),original=mocked.workspace.command.getMockImplementation();
  mocked.workspace.command.mockImplementation((body:any,...rest:any[])=>body.operation==='plane_drag'?pending.promise:original(body,...rest));
  let result!:Promise<any>;
  await act(async()=>{result=mocked.viewportProps[0].onPlaneDrag('axis_x',[[0,0,0],[0,0,1]],[[1,0,0],[1,0,1]]).then(()=>null,(error:Error)=>error.message);});
  expect(mocked.workspace.command).toHaveBeenCalledWith(expect.objectContaining({operation:'plane_drag',view:0,input:'base'}),false,expect.any(Function));
  return {pending,result};
 }
 /** 已派发结果只能在原拖动归属仍然有效时写参数草稿。 */
 async function finishPlaneDrag(value:{pending:ReturnType<typeof deferred<any>>;result:Promise<any>},reject=false){
  let result:any;await act(async()=>{if(reject)value.pending.reject(new Error('旧拖动拒绝'));else value.pending.resolve({origin:[.75,0,0],normal:[0,1,0]});result=await value.result;});return result;
 }
 it('同对象切换窗口再切回后迟到拖动成功不覆盖草稿',async()=>{
  const pending=await pendingPlaneDrag();await click('RenderView2');await click('RenderView1');await finishPlaneDrag(pending);expect(control('原点 X').value).toBe('0');expect(control('法向 X').value).toBe('1');
 });
 it('同对象渲染模式意图在命令回执前即撤销旧拖动',async()=>{
  const pending=await pendingPlaneDrag(),mode=deferred<any>(),original=mocked.workspace.command.getMockImplementation();
  mocked.workspace.command.mockImplementation((body:any,...rest:any[])=>body.operation==='view_update'?mode.promise:original(body,...rest));
  await edit('窗口0渲染模式','remote');await finishPlaneDrag(pending);expect(control('原点 X').value).toBe('0');await act(async()=>mode.resolve(null));
 });
 it('隐藏同对象平面预览后迟到成功不会重新写草稿',async()=>{
  const pending=await pendingPlaneDrag();await check('辅助平面',false);await finishPlaneDrag(pending);expect(control('原点 X').value).toBe('0');expect(control('辅助平面').checked).toBe(false);
 });
 it('手势取消或失焦释放后父回调迟到成功不写草稿',async()=>{
  const pending=await pendingPlaneDrag();await act(async()=>mocked.viewportProps[0].onDraggingChange(false));await finishPlaneDrag(pending);expect(control('原点 X').value).toBe('0');
 });
 it('手填新参数后迟到拖动不回滚用户草稿',async()=>{
  const pending=await pendingPlaneDrag();await edit('原点 X','.375');await finishPlaneDrag(pending);expect(Number(control('原点 X').value)).toBe(.375);
 });
 it('取消修改后已派发拖动不能复活已丢弃草稿',async()=>{
  const pending=await pendingPlaneDrag();await edit('原点 X','.25');await click('取消修改');await finishPlaneDrag(pending);expect(control('原点 X').value).toBe('0');expect(host.querySelector('.vis-draft-badge')).toBeNull();
 });
 it('会话选项切换后旧拖动成功不能写入相同对象身份',async()=>{
  const pending=await pendingPlaneDrag();await act(async()=>root.render(<VisWorkbench client={client} session={{ownership:'borrowed',id:'other-session'}}/>));await finishPlaneDrag(pending);expect(control('原点 X').value).toBe('0');
 });
 it('取消后的旧拖动错误不污染新交互，当前活动错误仍向视口报告',async()=>{
  const old=await pendingPlaneDrag();await act(async()=>mocked.viewportProps[0].onDraggingChange(false));expect(await finishPlaneDrag(old,true)).toBeNull();expect(mocked.workspace.error).toBe('');
  const pending=deferred<any>();mocked.workspace.command.mockImplementation((body:any)=>body.operation==='plane_drag'?pending.promise:Promise.resolve(null));let current!:Promise<any>;
  await act(async()=>{current=mocked.viewportProps[0].onPlaneDrag('axis_x',[[0,0,0],[0,0,1]],[[1,0,0],[1,0,1]]).then(()=>null,(error:Error)=>error.message);});
  await act(async()=>pending.reject(new Error('当前拖动失败')));expect(await current).toBe('当前拖动失败');
 });
 it('正常串行拖动保留每次末端结果并刷新预览',async()=>{
  const first=await pendingPlaneDrag();await finishPlaneDrag(first);expect(control('原点 X').value).toBe('0.75');expect(control('法向 Y').value).toBe('1');
  mocked.workspace.command.mockResolvedValueOnce({origin:[1.25,0,0],normal:[0,0,1]});await act(async()=>mocked.viewportProps[0].onPlaneDrag('axis_x',[[1,0,0],[1,0,1]],[[2,0,0],[2,0,1]]));expect(control('原点 X').value).toBe('1.25');expect(control('法向 Z').value).toBe('1');expect(mocked.workspace.refresh).toHaveBeenCalled();
 });
 it('同一按住手势更新草稿时不撤下预览，下一帧使用上一回执参数',async()=>{
  vi.useFakeTimers();try{
   const spec=mocked.workspace.state.snapshot.spec;
   spec.pipeline.push({id:'continuous',input:'base',type:'slice',name:'连续拖动',parameters:{origin:[0,0,0],normal:[1,1,1]}});
   spec.layers.push({id:'continuous-layer',input:'continuous',view:0,visible:true});await act(async()=>mocked.force());await click('连续拖动');
   const original=mocked.workspace.command.getMockImplementation();
   mocked.workspace.command.mockImplementation(async(body:any,...rest:any[])=>{if(body.operation==='preview_update')return {view:0,plane_widget:{visible:true,hit_geometry:{axis_x:[1,2,3]}}};if(body.operation==='plane_drag')return {origin:[body.origin[0]+.25,0,0],normal:[1,1,1]};return original(body,...rest);});
   await check('辅助平面',false);await check('辅助平面',true);await act(async()=>vi.advanceTimersByTimeAsync(100));expect(mocked.viewportProps[0].planeWidget.visible).toBe(true);await act(async()=>mocked.viewportProps[0].onDraggingChange(true));
   for(let i=0;i<3;i++){await act(async()=>mocked.viewportProps[0].onPlaneDrag('axis_x',[[0,0,0],[0,0,1]],[[1,0,0],[1,0,1]]));expect(mocked.viewportProps[0].planeWidget.visible).toBe(true);await act(async()=>vi.advanceTimersByTimeAsync(100));}
   expect(Number(control('原点 X').value)).toBe(.75);
   await act(async()=>mocked.viewportProps[0].onDraggingChange(false));
  }finally{vi.useRealTimers();}
 });
 it('隐藏当前对象撤下其辅助平面，隐藏其他对象不撤下当前预览',async()=>{
  const spec=mocked.workspace.state.snapshot.spec;
  spec.pipeline.push({id:'visible-slice',input:'base',type:'slice',name:'显隐切面',parameters:{origin:[0,0,0],normal:[1,0,0]}});
  spec.layers.push({id:'visible-layer',input:'visible-slice',view:0,visible:true});await act(async()=>mocked.force());await click('显隐切面');await check('辅助平面',true);
  await click('隐藏 基础显示');expect(control('辅助平面').checked).toBe(true);await click('隐藏 显隐切面');expect(control('辅助平面').checked).toBe(false);expect(intents.at(-1).operation).toBe('preview_clear');
 });
 it('已应用Probe选择后直接显示权威采样行，不重复请求或展示旧对象行',async()=>{
  const value=mocked.workspace.state.snapshot;value.spec.probes.push({id:'ready-probe',input:'base',name:'已有探针',position:[2,0,0],fields:[],views:{}});value.probes={'ready-probe':{position:[2,0,0],valid:true,fields:{'point:temperature':[17.25]}}};await act(async()=>mocked.force());await click('已有探针');expect(host.querySelector('table[aria-label="采样结果表格"]')?.textContent).toContain('17.25');expect(client.query.mock.calls.some(([,q]:any)=>q.operation==='probe')).toBe(false);await click('基础显示');expect(host.querySelector('table[aria-label="采样结果表格"]')).toBeNull();
 });
});

describe('本轮输入与种子回归',()=>{
 it('坐标逐字符保留负号/小数中间态，未完成数值不预览或应用旧值',async()=>{vi.useFakeTimers();try{client.query.mockImplementation(async(_id:string,q:any)=>q.operation==='object_defaults'?{parameters:{point1:[0,0,0],point2:[1,1,1],resolution:11}}:{range:[0,12]});await click('线上点采样');await edit('线段起点 X','-');expect(control('线段起点 X').value).toBe('-');expect(control('线段起点 X').getAttribute('aria-invalid')).toBe('true');await act(async()=>vi.advanceTimersByTimeAsync(120));expect(intents.at(-1).operation).toBe('preview_clear');const before=intents.length;await click('应用');expect(intents.slice(before).some(c=>c.operation==='object_create')).toBe(false);await edit('线段起点 X','-2.');expect(control('线段起点 X').value).toBe('-2.');await edit('线段起点 X','-2.50');expect(control('线段起点 X').value).toBe('-2.50');await click('应用');expect(intents.filter(c=>c.operation==='object_create').at(-1).parameters.point1).toEqual([-2.5,0,0]);}finally{vi.useRealTimers();}});
 it('已应用流线隐藏预览也隐藏同对象同窗口的全部正式种子',async()=>{mocked.workspace.state.snapshot.spec.pipeline.push({id:'flow',input:'base',type:'streamline',name:'已应用流线',parameters:{seed_type:'sphere',seed_center:[0,0,0],seed_radius:1,seeds:8}});mocked.workspace.state.snapshot.spec.layers.push({id:'flow0',input:'flow',view:0,visible:true,helpers:{seeds_visible:true}});await act(async()=>mocked.force());await click('已应用流线');await click('显示种子');await click('隐藏种子');expect(intents).toContainEqual({operation:'display',id:'flow',view:0,helpers:{seeds_visible:false}});expect(intents.at(-1)).toEqual({operation:'preview_clear'});});
});


describe('宿主来源授权撤回',()=>{
 it('服务初始化失败仍显示完整工作台，保留文件菜单和渲染模式选择',async()=>{
  mocked.workspace={...mocked.workspace,id:'',state:null,status:'failed',error:'VIS unavailable'};
  mocked.viewportProps={};
  await act(async()=>root.render(<VisWorkbench client={client}/>));
  expect(host.querySelector('.vis-workbench')).not.toBeNull();
  expect(host.textContent).toContain('可视化资产');
  expect(host.querySelector('.vis-properties .vis-panel-heading h2')?.textContent).toBe('属性');
  expect(host.querySelector('.vis-file-menu')).not.toBeNull();
  expect(control('窗口0渲染模式').value).toBe('local');
  expect(host.textContent).toContain('VIS unavailable');
  expect(mocked.viewportProps[0]).toBeUndefined();
  await edit('窗口0渲染模式','remote');
  expect(control('窗口0渲染模式').value).toBe('remote');
  expect(mocked.workspace.command).not.toHaveBeenCalled();
 });
 it('关闭已打开服务器文件弹窗，迟到选择不再提交，已有管线保留',async()=>{await menu('打开服务器文件');const choose=mocked.selection.at(-1)!;await act(async()=>choose({root_id:'task-a',path:'old.vtk'}));const before=structuredClone(mocked.workspace.state.snapshot.spec);await act(async()=>root.render(<VisWorkbench client={client} sourceAccess={false}/>));expect(host.querySelector('[role="dialog"]')).toBeNull();await act(async()=>choose({root_id:'task-a',path:'late.vtk'}));expect(client.openServerFile).not.toHaveBeenCalled();expect(mocked.workspace.state.snapshot.spec).toEqual(before);expect(button('打开服务器文件').disabled).toBe(true);});
 it('上传返回前撤权时保留已上传字节身份但不继续追加新来源',async()=>{const wait=deferred<any>();client.upload.mockImplementationOnce(()=>wait.promise);await menu('上传文件并打开');await act(async()=>{const input=control('上传文件');Object.defineProperty(input,'files',{value:[new File(['vtk'],'old.vtk')]});input.dispatchEvent(new Event('change',{bubbles:true}));});expect(client.upload).toHaveBeenCalledOnce();await act(async()=>root.render(<VisWorkbench client={client} sourceAccess={false}/>));await act(async()=>wait.resolve({items:[{artifact_id:'uploaded-a',artifact:{id:'uploaded-a',name:'old.vtk'}}]}));expect(client.appendAsset).not.toHaveBeenCalled();expect(host.querySelector('[role="dialog"]')).toBeNull();});
 it('探针与线段结果开表格视图（同对象只开一个），一大两小放大当前窗口，作业导入显示可导入数',async()=>{
  const value=mocked.workspace.state.snapshot;value.spec.probes.push({id:'tp',input:'base',name:'表格探针',position:[1,0,0],fields:[],views:{}});value.probes={tp:{position:[1,0,0],valid:true,fields:{'point:temperature':[17.25]}}};
  value.spec.pipeline.push({id:'tl',input:'base',type:'plot_over_line',name:'表格线段',parameters:{}});
  client.query.mockImplementation(async(_id:string,q:any)=>q.operation==='chart_data'?{headers:['arc_length','temperature'],body:[[0,1],[1,2]]}:{range:[0,12]});
  await act(async()=>mocked.force());
  await click('查看 表格探针 表格');
  expect(host.querySelector('[aria-label="数据视图 表格探针 表格"]')?.textContent).toContain('point:temperature');
  await click('查看 表格线段 表格');
  expect(client.query).toHaveBeenCalledWith(expect.anything(),expect.objectContaining({operation:'chart_data',id:'tl'}));
  expect(host.querySelector('[aria-label="表格线段 表格"]')?.textContent).toContain('arc_length');
  await click('查看 表格线段 表格');
  expect(host.querySelectorAll('[aria-label="数据视图 表格线段 表格"]')).toHaveLength(1);
  await click('一大两小');
  expect(host.querySelector('.vis-stage')?.getAttribute('data-layout')).toBe('focus');
  const big=host.querySelector('[aria-label="数据视图 表格线段 表格"]') as HTMLElement;
  expect([big.style.top,big.style.height,big.style.width]).toEqual(['0%','62%','100%']);
  const small=[...host.querySelectorAll<HTMLElement>('.vis-view-grid>.vis-window'),host.querySelector<HTMLElement>('[aria-label="数据视图 表格探针 表格"]')!];
  expect(small.map(element=>element.style.top)).toEqual(['62%','62%','62%']);
  expect(small.map(element=>parseFloat(element.style.left).toFixed(1))).toEqual(['0.0','33.3','66.7']);
  await act(async()=>root.render(<VisWorkbench client={client} onJobImport={()=>{}} jobImportCount={3}/>));
  expect(host.querySelector('.vis-count-badge')?.textContent).toBe('3 个可导入');
 });
 it('资产与视图分离：空白视图用小眼睛显示，不合适的类型只提示，单资产替换，折线叠加，三维视图可全部关闭',async()=>{
  const table=(name:string)=>({name,format:'csv',offset:0,kind:'table',columns:['step','cl'],rows:[[1,0.1],[2,0.2]],total_rows:2,text:''});
  client.filePreview=vi.fn(async(query:any)=>table(query.path));client.tensorSlice=vi.fn(()=>new Promise(()=>{}));
  client.post=vi.fn(async()=>({data_files:[{root_id:'job',path:'a.csv',name:'a.csv',view:'table'},{root_id:'job',path:'b.csv',name:'b.csv',view:'table'},{root_id:'job',path:'f.npy',name:'f.npy',view:'tensor'}]}));
  mocked.workspace.enqueue=(task:(sid:string)=>Promise<any>)=>task('s');
  let controller:any=null;
  await act(async()=>root.render(<VisWorkbench client={client} onControllerReady={value=>{controller=value;}}/>));
  await act(async()=>{await controller.appendJobResults(['x'],'req-views');});
  const toast=()=>host.querySelector('.vis-toast')?.textContent||'';
  expect(host.querySelectorAll('.vis-data-window')).toHaveLength(3);
  // 关窗口不丢资产
  await click('关闭数据视图 a.csv');
  expect(host.querySelector('[aria-label="数据视图 a.csv"]')).toBeNull();
  expect([...host.querySelectorAll('.vis-tree-scroll .vis-data-asset b')].map(b=>b.textContent)).toEqual(['a.csv','b.csv','f.npy']);
  // 新建空白折线图：张量不合适只提示；两个表格叠加
  await click('空白折线图视图');
  expect(host.querySelector('.vis-eye-target')?.textContent).toContain('空白折线图视图');
  await click('显示 f.npy');
  expect(toast()).toBe('类型不合适：「f.npy」是张量，折线图视图显示不了');
  await click('显示 a.csv');await click('显示 b.csv');
  expect(host.querySelector('[aria-label="数据视图 a.csv、b.csv"] [aria-label="叠加折线：a.csv、b.csv"]')).not.toBeNull();
  expect(button('隐藏 a.csv').getAttribute('aria-pressed')).toBe('true');
  // 三维对象不能放进数据视图
  await click('显示 基础显示');
  expect(toast()).toBe('类型不合适：「基础显示」是三维对象，折线图视图显示不了');
  // 空白表格一次一个文件，再点另一个就替换
  await click('空白表格视图');
  await click('显示 a.csv');await click('显示 b.csv');
  expect(toast()).toBe('表格视图一次只显示一个文件，已把「a.csv」换成「b.csv」');
  expect(host.querySelectorAll('[aria-label="数据视图 b.csv"]')).toHaveLength(2);
  // 左侧单行只显示文件名和紧凑类型，右侧属性精简显示来源与路径（b.csv 同时在原表、折线叠加、新表 3 个视图中显示）
  expect(host.querySelector('.vis-tree-scroll .vis-data-asset .vis-asset-type')?.textContent).toBe('表格');
  await act(async()=>(host.querySelectorAll('.vis-tree-scroll .vis-data-asset .vis-data-asset-select')[1] as HTMLElement).click());
  expect(host.querySelector('.vis-asset-info')?.textContent).toContain('b.csv');
  expect(host.querySelectorAll('.vis-asset-info .vis-meta-row')).toHaveLength(2);
  // 最后一个三维视图也能关
  expect(button('关闭窗口0').disabled).toBe(false);
  await click('关闭窗口0');await click('关闭窗口1');
  expect(intents.filter(value=>value.operation==='view_close').map(value=>value.view)).toEqual([0,1]);
 });
 it('没有任何视图时舞台显示空状态，资产保留，小眼睛提示先新建视图',async()=>{
  const spec=mocked.workspace.state.snapshot.spec;spec.views=[];spec.layers=[];spec.layout=null;
  await act(async()=>root.render(<VisWorkbench client={client}/>));
  expect(host.querySelector('.vis-stage-empty')?.textContent).toContain('没有打开的视图');
  expect(host.querySelector('.vis-eye-target')?.textContent).toBe('当前没有视图，资产仍保留，新建视图后可显示');
  expect(host.querySelector('.vis-source')?.textContent).toContain('来源');
  await click('显示 基础显示');
  expect(host.querySelector('.vis-toast')?.textContent).toBe('当前没有视图，请先在右上角新建视图');
  await click('三维视图');
  expect(intents.at(-1)).toEqual(expect.objectContaining({operation:'view_create',view_type:'render',blank:true}));
  expect(intents.at(-1).view).toBeUndefined();
 });
 it('作业导入回执里的数据文件按配置的默认视图打开，左侧仅单行显示文件名与类型，版本作业归右侧来源属性',async()=>{
  client.filePreview=vi.fn(async(_root:string,path:string)=>path.endsWith('.json')?{name:'job_config.json',format:'json',offset:0,kind:'text',columns:[],rows:[],total_rows:0,text:'{"a":1}'}:{name:'forces.csv',format:'csv',offset:0,kind:'table',columns:['step','cl'],rows:[[1,0.1]],total_rows:1,text:''});
  client.post=vi.fn(async()=>({source_ids:['m1'],data_files:[
   {root_id:'job',path:'v1-r2/run_spn525eeaz/outputs/Postprocess/attempts/001/logs/forces.csv',name:'v1 / run_spn525eeaz / forces.csv',file_name:'forces.csv',version_id:'v1',job_id:'run_spn525eeaz',view:'table'},
   {root_id:'job',path:'v1-r2/run_spn525eeaz/outputs/Postprocess/attempts/001/config/job_config.json',name:'v1 / run_spn525eeaz / job_config.json',file_name:'job_config.json',version_id:'v1',job_id:'run_spn525eeaz',view:'text'},
  ]}));
  mocked.workspace.enqueue=(task:(sid:string)=>Promise<any>)=>task('s');
  let controller:any=null;
  await act(async()=>root.render(<VisWorkbench client={client} onControllerReady={value=>{controller=value;}}/>));
  await act(async()=>{await controller.appendJobResults(['a','b'],'req-1');});
  expect(client.post).toHaveBeenCalledWith('/api/phys/sessions/s/job-imports',expect.objectContaining({request_id:'req-1',artifact_ids:['a','b']}));
  expect(host.querySelector('[aria-label="数据视图 forces.csv"]')).not.toBeNull();
  expect(host.querySelector('[aria-label="数据视图 job_config.json"]')).not.toBeNull();
  // 左侧列表只显示简短文件名 + 类型，不含版本/作业前缀和长路径
  const rows=[...host.querySelectorAll('.vis-tree-scroll .vis-data-asset')];
  expect(rows.map(r=>r.querySelector('.vis-asset-name')?.textContent)).toEqual(['forces.csv','job_config.json']);
  expect(rows.map(r=>r.querySelector('.vis-asset-type')?.textContent)).toEqual(['表格','文本']);
  expect(rows[0].textContent).not.toContain('run_spn525eeaz');
  expect(rows[0].textContent).not.toContain('outputs/Postprocess');
  expect(host.querySelector('.vis-eye-target')?.textContent).toBe('当前显示作用于：job_config.json');
  // 点击左侧资产，右侧属性面板精简展示版本、作业与路径（不重复堆砌）
  await act(async()=>(rows[0].querySelector('.vis-data-asset-select') as HTMLElement).click());
  const info=host.querySelector('.vis-asset-info')?.textContent||'';
  expect(info).toContain('v1');
  expect(info).toContain('run_spn525eeaz');
  expect(info).toContain('v1-r2/run_spn525eeaz/outputs/Postprocess/attempts/001/logs/forces.csv');
  // 搜索框仍支持按作业 ID 过滤
  await edit('搜索对象树','run_spn525eeaz');
  expect(host.querySelectorAll('.vis-tree-scroll .vis-data-asset')).toHaveLength(2);
  // 三维来源同样在左侧单行展示简短文件名 + 三维类型，并在右侧「来源」页签精简展示版本、作业与路径
  mocked.workspace.state.snapshot.spec.sources[0]={id:'source',name:'v2 / run_cae999 / flow.vti',origin:{kind:'job',version_id:'v2',job_id:'run_cae999',file_name:'flow.vti',relative_path:'v2-r1/run_cae999/outputs/Solve/attempts/001/flow.vti'},ref:{asset_id:'asset'}} as any;
  await edit('搜索对象树','');
  await act(async()=>mocked.force());
  const sourceSummary=host.querySelector('.vis-source > summary') as HTMLElement;
  expect(sourceSummary.querySelector('.vis-asset-name')?.textContent).toBe('flow.vti');
  expect(sourceSummary.querySelector('.vis-asset-type')?.textContent).toBe('三维');
  expect(sourceSummary.textContent).not.toContain('run_cae999');
  await act(async()=>sourceSummary.click());
  const sourceInfo=host.querySelector('.vis-asset-info')?.textContent||'';
  expect(sourceInfo).toContain('v2');
  expect(sourceInfo).toContain('run_cae999');
  expect(sourceInfo).toContain('v2-r1/run_cae999/outputs/Solve/attempts/001/flow.vti');
 });
 it('服务器对话框里选中数据文件时打开数据视图，不进三维场景',async()=>{client.filePreview=vi.fn(async()=>({name:'m.csv',format:'csv',offset:0,kind:'table',columns:['t','p'],rows:[[0,1]],total_rows:1,text:''}));await menu('打开服务器文件');const choose=mocked.selection.at(-1)!;await act(async()=>choose({root_id:'runs',path:'data/m.csv'}));await click('打开数据视图');expect(client.openServerFile).not.toHaveBeenCalled();expect(host.querySelector('[aria-label="数据视图 m.csv"]')).not.toBeNull();expect(host.querySelector('[aria-label="m.csv 表格"]')?.textContent).toContain('p');await click('关闭数据视图 m.csv');expect(host.querySelector('[aria-label="数据视图 m.csv"]')).toBeNull();});
 it('时间轴收起后留在底部可重新展开；左侧与视口栏去重；全部功能在文件菜单右侧且视图控制在顶栏右侧',async()=>{
  // 时间轴收起后仍保留在 DOM 中，可通过「展开时间轴」恢复。
  const timeline=host.querySelector('.vis-timeline') as HTMLElement;
  const row=host.querySelector('.vis-timeline-row') as HTMLElement;
  expect(timeline.hasAttribute('data-collapsed')).toBe(false);
  expect(row.hidden).toBe(false);
  await click('收起时间轴');
  expect(timeline.hidden).toBe(false);
  expect(timeline.hasAttribute('data-collapsed')).toBe(true);
  expect(row.hidden).toBe(true);
  await click('展开时间轴');
  expect(timeline.hasAttribute('data-collapsed')).toBe(false);
  expect(row.hidden).toBe(false);
  // 左侧无重复三页签与四图标，中间无重复视图栏，顶栏无重复视图菜单与面板开关组。
  expect(host.querySelector('.vis-panel-tabs')).toBeNull();
  expect(host.querySelector('.vis-asset-toolbar')).toBeNull();
  expect(host.querySelector('.vis-viewbar')).toBeNull();
  expect(host.querySelector('.vis-view-menu')).toBeNull();
  expect(host.querySelector('.vis-panel-toggles')).toBeNull();
  // 顶栏左侧菜单组保留文件/对象/导出，全部功能紧跟分析工具（线段提取）右侧，最右侧为视图控制。
  const topbarChildren=[...host.querySelector('.vis-topbar')!.children].map(el=>el.className);
  expect(host.querySelector('.vis-topbar-menus')!.children).toHaveLength(3);
  expect(topbarChildren.indexOf('vis-all-features')).toBeGreaterThan(topbarChildren.indexOf('vis-analysis-tools'));
  expect(topbarChildren.indexOf('vis-all-features')).toBeLessThan(topbarChildren.indexOf('vis-topbar-views'));
  expect(host.querySelector('.vis-topbar-views .vis-new-view')).not.toBeNull();
  expect(host.querySelector('.vis-topbar-views .vis-layout-buttons')).not.toBeNull();
  expect(host.querySelector('.vis-topbar-views .vis-switch')).not.toBeNull();
  // 单视图多窗口时可在视口标题下拉里切换窗口。
  await click('单视图');
  const switcher=host.querySelector('select.vis-window-switcher') as HTMLSelectElement;
  expect(switcher).not.toBeNull();
  expect(switcher.value).toBe('view:0');
  await act(async()=>{switcher.value='view:1';switcher.dispatchEvent(new Event('change',{bubbles:true}));});
  expect((host.querySelector('select.vis-window-switcher') as HTMLSelectElement).value).toBe('view:1');
 });
 it('批量导入数据文件按顺序加载且默认只打开前 4 个视图，超出单会话 20 个资产上限时拒绝',async()=>{
  client.filePreview=vi.fn(async(_root:string,path:string)=>({name:path.split('/').pop()||'a.csv',format:'csv',offset:0,kind:'table',columns:['t','v'],rows:[[0,1]],total_rows:1,text:''}));
  const six=Array.from({length:6},(_,i)=>({root_id:'job',path:`v1/m${i+1}.csv`,name:`v1 / j1 / m${i+1}.csv`,view:'table'}));
  client.post=vi.fn(async()=>({source_ids:[],data_files:six}));
  mocked.workspace.enqueue=(task:(sid:string)=>Promise<any>)=>task('s');
  let controller:any=null;
  const counts:[number,number][]=[];
  await act(async()=>root.render(<VisWorkbench client={client} assetLimits={{maxSessionAssets:20,autoOpenDataWindows:4,sequentialLoadDelayMs:1}} onControllerReady={value=>{controller=value;}} onAssetCountChange={(c,l)=>{counts.push([c,l]);}}/>));
  await act(async()=>{await controller.appendJobResults(['a1','a2','a3','a4','a5','a6'],'req-batch');});
  // 全部 6 个进入左侧资产栏，但默认只打开前 4 个窗口并提示剩余 2 个。
  expect(host.querySelectorAll('.vis-data-asset')).toHaveLength(6);
  expect(host.querySelectorAll('.vis-data-window')).toHaveLength(4);
  expect(host.querySelector('.vis-notice')?.textContent).toContain('默认打开前 4 个视图');
  expect(host.querySelector('.vis-notice')?.textContent).toContain('其余 2 个');
  expect(counts.at(-1)?.[1]).toBe(20);
  // 超出单会话 20 资产上限时直接拒绝，不再向后端发请求。
  const before=vi.mocked(client.post).mock.calls.length;
  await expect(act(async()=>{await controller.appendJobResults(Array.from({length:16},(_,i)=>`x${i}`),'req-over');})).rejects.toThrow(/20/);
  expect(vi.mocked(client.post).mock.calls.length).toBe(before);
 });
});

describe('多案例时间轴与相机联动辅助平面回归',()=>{
 it('多瞬态来源展示时间轴数据源下拉，单来源隐藏，切换来源和选帧仅带对应source提交',async()=>{
  const snap=mocked.workspace.state.snapshot;
  snap.times=[0,0.1,0.2];
  snap.source_times={source:[0,0.1,0.2]};
  snap.spec.time={value:0,active_source:'source',per_source:{source:0}};
  await act(async()=>mocked.force());
  // 只有一个瞬态来源时不显示下拉框，避免界面多余干扰。
  expect(host.querySelector('select.vis-timeline-source')).toBeNull();

  // 加入第二个不同时间戳的瞬态来源后，时间轴出现数据源切换下拉框。
  snap.spec.sources.push({id:'s2',name:'c008.vtkhdf',ref:{asset_id:'a2',revision:'r2'}});
  snap.source_times={source:[0,0.07759,0.15517,0.23276,0.31034],s2:[0.07759,0.15517,0.23276,0.31034]};
  snap.times=[0,0.07759,0.15517,0.23276,0.31034];
  snap.spec.time={value:0,active_source:'source',per_source:{source:0,s2:0.07759}};
  await act(async()=>mocked.force());
  const sourceSelect=control('时间轴数据源') as unknown as HTMLSelectElement;
  expect(sourceSelect).not.toBeNull();
  expect([...sourceSelect.options].map(o=>o.textContent)).toEqual(['来源（5 帧）','c008.vtkhdf（4 帧）']);
  expect(sourceSelect.value).toBe('source');

  // 切换到第二个来源：发出带 source:'s2' 的 time 命令，保留该来源自己的起始时间 0.07759。
  await edit('时间轴数据源','s2');
  expect(intents.at(-1)).toEqual({operation:'time',source:'s2',value:0.07759});

  // 模拟后端返回切换后的快照，并在该来源上切到 0.23276。
  snap.times=[0.07759,0.15517,0.23276,0.31034];
  snap.spec.time={value:0.07759,active_source:'s2',per_source:{source:0,s2:0.07759}};
  await act(async()=>mocked.force());
  await edit('时间步','0.23276');
  expect(intents.at(-1)).toEqual({operation:'time',source:'s2',value:0.23276});
 });

 it('相机联动下应用或隐藏Slice辅助平面后切换视口、改Display显隐及切联动均不复活平面',async()=>{
  vi.useFakeTimers();
  try{
   client.query.mockImplementation(async(_id:string,q:any)=>q.operation==='object_defaults'?{parameters:{origin:[0,0,0],normal:[1,0,0]}}:{range:[0,12]});
   const original=mocked.workspace.command.getMockImplementation();
   mocked.workspace.command.mockImplementation(async(body:any,...rest:any[])=>{
    if(body.operation==='preview_update'){
     mocked.workspace.state.snapshot.attachments={seeds:{},plane_widget:{visible:true,handles:['axis_x']}};
     const res=await original(body,...rest);
     return {...(res||{}),view:body.view,plane_widget:{visible:true,hit_geometry:{axis_x:[0,0,0,1,0,0,0,1,0]}}};
    }
    if(body.operation==='preview_clear'||body.operation==='link_views'){
     mocked.workspace.state.snapshot.attachments={seeds:{},plane_widget:{visible:false,handles:[]}};
     if(body.operation==='link_views')mocked.workspace.state.snapshot.spec.link_groups=body.views?.length?[{views:body.views}]:[];
    }
    if(body.operation==='object_create'){
     mocked.workspace.state.snapshot.spec.layers.push({id:`layer-${body.id}-0`,input:body.id,view:0,visible:true},{id:`layer-${body.id}-1`,input:body.id,view:1,visible:true});
    }
    return original(body,...rest);
   });

   // 1. 开启相机联动，创建并应用 Slice，辅助平面关闭。
   await check('相机联动',true);
   await click('Slice 切面');
   await act(async()=>vi.advanceTimersByTimeAsync(100));
   expect(control('辅助平面').checked).toBe(true);
   await click('应用');
   await act(async()=>vi.advanceTimersByTimeAsync(100));
   expect(control('辅助平面').checked).toBe(false);

   // 2. 点击 RenderView2（模拟旋转联动视口）：绝不补发 preview_update，辅助平面保持关闭。
   const beforeSwitch=intents.filter(c=>c.operation==='preview_update').length;
   await click('RenderView2');
   await act(async()=>vi.advanceTimersByTimeAsync(120));
   expect(intents.filter(c=>c.operation==='preview_update')).toHaveLength(beforeSwitch);
   expect(control('辅助平面').checked).toBe(false);

   // 3. 手动重新开启辅助平面，再切到「显示」页签取消勾选「显示辅助平面」：立即发送 preview_clear 且参数页同步关闭。
   await check('辅助平面',true);
   await act(async()=>vi.advanceTimersByTimeAsync(100));
   expect(mocked.viewportProps[1].planeWidget?.visible).toBe(true);
   await click('显示');
   await check('显示辅助平面',false);
   await act(async()=>vi.advanceTimersByTimeAsync(100));
   expect(intents.at(-1).operation).toBe('preview_clear');
   expect(mocked.viewportProps[1].planeWidget).toBeUndefined();
   await click('参数');
   expect(control('辅助平面').checked).toBe(false);

   // 4. 再次开启辅助平面后关闭相机联动，移动鼠标触发 onPlaneHover 不得复活已清空的平面。
   await check('辅助平面',true);
   await act(async()=>vi.advanceTimersByTimeAsync(100));
   expect(mocked.viewportProps[1].planeWidget?.visible).toBe(true);
   await check('相机联动',false);
   await act(async()=>vi.advanceTimersByTimeAsync(100));
   expect(control('辅助平面').checked).toBe(false);
   expect(mocked.viewportProps[1].planeWidget).toBeUndefined();
   const beforeHover=intents.filter(c=>c.operation==='preview_update').length;
   await act(async()=>mocked.viewportProps[1].onPlaneHover?.('axis_x'));
   await act(async()=>vi.advanceTimersByTimeAsync(100));
   expect(intents.filter(c=>c.operation==='preview_update')).toHaveLength(beforeHover);
  }finally{
   vi.useRealTimers();
  }
 });
});
