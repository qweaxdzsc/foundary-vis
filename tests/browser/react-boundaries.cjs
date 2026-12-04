/** 独立故障边界验收：真实UI/下载/进程取消，LIC握手和只读输出查询故障由精确网络中断注入。 */
const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict'),crypto=require('node:crypto');
const {execFileSync}=require('node:child_process');
const {chromium}=require(process.env.AI4E_VIS_PLAYWRIGHT||'playwright');
const target=process.env.AI4E_VIS_TEST_URL,evidence=process.env.AI4E_VIS_EVIDENCE,fixtures=process.env.AI4E_VIS_FIXTURES;
if(!target||!evidence||!fixtures)throw Error('必须明确隔离候选、证据和授权夹具目录');
const base=new URL(target).origin;

/** 每个边界独立会话，失败继续记录其他项，最终仅删除自己创建的会话。 */
async function main(){
 fs.mkdirSync(evidence,{recursive:true});
 const browser=await chromium.launch({headless:true,...(process.env.AI4E_VIS_BROWSER_EXECUTABLE?{executablePath:process.env.AI4E_VIS_BROWSER_EXECUTABLE}:{})});
 const steps=[],allSessions=[],cleanup=[],errors=[],http=[],commands=[],failedRequests=[],intentionalHttp=[],intentionalConnections=[];
 let page,sid,cid;
 async function fresh(mode='local'){
  sid=undefined;cid=undefined;
  page=await browser.newPage({viewport:{width:1800,height:1200}});page.setDefaultTimeout(20000);
  page.on('pageerror',e=>errors.push({sid,error:e.stack||e.message}));
  page.on('requestfailed',r=>failedRequests.push({sid,url:r.url(),failure:r.failure()}));
  page.on('response',async r=>{
   if(new URL(r.url()).pathname==='/api/phys/sessions'&&r.request().method()==='POST'){
    const s=await r.json().catch(()=>({}));if(s.session_id){sid=s.session_id;cid=s.context_id;allSessions.push({sid,cid});}
   }
   if(r.url().includes('/commands')&&r.request().method()==='POST')commands.push({sid,request:r.request().postDataJSON(),response:await r.json().catch(()=>null),status:r.status()});
   if(r.status()>=400)http.push({sid,path:new URL(r.url()).pathname,status:r.status(),request:r.request().postData(),body:await r.text().catch(()=> '')});
  });
  await page.goto(target);await page.getByLabel('渲染模式',{exact:true}).selectOption(mode);await page.getByRole('button',{name:'打开工作台',exact:true}).click();
  await page.locator(`[data-testid="viewport-0"][data-mode="${mode}"][data-render-status="ready"]`).waitFor({timeout:90000});
 }
 async function state(){const r=await page.request.get(`${base}/api/phys/sessions/${sid}?context_id=${cid}`);assert.ok(r.ok(),await r.text());return r.json();}
 async function until(predicate){let s;for(let i=0;i<200;i++){s=await state();if(predicate(s))return s;await page.waitForTimeout(100);}fs.writeFileSync(path.join(evidence,`timeout-${sid}.json`),JSON.stringify(s,null,2));throw Error('权威快照等待超时');}
 async function commandReceipt(predicate){for(let i=0;i<150;i++){const value=commands.filter(c=>c.sid===sid).findLast(predicate);if(value)return value;await page.waitForTimeout(100);}throw Error('真实命令回执等待超时');}
 async function menu(name){const summary=page.locator('.vis-file-menu summary');if(!(await page.locator('.vis-file-menu').evaluate(e=>e.open)))await summary.click();await page.getByRole('button',{name,exact:true}).click();}
 async function open(name,directory){await menu('打开服务器文件');const d=page.getByRole('dialog',{name:'打开服务器文件'});if(directory)await d.locator('.jp-DirListing-itemText').getByText(directory,{exact:true}).dblclick();await d.locator('.jp-DirListing-itemText').getByText(name,{exact:true}).click();await d.getByRole('button',{name:'打开选中文件'}).click();return d;}
 async function goodOpen(name='解析标量向量.vti'){const d=await open(name);await d.waitFor({state:'hidden'});await until(s=>s.snapshot.spec.sources.length===1);await page.locator('[data-testid="viewport-0"][data-render-status="ready"]').waitFor({timeout:60000});}
 async function save(){await menu('保存配置');const d=page.getByRole('dialog',{name:'保存配置'});await d.getByLabel('配置名称').fill(`边界验收-${Date.now()}`);await d.getByRole('button',{name:/^保存(新配置|后续修订)$/}).click();await d.waitFor({state:'hidden'});await page.getByRole('status').filter({hasText:'已保存'}).waitFor();}
 async function step(name,ids,action){try{const detail=await action();steps.push({name,feature_ids:ids,status:'passed',detail});console.log('PASS',name);}catch(e){steps.push({name,feature_ids:ids,status:'failed',error:e.stack});process.exitCode=1;console.error(e.stack);if(page)await page.screenshot({path:path.join(evidence,`failed-${steps.length}.png`)}).catch(()=>{});}finally{if(page)await page.close();if(sid&&cid){const cleanupContext=await browser.newContext();try{const response=await cleanupContext.request.delete(`${base}/api/phys/sessions/${sid}?context_id=${cid}`);const own=allSessions.find(value=>value.sid===sid);if(own)own.step_deleted_status=response.status();}finally{await cleanupContext.close();}}}}
 try{
  await step('真实Local视口WebM录制、下载和首帧解码',['X05','X07'],async()=>{
   await fresh('local');await goodOpen();await page.getByLabel('云图物理量',{exact:true}).selectOption('point|Temperature');await page.getByRole('button',{name:/^应用(?:属性)?$/}).click();await until(s=>s.snapshot.spec.layers[0].field?.name==='Temperature');await save();
   await menu('录制实际视口');await page.waitForFunction(()=>document.querySelector('.vis-file-menu nav')?.textContent.includes('停止录制'),{},{timeout:15000});
   if(await page.locator('.vis-file-menu').evaluate(e=>e.open))await page.locator('.vis-file-menu summary').click();
   await page.waitForTimeout(600);await page.getByRole('button',{name:'顶',exact:true}).click();await page.waitForTimeout(700);await menu('停止录制');
   const region=page.getByRole('region',{name:'输出状态'});await region.getByText('webm · succeeded',{exact:true}).waitFor({timeout:30000});
   const r=await page.request.get(new URL(await region.locator('a[download]').first().getAttribute('href'),base).href);assert.ok(r.ok(),await r.text());const bytes=await r.body(),file=path.join(evidence,'actual-local.webm');assert.ok(bytes.length>1000);fs.writeFileSync(file,bytes);
   const decoded=JSON.parse(execFileSync(path.resolve(__dirname,'../../.venv/bin/python'),['-c',"import imageio.v2 as i,json,sys;r=i.get_reader(sys.argv[1]);f=r.get_data(0);assert f.shape[:2]==(720,1280),f.shape;assert f.std()>1;h,w=f.shape[:2];c=f[int(h*.3):int(h*.7),int(w*.35):int(w*.65),:3];pixels=int((abs(c.astype(float)-f[1,1,:3]).max(axis=2)>12).sum());assert pixels>200;print(json.dumps({'width':int(w),'height':int(h),'std':float(f.std()),'central_model_pixels':pixels}));r.close()",file],{encoding:'utf8'}));
   return {size:bytes.length,sha256:crypto.createHash('sha256').update(bytes).digest('hex'),decoded};
  });
  await step('实际长PNG序列在运行中取消且无成功文件',['X06'],async()=>{
   await fresh('remote');await goodOpen('时序.pvd');await save();await menu('导出结果');const d=page.getByRole('dialog',{name:'导出结果'});await d.getByLabel('输出格式').selectOption('png_sequence');await d.getByLabel('输出宽度').fill('320');await d.getByLabel('输出高度').fill('240');await d.getByLabel('输出时间（逗号分隔，留空全部）').fill(Array.from({length:300},(_,i)=>[0,.5,1][i%3]).join(','));
   const responseWait=page.waitForResponse(r=>new URL(r.url()).pathname.endsWith('/exports')&&r.request().method()==='POST');await d.getByRole('button',{name:'开始导出'}).click();const created=await (await responseWait).json();
   const read=async()=>{const r=await page.request.get(`${base}/api/visualizations/${created.visualization_id}/exports/${created.export_id}?context_id=${cid}`);assert.ok(r.ok(),await r.text());return r.json();};
   let running;for(let i=0;i<100;i++){running=await read();if(running.status==='running'&&running.progress?.completed>0)break;assert.notEqual(running.status,'succeeded','必须在真实输出进程仍运行时取消');await page.waitForTimeout(100);}assert.equal(running.status,'running');assert.ok(running.progress.completed>0,'必须有实际帧输出后再取消');
   const region=page.getByRole('region',{name:'输出状态'});await region.getByRole('button',{name:'取消输出',exact:true}).click();await region.getByText('png_sequence · canceled',{exact:true}).waitFor({timeout:20000});
   const initial=await read();assert.equal(initial.status,'canceled');assert.deepEqual(initial.files,[]);assert.equal(await region.locator('a[download]').count(),0);await page.waitForTimeout(1200);const final=await read();assert.equal(final.status,'canceled');assert.deepEqual(final.files,[]);
   return {created,running,initial,final};
  });
  await step('LIC渲染握手精确断开后按原提交修订补偿',['D08'],async()=>{
   await fresh('local');await goodOpen();await page.getByLabel('云图物理量',{exact:true}).selectOption('point|Temperature');await page.getByLabel('显示模式',{exact:true}).selectOption('surface');await page.getByRole('button',{name:/^应用(?:属性)?$/}).click();await until(s=>s.snapshot.spec.layers[0].field?.name==='Temperature');const before=await state();const original=before.snapshot.spec.layers[0];let injected=0;
   const route=`**/api/phys/sessions/${sid}/render-connections*`;
   await page.route(route,async r=>{const b=r.request().postDataJSON();if(b?.mode==='remote'&&injected===0){injected++;intentionalConnections.push(r.request().url());await r.abort('failed');}else await r.continue();});
   await page.getByLabel('云图物理量',{exact:true}).selectOption('point|Velocity');await page.getByLabel('显示模式',{exact:true}).selectOption('surface_lic');await page.getByRole('button',{name:/^应用(?:属性)?$/}).click();
   await until(s=>s.scene_revision>before.scene_revision&&s.snapshot.spec.layers[0].style.mode===original.style.mode&&s.snapshot.spec.views[0].renderer==='local');
   await page.locator('[data-testid="viewport-0"][data-mode="local"][data-render-status="ready"]').waitFor({timeout:60000});await page.unroute(route);assert.equal(injected,1);
   const own=commands.filter(c=>c.sid===sid),lic=own.find(c=>(c.request.command?.display||c.request.command)?.style?.mode==='surface_lic'),rollback=own.find(c=>c.request.command?.operation==='display'&&c.request.command?.style?.mode===original.style.mode&&c.request.expected_scene_revision>before.scene_revision);
   assert.ok(lic,'必须真实提交LIC显示命令');assert.ok(rollback,'必须按旧显示参数补偿');assert.equal(rollback.request.expected_scene_revision,lic.response.scene_revision);const final=await state();
   assert.deepEqual(final.snapshot.spec.layers[0].style,original.style);assert.deepEqual(final.snapshot.spec.layers[0].field,original.field);assert.deepEqual(final.snapshot.spec.layers[0].color,original.color);assert.equal(final.snapshot.spec.views[0].renderer,'local');assert.equal(own.some(c=>c.request.command?.operation==='view_update'&&c.request.command?.renderer),false);
   return {injected,lic,rollback,final_revision:final.scene_revision};
  });
  await step('独立三帧PVD缺失成员UI报错并保留原场景修订',['T04'],async()=>{
   const dir=`边界缺帧-${Date.now()}`,root=path.join(fixtures,dir);fs.mkdirSync(root);cleanup.push(root);for(const i of [0,2])fs.copyFileSync(path.join(fixtures,`frame-${i}.vti`),path.join(root,`frame-${i}.vti`));fs.copyFileSync(path.join(fixtures,'时序.pvd'),path.join(root,'缺帧.pvd'));
   await fresh('local');await goodOpen();await save();const before=await state(),d=await open('缺帧.pvd',dir);await page.locator('.vis-error[role=alert]').waitFor();const message=await page.locator('.vis-error[role=alert]').innerText();assert.match(message,/source_member_outside_root_or_missing|missing_time_frame/);intentionalHttp.push({path:`/api/phys/sessions/${sid}/files`,status:422,body:'source_member_outside_root_or_missing'});assert.equal(await d.isVisible(),true);const after=await state();assert.deepEqual(after.snapshot.spec,before.snapshot.spec);assert.equal(after.scene_revision,before.scene_revision);return {message,before_revision:before.scene_revision,after_revision:after.scene_revision,fixture:{pvd:'缺帧.pvd',present:[0,2],missing:[1]}};
  });
  await step('种子预览显式隐藏后编辑和应用不复活，Slice/Probe显隐可用',['A05','A07','A11','V04'],async()=>{
   await fresh('local');await goodOpen();const before=await state(),baseNode=before.snapshot.spec.pipeline[0];
   const own=()=>commands.filter(c=>c.sid===sid),previews=()=>own().filter(c=>c.request.command?.operation==='preview_update');
   await page.getByRole('button',{name:'流线',exact:true}).click();await page.getByLabel('起点类型',{exact:true}).selectOption('sphere');await page.getByLabel('种子数',{exact:true}).fill('5');await page.getByLabel('半径',{exact:true}).fill('.3');await page.getByLabel('积分长度',{exact:true}).fill('1');await page.waitForTimeout(250);
   assert.equal(previews().some(c=>c.request.command.kind==='streamline'),false,'新种子草稿默认不自动显示候选');
   await page.getByRole('button',{name:'显示种子',exact:true}).click();await page.getByRole('button',{name:'隐藏种子',exact:true}).waitFor();for(let i=0;i<100&&!previews().some(c=>c.request.command.kind==='streamline'&&c.response?.result?.preview==='streamline');i++)await page.waitForTimeout(50);
   const sphere=await commandReceipt(c=>c.request.command?.kind==='streamline'&&c.request.command?.parameters?.seed_type==='sphere'&&c.response?.result?.preview==='streamline');assert.equal(sphere.response.result.plane_widget.visible,false);await page.screenshot({path:path.join(evidence,'seed-preview-visible.png')});
   await page.getByLabel('起点类型',{exact:true}).selectOption('plane');const plane=await commandReceipt(c=>c.request.command?.kind==='streamline'&&c.request.command?.parameters?.seed_type==='plane'&&c.response?.result?.preview==='streamline');assert.equal(plane.response.result.plane_widget.visible,false);assert.deepEqual((await state()).snapshot.spec,before.snapshot.spec,'候选种子不创建正式流线');
   await page.getByRole('button',{name:'隐藏种子',exact:true}).click();await page.waitForTimeout(200);const count=previews().length;await page.getByLabel('积分长度',{exact:true}).fill('1.5');await page.waitForTimeout(250);assert.equal(previews().length,count);assert.equal(own().at(-1).request.command.operation,'preview_clear');await page.screenshot({path:path.join(evidence,'seed-preview-hidden.png')});
   await page.getByRole('button',{name:'应用',exact:true}).click();await until(s=>s.snapshot.spec.pipeline.some(n=>n.type==='streamline'));await page.waitForTimeout(200);assert.equal(previews().length,count);assert.equal(await page.getByRole('button',{name:'显示种子',exact:true}).count(),1);const stream=(await state()).snapshot.spec.pipeline.find(n=>n.type==='streamline');assert.ok((await state()).snapshot.datasets[stream.id].points>0);
   await page.locator('.vis-tree-label').getByText(baseNode.name,{exact:true}).click();await page.getByRole('button',{name:'Slice 切面',exact:true}).click();await page.getByRole('checkbox',{name:'辅助平面',exact:true}).waitFor();await page.getByRole('checkbox',{name:'辅助平面',exact:true}).uncheck();await page.waitForTimeout(150);const hidden=previews().length;await page.getByLabel('原点 X',{exact:true}).fill('.2');await page.waitForTimeout(250);assert.equal(previews().length,hidden);await page.getByRole('checkbox',{name:'辅助平面',exact:true}).check();const slice=await commandReceipt(c=>c.request.command?.kind==='slice'&&c.request.command?.parameters?.origin?.[0]===.2&&c.response?.result?.plane_widget?.visible);assert.equal(slice.response.result.plane_widget.visible,true);await page.getByRole('button',{name:'取消修改',exact:true}).click();
   await page.locator('.vis-tree-label').getByText(baseNode.name,{exact:true}).click();await page.getByRole('button',{name:'Probe 点采样',exact:true}).click();await page.getByRole('button',{name:'隐藏 Probe 预览',exact:true}).click();await page.waitForTimeout(150);const noProbe=previews().length;await page.getByLabel('空间坐标 X',{exact:true}).fill('.5');await page.waitForTimeout(250);assert.equal(previews().length,noProbe);await page.getByRole('button',{name:'取消修改',exact:true}).click();assert.equal((await state()).snapshot.spec.probes.length,0);
   return {sphere:sphere.response.result,plane:plane.response.result,stream:{id:stream.id,points:(await state()).snapshot.datasets[stream.id].points},preview_count:previews().length};
  });
  await step('输出状态GET瞬断后恢复，导出创建只发一次',['X06','X07','X08'],async()=>{
   await fresh('local');await goodOpen();await save();let writes=0,injected=0;
   page.on('request',r=>{if(new URL(r.url()).pathname.endsWith('/exports')&&r.method()==='POST')writes++;});
   const route='**/api/visualizations/*/exports/*?context_id=*';
   await page.route(route,async r=>{if(r.request().method()==='GET'&&injected===0){injected++;intentionalConnections.push(r.request().url());await r.abort('failed');}else await r.continue();});
   await menu('导出结果');const d=page.getByRole('dialog',{name:'导出结果'});await d.getByLabel('输出宽度').fill('320');await d.getByLabel('输出高度').fill('240');await d.getByRole('button',{name:'开始导出'}).click();
   const output=page.getByRole('region',{name:'输出状态'});await output.getByText('png · succeeded',{exact:true}).waitFor({timeout:30000});assert.equal(injected,1);assert.equal(writes,1,'查询恢复不得重复创建输出');assert.equal(await output.getByRole('alert').count(),0);
   const result=await page.request.get(new URL(await output.locator('a[download]').first().getAttribute('href'),base).href);assert.ok(result.ok());const bytes=await result.body();assert.deepEqual([...bytes.subarray(0,8)],[137,80,78,71,13,10,26,10]);fs.writeFileSync(path.join(evidence,'recovered-png.png'),bytes);await page.unroute(route);return {injected_read_failures:injected,export_posts:writes,bytes:bytes.length};
  });
 }finally{
  const request=await browser.newContext();for(const s of allSessions){const r=await request.request.delete(`${base}/api/phys/sessions/${s.sid}?context_id=${s.cid}`);s.deleted_status=r.status();}await request.close();for(const dir of cleanup)fs.rmSync(dir,{recursive:true,force:true});
  // 预期负向故障保留原文，仅按精确URL/状态/错误分类；任何额外异常仍令验收失败。
  const unexpectedHttp=http.filter(value=>!intentionalHttp.some(expected=>value.path===expected.path&&value.status===expected.status&&value.body.includes(expected.body)));
  const unexpectedConnections=failedRequests.filter(value=>!intentionalConnections.includes(value.url));
  if(errors.length||unexpectedHttp.length||unexpectedConnections.length)process.exitCode=1;
  fs.writeFileSync(path.join(evidence,'report.json'),JSON.stringify({target,steps,errors,http,failedRequests,intentionalHttp,intentionalConnections,unexpectedHttp,unexpectedConnections,commands,sessions:allSessions},null,2));await browser.close();
 }
}
main().catch(e=>{console.error(e.stack);process.exitCode=1;});
