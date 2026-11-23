/** 无框架浏览器适配回归：身份、固定修订、真实错误与迟到响应。 */
const {test} = require('node:test');
const assert = require('node:assert/strict');
const vm = require('node:vm');
const {readFileSync} = require('node:fs');
const path = require('node:path');
const source = readFileSync(path.join(__dirname,'../../src/ai4e_viz/trameUI/client/workspace.js'),'utf8');

/** 为同源适配器注入可观测 HTTP 与确定性场景响应。 */
function setup(handler, pathname='/vis/api/phys/view/ctx/session/') {
  const calls=[], notifications=[], timers=[];
  const location={pathname, search:''};
  const sandbox={window:{location,addEventListener(){}}, location, URLSearchParams,
    setTimeout(fn){timers.push(fn);return timers.length;},clearTimeout(){},
    fetch:async(url,options)=>{calls.push({url,body:options?.body ? JSON.parse(options.body) : null});return handler(url,options);}};
  vm.runInNewContext(source,sandbox);
  return {calls,notifications,timers,serverFiles:sandbox.window.ai4eWorkspace.serverFiles,dispatch:async(action,payload={},request_id=action)=>sandbox.window.ai4eWorkspace.dispatch({action,payload,request_id},value=>notifications.push(value))};
}
/** 模拟协议边界返回值，而非绕过被测的请求组装。 */
function response(body,ok=true) { return {ok,json:async()=>body}; }

test('保存复用受控前缀、当前场景与乐观版本，输出透明参数原样交接',async()=>{
  const spec={views:[{id:0}],layers:[]};
  const s=setup(url=>{
    if(url.endsWith('/commands'))return response({spec});
    if(url.endsWith('/exports'))return response({visualization_id:'a',export_id:'e',status:'succeeded',files:[{name:'a b.png'}]});
    return response({visualization_id:'a',revision:2,name:'场'});
  });
  await s.dispatch('save',{name:'场'});await s.dispatch('save',{name:'场'});
  assert.equal(s.calls[1].url,'/vis/api/visualizations');
  assert.equal(s.calls[1].body.context_id,'ctx');
  assert.deepEqual(s.calls[3].body.expected_revision,2);
  await s.dispatch('export',{format:'png',transparent_background:true});
  assert.equal(s.calls.at(-1).body.options.transparent_background,true);
  assert.equal(s.calls.at(-1).body.revision,2);
  assert.match(s.notifications.at(-1).output_files[0].url,/a%20b\.png\?context_id=ctx$/);
});

test('未保存或保存后改变场景时拒绝导出，不启动输出任务',async()=>{
  let spec={views:[{id:0}]};
  const s=setup(url=>url.endsWith('/commands')?response({spec}):response({visualization_id:'a',revision:1}));
  await s.dispatch('export',{format:'png'});assert.match(s.notifications.at(-1).error,/请先保存/);
  await s.dispatch('save',{name:'场'});spec={views:[{id:1}]};
  await s.dispatch('export',{format:'png'});assert.match(s.notifications.at(-1).error,/未保存改动/);
  assert.equal(s.calls.some(call=>call.url.endsWith('/exports')),false);
});

test('打开失败保留保存身份，并将服务校验错误返回 Trame',async()=>{
  let fail=false;
  const s=setup(url=>{
    if(url.endsWith('/commands'))return fail?response({detail:'invalid_spec'},false):response({spec:{views:[]}});
    if(url.includes('/a?'))return response({visualization_id:'other',revision:9,spec:{views:[{id:0}]}});
    return response({visualization_id:'original',revision:1});
  });
  await s.dispatch('save',{name:'场'});fail=true;
  await s.dispatch('open',{id:'a'});assert.equal(s.notifications.at(-1).error,'invalid_spec');
  fail=false;await s.dispatch('save',{name:'场'});
  assert.equal(s.calls.at(-1).body.visualization_id,'original');
});

test('前一个列表的迟到结果不覆盖后一个表单',async()=>{
  let finish;
  const s=setup(url=>url.endsWith('/api/artifacts')?new Promise(resolve=>{finish=()=>resolve(response({items:[{id:'late'}]}));}):response({items:[{kind:'phys_field',visualization_id:'fresh',name:'fresh',revision:1}]}));
  const pending=s.dispatch('list_sources',{},'old');await Promise.resolve();await Promise.resolve();
  await s.dispatch('list_assets',{},'new');finish();await pending;
  assert.equal(s.notifications.length,1);assert.equal(s.notifications[0].request_id,'new');
});

test('切换表单后正在途中的旧轮询不污染界面',async()=>{
  let finish, polled=false;
  const s=setup(url=>{
    if(url.endsWith('/commands'))return response({spec:{views:[]}});
    if(url.endsWith('/exports'))return response({visualization_id:'a',export_id:'e',status:'running'});
    if(url.includes('/exports/e?')){polled=true;return new Promise(resolve=>{finish=()=>resolve(response({visualization_id:'a',export_id:'e',status:'succeeded',files:[]}));});}
    if(url.includes('/api/artifacts'))return response({items:[]});
    return response({visualization_id:'a',revision:1});
  });
  await s.dispatch('save',{name:'场'});await s.dispatch('export',{format:'png'},'export');
  const poll=s.timers[0]();assert.equal(polled,true);
  await s.dispatch('list_sources',{},'new');finish();await poll;
  assert.equal(s.notifications.at(-1).request_id,'new');
});

test('服务器目录浏览只交接上下文与相对目录，打开与案例走独立入口',async()=>{
  const s=setup(url=>{
    if(url.includes('/api/server-files'))return response({roots:[{text:'结果',value:'runs'}],root_id:'runs',directory:'任务一',items:[{name:'a.vtk',path:'任务一/a.vtk',directory:false}],offset:0,more:false});
    if(url.includes('/api/examples'))return response({items:[{id:'blade',name:'叶片'}]});
    return response({spec:{sources:[]}});
  });
  const listed=await s.serverFiles({root_id:'runs',directory:'任务一',offset:0});
  assert.match(s.calls[0].url,/context_id=ctx/);
  assert.equal(new URL(s.calls[0].url,'http://local').searchParams.get('directory'),'任务一');
  assert.equal(listed.items[0].path,'任务一/a.vtk');
  await s.dispatch('open_server',{root_id:'runs',path:'任务一/a.vtk'});
  assert.equal(s.calls.at(-1).url,'/vis/api/phys/sessions/session/files');
  assert.deepEqual(s.calls.at(-1).body,{context_id:'ctx',root_id:'runs',path:'任务一/a.vtk'});
  assert.equal(s.notifications.at(-1).close,true);
  await s.dispatch('list_examples');
  assert.equal(s.notifications.at(-1).file_items[0].value,'blade');
  await s.dispatch('open_example',{example_id:'blade'});
  assert.equal(s.calls.at(-1).url,'/vis/api/phys/sessions/session/examples');
  assert.equal(s.calls.at(-1).body.example_id,'blade');
});

test('服务器文件打开失败仍在当前表单显示真实错误',async()=>{
  const s=setup(()=>response({detail:'所选文件或目录不存在'},false));
  await s.dispatch('open_server',{root_id:'runs',path:'gone.vtk'});
  assert.equal(s.notifications.at(-1).error,'所选文件或目录不存在');
  assert.equal(s.notifications.at(-1).close,undefined);
});
