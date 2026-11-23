/** JupyterLab只读 Contents 适配测试；真实官方组件另做正式Web验收。 */
const {test}=require('node:test');
const assert=require('node:assert/strict');
const vm=require('node:vm');
const {readFileSync}=require('node:fs');
const path=require('node:path');
const source=readFileSync(path.join(__dirname,'../../src/ai4e_viz/trameUI/client/server-files.js'),'utf8');
/** 只隔离纯目录协议，不以此冒充官方widget集成。 */
function setup(load,initial) {const sandbox={window:{}};vm.runInNewContext(source,sandbox);return sandbox.window.PhysFileBrowser.connector(load,initial);}
const roots=[{text:'作业',value:'work'},{text:'NAS',value:'nas'}];
/** 模拟服务目录响应。 */
function listing(items=[],more=false,offset=0,directory='',root_id='work') {return {roots,root_id,directory,items,more,offset};}

test('分页只加载当前目录，中文子目录和多根身份独立',async()=>{
 const calls=[];
 const c=setup(async(root,directory,offset)=>{
  calls.push({root,directory,offset});
  return listing(directory?[{name:'结果.vtk',path:'任务/结果.vtk',directory:false}]:[{name:'任务',path:'任务',directory:true}],false,offset,directory,root);
 },listing(Array.from({length:100},(_,i)=>({name:`${i}.vtk`,path:`${i}.vtk`,directory:false})),true));
 const first=await c.directory('work');
 assert.equal(first.content.length,101);assert.equal(first.writable,false);assert.equal(calls[0].offset,100);
 assert.equal(c.selection('work:任务'),null);
 const nested=await c.directory('work','任务');
 assert.equal(nested.content[0].name,'结果.vtk');
 assert.deepEqual({...c.selection('work:任务/结果.vtk')},{root_id:'work',path:'任务/结果.vtk'});
 assert.equal(c.selection('nas:任务/结果.vtk'),null);
 await c.directory('nas','任务');assert.equal(calls.at(-1).root,'nas');
});

test('未知根与越界不发请求，伪造文件选择无效',async()=>{
 let calls=0;const c=setup(async()=>{calls++;return listing();},listing());
 for(const [root,path] of [['forged',''],['work','../other'],['work','任务/../other'],['work','a\\b']])await assert.rejects(c.directory(root,path));
 assert.equal(c.selection('work:forged.vtk'),null);assert.equal(calls,0);
});

test('服务失败、错根、错页码和无进展分页不能变成空目录',async()=>{
 for(const response of [listing([],true),listing([],false,1),listing([],false,0,'','nas'),listing([{name:'a',path:'../a',directory:true}])]){
  const c=setup(async()=>response,response);
  await assert.rejects(c.directory('work'),/分页|身份|授权目录/);
 }
 const c=setup(async()=>{throw new Error('无权限');},listing());
 await assert.rejects(c.directory('work','受限'),/无权限/);
});
