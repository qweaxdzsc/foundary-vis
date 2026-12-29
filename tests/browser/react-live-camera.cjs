/** 按住鼠标期间逐次检查相机和目标像素，覆盖双模式四组合；不以mouseup后的最终一致代替实时联动。 */
const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict'),{execFileSync}=require('node:child_process');
const {chromium}=require(process.env.AI4E_VIS_PLAYWRIGHT||'playwright');
/** 只操作隔离会话，保留精简指标和少量截图。 */
async function main(){
 const target=process.env.AI4E_VIS_TEST_URL,out=process.env.AI4E_VIS_EVIDENCE,file=process.env.AI4E_VIS_CFD_FILE;assert.ok(target&&out&&file);fs.mkdirSync(out,{recursive:true});const browser=await chromium.launch({headless:true}),page=await browser.newPage({viewport:{width:1600,height:1000}}),origin=new URL(target).origin,steps=[],errors=[],http=[];let sid,cid;
 page.setDefaultTimeout(20000);page.on('pageerror',e=>errors.push(e.message));page.on('response',async r=>{if(r.url().endsWith('/api/phys/sessions')&&r.request().method()==='POST'&&r.ok()){const v=await r.json();sid=v.session_id;cid=v.context_id;}if(r.status()>=400)http.push({path:new URL(r.url()).pathname,status:r.status()});});
 async function state(){const r=await page.request.get(`${origin}/api/phys/sessions/${sid}?context_id=${cid}`);assert.ok(r.ok());return r.json();}
 async function ready(){for(const id of [0,1])await page.locator(`[data-testid="viewport-${id}"][data-render-status="ready"]`).waitFor({timeout:60000});await page.waitForTimeout(350);}
 async function until(fn){for(let i=0;i<150;i++){const s=await state();if(fn(s))return s;await page.waitForTimeout(100);}throw Error('权威状态未达到预期');}
 async function shot(id,name){const filename=path.join(out,name+'.png');await page.getByTestId(`viewport-${id}`).screenshot({path:filename});return filename;}
 /** 比较目标窗口的真实像素，去除状态边框，不依赖ready或单纯数字。 */
 function difference(a,b){return Number(execFileSync(path.resolve(__dirname,'../../.venv/bin/python'),['-c',"from PIL import Image;import numpy as np,sys;a=np.asarray(Image.open(sys.argv[1]).convert('RGB')).astype(int)[35:-10,10:-10];b=np.asarray(Image.open(sys.argv[2]).convert('RGB')).astype(int)[35:-10,10:-10];print((np.max(abs(a-b),axis=2)>12).sum())",a,b],{encoding:'utf8'}));}
 async function step(name,action){const detail=await action();steps.push({name,status:'passed',detail});console.log('PASS',name);}
 /** 拖动仍按住时要求两个不同的中间姿态及目标实际画面，松手后再检查不回弹。 */
 async function gesture(tool,source,label){
  await page.getByRole('button',{name:tool,exact:true}).click();await page.waitForTimeout(100);const targetView=1-source,before=await state(),initial=before.snapshot.spec.views[source].camera,box=await page.locator(`[data-testid="viewport-${source}"] .vis-render-canvas`).boundingBox(),x=box.x+box.width*.56,y=box.y+box.height*.43;
  await page.mouse.move(x,y);await page.mouse.down();await page.waitForTimeout(300);const beforeImage=await shot(targetView,label+'-before'),changes=[];
  try{for(let i=1;i<=3;i++){
   await page.mouse.move(x+i*22,y+i*14,{steps:3});await page.waitForTimeout(140);const s=await state(),views=s.snapshot.spec.views,camera=views[source].camera;assert.deepEqual(views[targetView].camera,camera,'按住鼠标期间两窗完整相机必须已一致');assert.notDeepEqual(camera,initial,'按住鼠标期间姿态必须已改变');changes.push(JSON.stringify(camera));assert.equal(s.scene_revision,before.scene_revision,'相机不能增加科学修订');
  }
  assert.ok(new Set(changes).size>=2,'应有连续中间帧，不能等停止才更新');await page.waitForTimeout(100);const during=await shot(targetView,label+'-during'),changed=difference(beforeImage,during);assert.ok(changed>100,'鼠标仍按住时目标必须实际重绘');return {intermediate_poses:new Set(changes).size,changed_pixels:changed,held_mouse:true,source};
  }finally{await page.mouse.up();await page.waitForTimeout(350);const s=await state();assert.deepEqual(s.snapshot.spec.views[0].camera,s.snapshot.spec.views[1].camera);}
 }
 try{
  await page.goto(target);await page.getByRole('button',{name:'打开工作台',exact:true}).click();await page.locator('[data-testid="viewport-0"][data-render-status="ready"]').waitFor({timeout:60000});await page.locator('.vis-file-menu summary').click();await page.getByRole('button',{name:'打开服务器文件',exact:true}).click();const d=page.getByRole('dialog',{name:'打开服务器文件'});await d.getByLabel('文件或目录路径',{exact:true}).fill(file);await d.getByRole('button',{name:'定位路径',exact:true}).click();await d.getByRole('button',{name:'打开选中文件',exact:true}).click();await d.waitFor({state:'hidden'});await until(s=>s.snapshot.spec.pipeline.length===1);
  await page.getByRole('button',{name:'左右分割',exact:true}).click();await ready();await page.getByLabel('相机联动',{exact:true}).click();await until(s=>s.snapshot.spec.link_groups.length===1);await ready();
  for(const [left,right] of [['local','local'],['local','remote'],['remote','local'],['remote','remote']]){
   await page.getByLabel('窗口0渲染模式').selectOption(left);await page.getByLabel('窗口1渲染模式').selectOption(right);await ready();
   await page.getByRole('button',{name:'轴测',exact:true}).click();await page.waitForTimeout(250);
   for(const tool of ['旋转','平移','缩放'])await step(`${left}-${right}-${tool}`,()=>gesture(tool,0,`${left}-${right}-${tool}`));
   await step(`${left}-${right}-反向旋转`,()=>gesture('旋转',1,`${left}-${right}-reverse`));
  }
  await step('关闭联动后独立相机',async()=>{await page.getByLabel('相机联动',{exact:true}).click();await until(s=>s.snapshot.spec.link_groups.length===0);const before=await state(),right=before.snapshot.spec.views[1].camera;await page.getByRole('button',{name:'旋转',exact:true}).click();const b=await page.locator('[data-testid="viewport-0"] .vis-render-canvas').boundingBox();await page.mouse.move(b.x+b.width*.5,b.y+b.height*.5);await page.mouse.down();await page.mouse.move(b.x+b.width*.65,b.y+b.height*.65,{steps:10});await page.mouse.up();await until(s=>JSON.stringify(s.snapshot.spec.views[0].camera)!==JSON.stringify(before.snapshot.spec.views[0].camera));assert.deepEqual((await state()).snapshot.spec.views[1].camera,right);return {independent:true};});
  assert.deepEqual(errors,[]);assert.deepEqual(http,[]);
 }catch(error){steps.push({name:'failure',status:'failed',error:error.stack});await page.screenshot({path:path.join(out,'failure.png')}).catch(()=>{});console.error(error.stack);process.exitCode=1;}finally{await page.mouse.up().catch(()=>{});fs.writeFileSync(path.join(out,'report.json'),JSON.stringify({target:target.split('?')[0],steps,errors,http},null,2));if(sid&&cid)await page.request.delete(`${origin}/api/phys/sessions/${sid}?context_id=${cid}`).catch(()=>{});await browser.close();}
}
main().catch(e=>{console.error(e.stack);process.exitCode=1;});
