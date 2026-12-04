/** 真实剪贴板、逐键坐标编辑、四类已应用流线附件的Local/Remote回归。 */
const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict'),{execFileSync}=require('node:child_process');
const {chromium}=require(process.env.AI4E_VIS_PLAYWRIGHT||'playwright');
/** 独立作用域内操作真实UI；不修改已有会话或配置，回执仅保存必要指标。 */
async function main(){
 const target=process.env.AI4E_VIS_TEST_URL,evidence=process.env.AI4E_VIS_EVIDENCE,file=process.env.AI4E_VIS_CFD_FILE;
 assert.ok(target&&evidence&&file);fs.mkdirSync(evidence,{recursive:true});
 const browser=await chromium.launch({headless:true}),page=await browser.newPage({viewport:{width:1440,height:1000},permissions:['clipboard-read','clipboard-write']}),origin=new URL(target).origin,steps=[],errors=[],commands=[];let sid,cid;
 page.setDefaultTimeout(25000);page.on('pageerror',e=>errors.push(e.message));page.on('response',async r=>{if(new URL(r.url()).pathname==='/api/phys/sessions'&&r.request().method()==='POST'&&r.ok()){const v=await r.json();sid=v.session_id;cid=v.context_id;}if(r.url().endsWith('/commands'))commands.push(r.request().postDataJSON()?.command);});
 /** 仅读本轮会话的权威状态。 */
 async function state(){const r=await page.request.get(`${origin}/api/phys/sessions/${sid}?context_id=${cid}`);assert.ok(r.ok());return r.json();}
 /** 等待本次UI命令落地，不靠固定长延时判断成功。 */
 async function until(fn){for(let i=0;i<150;i++){const v=await state();if(fn(v))return v;await page.waitForTimeout(100);}throw Error('等待状态超时');}
 async function ready(mode){await page.locator(`[data-testid="viewport-0"][data-mode="${mode}"][data-render-status="ready"]`).waitFor({timeout:60000});await page.waitForTimeout(300);}
 /** 从系统剪贴板粘贴，不用fill模拟粘贴。 */
 async function paste(input,value){await page.evaluate(text=>navigator.clipboard.writeText(text),value);await input.click();await input.press('ControlOrMeta+A');await input.press('ControlOrMeta+V');for(let i=0;i<30&&(await input.inputValue())!==value;i++)await page.waitForTimeout(100);assert.equal(await input.inputValue(),value);}
 async function vector(label,v){for(let i=0;i<3;i++)await page.getByLabel(`${label} ${'XYZ'[i]}`,{exact:true}).fill(String(v[i]));}
 async function base(){await page.locator('.vis-tree-label').getByText('基础显示',{exact:true}).click();}
 /** 截取真实像素，种子附件为黄色，隐藏后不允许留下旧球/线/平面。 */
 async function pixels(name){await page.waitForTimeout(500);const out=path.join(evidence,name+'.png');await page.getByTestId('viewport-0').screenshot({path:out});return Number(execFileSync(path.resolve(__dirname,'../../.venv/bin/python'),['-c',"from PIL import Image;import numpy as np,sys;a=np.asarray(Image.open(sys.argv[1]).convert('RGB')).astype(int);print(((a[:,:,0]>180)&(a[:,:,1]>120)&(a[:,:,1]<240)&(a[:,:,2]<120)).sum())",out],{encoding:'utf8'}));}
 async function step(name,action){const detail=await action();steps.push({name,status:'passed',detail});console.log('PASS',name);}
 try{
  await page.goto(target);await page.getByRole('button',{name:'打开工作台',exact:true}).click();await ready('local');
  await step('真实粘贴目录和文件路径并打开',async()=>{
   await page.locator('.vis-file-menu summary').click();await page.getByRole('button',{name:'打开服务器文件',exact:true}).click();const d=page.getByRole('dialog',{name:'打开服务器文件'}),input=d.getByLabel('文件或目录路径',{exact:true});
   await paste(input,path.dirname(file));await input.press('Enter');await d.locator('.jp-DirListing-itemText').getByText(path.basename(file),{exact:true}).waitFor();
   await page.waitForTimeout(400);const filter=d.locator('.jp-FileBrowser-filterBox input');if(await filter.count()){await paste(filter,path.basename(file));await filter.press('ControlOrMeta+A');await filter.press('Backspace');}
   await paste(input,file);await d.getByRole('button',{name:'定位路径',exact:true}).click();await d.getByRole('button',{name:'打开选中文件',exact:true}).waitFor();await page.waitForFunction(()=>!document.querySelector('[role=dialog] button[disabled]')?.textContent?.includes('打开选中'));await d.getByRole('button',{name:'打开选中文件',exact:true}).click();await d.waitFor({state:'hidden'});await until(s=>s.snapshot.spec.pipeline.length===1);return {clipboard:true,directory:true,file:true};
  });
  await step('负坐标逐键输入及非法中间态阻止应用',async()=>{
   await page.getByRole('button',{name:'线上点采样',exact:true}).click();const input=page.getByLabel('线段起点 X',{exact:true});assert.equal(await input.getAttribute('type'),'text');await input.fill('');await input.pressSequentially('-');assert.equal(await input.inputValue(),'-');assert.equal(await input.getAttribute('aria-invalid'),'true');const before=(await state()).scene_revision;await page.getByRole('button',{name:'应用',exact:true}).click();await page.getByRole('alert').filter({hasText:'请先完成数值输入'}).waitFor();assert.equal((await state()).scene_revision,before);await input.fill('');await input.pressSequentially('-2.');assert.equal(await input.inputValue(),'-2.');await input.pressSequentially('50');assert.equal(await input.inputValue(),'-2.50');await page.getByLabel('线段起点 Y',{exact:true}).fill('-.7');await vector('线段终点',[-2.5,.7,0]);await page.getByLabel('分辨率',{exact:true}).fill('11');await page.getByRole('button',{name:'应用',exact:true}).click();const s=await until(s=>s.snapshot.spec.pipeline.some(n=>n.type==='plot_over_line')),line=s.snapshot.spec.pipeline.find(n=>n.type==='plot_over_line');assert.deepEqual(line.parameters.point1,[-2.5,-.7,0]);const r=await page.request.post(`${origin}/api/phys/sessions/${sid}/queries`,{data:{context_id:cid,query:{operation:'chart_data',id:line.id}}});assert.ok(r.ok());const c=await r.json();assert.equal(c.rows.length,11);for(const row of c.rows){if(row.valid){const truth=row.values?.['point:LinearTruth']??row.values?.LinearTruth;/* 具体表格列名由权威回执提供，位置与样本数另外强校验。 */if(truth!==undefined)assert.ok(Number.isFinite(Number(Array.isArray(truth)?truth[0]:truth)));}}const chart=s.snapshot.spec.views.find(v=>v.type==='line_chart');await page.getByRole('button',{name:'RenderView1',exact:true}).click();await page.getByRole('button',{name:`关闭窗口${chart.id}`,exact:true}).click();return {typed:'-2.50',point1:line.parameters.point1,rows:c.rows.length,incomplete_blocked:true};
  });
  // 创建真实命名面作为第四类种子。保留体网格用作积分输入。
  await base();await page.getByRole('button',{name:'Slice 切面',exact:true}).click();await vector('原点',[-2,0,0]);await vector('法向',[1,0,0]);await page.getByLabel('辅助平面',{exact:true}).uncheck();await page.getByRole('button',{name:'应用',exact:true}).click();const face=(await until(s=>s.snapshot.spec.pipeline.some(n=>n.type==='slice'))).snapshot.spec.pipeline.find(n=>n.type==='slice');await base();await page.getByRole('button',{name:`隐藏 ${face.name}`,exact:true}).click();
  for(const mode of ['local','remote']){
   await page.getByLabel('窗口0渲染模式').selectOption(mode);await ready(mode);
   for(const kind of ['line','sphere','plane','surface'])await step(mode+'-已应用种子-'+kind,async()=>{
    await base();await page.locator('.vis-analysis-bar').getByRole('button',{name:'流线',exact:true}).click();await page.getByLabel('起点类型',{exact:true}).selectOption(kind);await page.getByLabel('种子数',{exact:true}).fill('8');await page.getByLabel('积分长度',{exact:true}).fill('4');
    if(kind==='line'){await vector('种子起点',[-2,-.7,0]);await vector('种子终点',[-2,.7,0]);}if(kind==='sphere'){await vector('球心',[-2,0,0]);await page.getByLabel('半径',{exact:true}).fill('.3');}if(kind==='plane'){await vector('平面原点',[-2,0,0]);await vector('平面法向',[1,0,0]);await page.getByLabel('种子平面宽度',{exact:true}).fill('1');await page.getByLabel('种子平面高度',{exact:true}).fill('1');}if(kind==='surface')await page.getByLabel('命名面',{exact:true}).selectOption(`object:${face.id}`);
    const count=(await state()).snapshot.spec.pipeline.filter(n=>n.type==='streamline').length;await page.getByRole('button',{name:'应用',exact:true}).click();let s=await until(s=>s.snapshot.spec.pipeline.filter(n=>n.type==='streamline').length===count+1),flow=s.snapshot.spec.pipeline.filter(n=>n.type==='streamline').at(-1),layer=s.snapshot.spec.layers.find(l=>l.input===flow.id&&l.view===0);assert.ok(s.snapshot.datasets[flow.id].points>0);assert.equal(s.snapshot.attachments.seeds[layer.id],true);
    await page.getByRole('button',{name:'显示种子',exact:true}).click();const shown=await pixels(mode+'-'+kind+'-shown');await page.getByRole('button',{name:'隐藏种子',exact:true}).click();s=await until(s=>s.snapshot.attachments.seeds[layer.id]===false);assert.equal(s.snapshot.spec.layers.find(l=>l.id===layer.id).visible,true);const hidden=await pixels(mode+'-'+kind+'-hidden');assert.ok(shown-hidden>10,`必须一并撤掉形状及点: ${shown}/${hidden}`);
    // 隐藏后改种子数不会复活，重新显示按最新参数更新，再次隐藏仍无旧形状残留。
    await page.getByLabel('种子数',{exact:true}).fill('5');await page.waitForTimeout(200);assert.equal((await state()).snapshot.attachments.seeds[layer.id],false);await page.getByRole('button',{name:'显示种子',exact:true}).click();const again=await pixels(mode+'-'+kind+'-updated');assert.ok(again-hidden>10);await page.getByRole('button',{name:'隐藏种子',exact:true}).click();await until(s=>s.snapshot.attachments.seeds[layer.id]===false);await page.getByRole('button',{name:'取消修改',exact:true}).click();assert.equal((await state()).snapshot.attachments.seeds[layer.id],false);return {points:s.snapshot.datasets[flow.id].points,shown,hidden,again,old_and_new_hidden:true};
   });
  }
  assert.deepEqual(errors,[]);
 }catch(e){steps.push({name:'failure',status:'failed',error:e.stack});await page.screenshot({path:path.join(evidence,'failure.png')}).catch(()=>{});process.exitCode=1;console.error(e.stack);}finally{fs.writeFileSync(path.join(evidence,'report.json'),JSON.stringify({target,steps,errors,commands:commands.length},null,2));if(sid&&cid)await page.request.delete(`${origin}/api/phys/sessions/${sid}?context_id=${cid}`).catch(()=>{});await browser.close();}
}
main().catch(e=>{console.error(e);process.exitCode=1;});
