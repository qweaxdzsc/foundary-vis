/** React工作台的真实用户链验收；通过UI发起动作，API只回读权威结果。 */
const fs=require('node:fs');
const path=require('node:path');
const assert=require('node:assert/strict');
const {assertViewport}=require('./evidence.cjs');
const {chromium}=require(process.env.AI4E_VIS_PLAYWRIGHT||'playwright');
const target=process.env.AI4E_VIS_TEST_URL;
const evidence=process.env.AI4E_VIS_EVIDENCE;
if(!target||!evidence)throw new Error('必须指定独立候选URL和证据目录');
/** 仅在明确的候选实例执行，不写真实用户作业。 */
async function main(){
 fs.mkdirSync(evidence,{recursive:true});
 const browser=await chromium.launch({headless:true});
 const page=await browser.newPage({viewport:{width:1600,height:1100}});
 page.setDefaultTimeout(20000);const steps=[],errors=[],responses=[];let sessionId,contextId;
 page.on('pageerror',e=>errors.push(e.stack || e.message));
 page.on('response',async r=>{if(r.url().endsWith('/api/phys/sessions')&&r.request().method()==='POST'){try{const s=await r.json();sessionId=s.session_id;contextId=s.context_id;}catch{}}if(r.status()>=400)responses.push({path:new URL(r.url()).pathname,status:r.status(),request:r.request().postData(),body:await r.text().catch(()=> '')});});
 const base=new URL(target).origin;
 /** 回读真实业务快照，禁止用于绕过界面创建待验对象。 */
 async function state(){assert.ok(sessionId&&contextId);const r=await page.request.get(`${base}/api/phys/sessions/${sessionId}?context_id=${contextId}`);assert.ok(r.ok(),await r.text());return r.json();}
 /** 等待真实服务状态满足断言，保留计算/网络的异步边界。 */
 async function until(test){let value;for(let i=0;i<100;i++){value=await state();if(await test(value))return value;await page.waitForTimeout(100);}throw new Error('权威状态等待超时');}
 /** 每步实际执行，失败记录并停止依赖链，不把未运行记为成功。 */
 async function step(name,ids,action){try{const detail=await action();steps.push({name,feature_ids:ids,status:'passed',detail});console.log('PASS',name);}catch(e){steps.push({name,feature_ids:ids,status:'failed',error:e.message});throw e;}}
 /** 文件菜单通过可访问UI打开，后续选择和确认仍由用户路径发起。 */
 async function menu(name){const summary=page.locator('.vis-file-menu summary');await summary.click();await page.getByRole('button',{name,exact:true}).click();}
 /** 同一对象的具名参数提交后等待草稿消失。 */
 async function apply(){await page.getByRole('button',{name:'应用',exact:true}).click();await until(s=>s.snapshot.spec.pipeline.length>0);await page.waitForTimeout(150);}
 try{
  await page.goto(target);await page.getByRole('button',{name:'打开工作台',exact:true}).click();await page.getByRole('heading',{name:'对象管线',exact:true}).waitFor({timeout:90000});
  await step('新建空场景与真实local握手',['L01','L04'],async()=>{await page.locator('[data-testid="viewport-0"][data-render-status="ready"]').waitFor({timeout:60000});const s=await state();assert.deepEqual(s.snapshot.spec.sources,[]);assert.deepEqual(s.snapshot.spec.pipeline,[]);return {scene_revision:s.scene_revision};});
  await step('官方目录浏览与原路径打开',['F01','F02','F03','F04'],async()=>{await menu('打开服务器文件');const dialog=page.getByRole('dialog',{name:'打开服务器文件'});const files=dialog.locator('.jp-FileBrowser');await files.waitFor();await dialog.getByText('用户：react-acceptance',{exact:false}).waitFor();const item=files.locator('.jp-DirListing-itemText').filter({hasText:/^解析标量向量.vti$/});await item.click();await dialog.getByRole('button',{name:'打开选中文件'}).click();await dialog.waitFor({state:'hidden'});const s=await until(s=>s.snapshot.spec.sources.length===1);const dataset=Object.values(s.snapshot.datasets).find(d=>d.points===2197);assert.ok(dataset,'2197点真实解析数据应存在');await page.screenshot({path:path.join(evidence,'server-file.png')});return {source_name:s.snapshot.spec.sources[0].name,points:dataset.points};});
  await step('云图独立着色与网格显示',['D02','D06'],async()=>{await page.getByRole('heading',{name:/云图/}).waitFor();const select=page.getByLabel('云图物理量',{exact:true});const options=await select.locator('option').evaluateAll(xs=>xs.map(x=>({value:x.value,text:x.textContent})));const value=options.find(x=>x.text.includes('Temperature'));assert.ok(value);await select.selectOption(value.value);await page.getByRole('button',{name:/^应用(?:属性)?$/}).click();await until(s=>s.snapshot.spec.layers.some(l=>l.field?.name==='Temperature'));await page.getByLabel('快捷显示模式').selectOption('surface_edges');await until(s=>s.snapshot.spec.layers.some(l=>l.style?.mode==='surface_edges'));await page.waitForTimeout(400);await assertViewport(page,0,evidence,'cloud-viewport.png');await page.screenshot({path:path.join(evidence,'cloud-grid.png')});return {field:'Temperature',mode:'surface_edges'};});
  await step('Slice真实计算',['A02','O07','O09'],async()=>{await page.getByRole('button',{name:'Slice 切面',exact:true}).click();await page.getByLabel('原点 X',{exact:true}).fill('0');await page.getByRole('button',{name:'应用',exact:true}).click();const s=await until(s=>s.snapshot.spec.pipeline.some(n=>n.type==='slice'));const node=s.snapshot.spec.pipeline.find(n=>n.type==='slice');assert.ok(s.snapshot.datasets[node.id]?.points>0);return {type:node.type,points:s.snapshot.datasets[node.id].points};});
  await step('两个视口混用及切换',['V02','V03','V10','V11'],async()=>{await page.getByRole('button',{name:'左右分割',exact:true}).click();const s=await until(s=>s.snapshot.spec.views.length===2);const view=s.snapshot.spec.views[1];await page.getByLabel(`窗口${view.id}渲染模式`).selectOption('remote');await page.locator(`[data-testid="viewport-${view.id}"][data-mode="remote"][data-render-status="ready"]`).waitFor({timeout:60000});await page.locator('[data-testid="viewport-0"][data-mode="local"][data-render-status="ready"]').waitFor();await page.waitForTimeout(500);await assertViewport(page,0,evidence,'mixed-local.png');await assertViewport(page,view.id,evidence,'mixed-remote.png');await page.screenshot({path:path.join(evidence,'mixed-local-remote.png')});return {views:s.snapshot.spec.views.map(v=>v.id)};});
  await step('保存固定修订',['F09','X01'],async()=>{await menu('保存配置');const d=page.getByRole('dialog',{name:'保存配置'});await d.getByLabel('配置名称').fill(`React真实验收-${Date.now()}`);await d.getByRole('button',{name:'保存新配置'}).click();await d.waitFor({state:'hidden'});await page.getByText(/已保存 .* · r1/).waitFor();});
 assert.deepEqual(errors,[],'浏览器不得出现未处理异常');assert.deepEqual(responses,[],'正常验收不得出现HTTP失败');
 }catch(e){await page.screenshot({path:path.join(evidence,'failed.png')}).catch(()=>{});console.error(e.stack);process.exitCode=1;}
 finally{fs.writeFileSync(path.join(evidence,'report.json'),JSON.stringify({target,steps,errors,responses,note:'仅列出实际运行步骤；未列项未验收'},null,2));if(sessionId&&contextId)await page.request.delete(`${base}/api/phys/sessions/${sessionId}?context_id=${contextId}`).catch(()=>{});await page.close();await browser.close();}
}
main().catch(e=>{console.error(e);process.exitCode=1;});
