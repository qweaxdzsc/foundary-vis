/** 原版工作台布局回归：左侧双面板、图标工具带与连续大画布，业务操作仍走统一接口。 */
const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
const {chromium}=require(process.env.AI4E_VIS_PLAYWRIGHT||'playwright');
const {assertViewport}=require('./evidence.cjs');
const target=process.env.AI4E_VIS_TEST_URL,evidence=process.env.AI4E_VIS_EVIDENCE;
if(!target||!evidence)throw Error('必须指定隔离候选和独立证据目录');
/** 测试只创建自己的临时场景；不修改正式8091或已保存配置。 */
async function main(){
 fs.mkdirSync(evidence,{recursive:true});const browser=await chromium.launch({headless:true});
 const page=await browser.newPage({viewport:{width:1500,height:1000}});page.setDefaultTimeout(25000);
 const base=new URL(target).origin,steps=[],errors=[];let sid,cid;
 page.on('pageerror',e=>errors.push(e.message));
 page.on('response',async r=>{if(r.url().endsWith('/api/phys/sessions')&&r.request().method()==='POST'){const s=await r.json();sid=s.session_id;cid=s.context_id;}});
 /** 每项保留实际几何与截图，不凭CSS声明认定排版通过。 */
 async function step(name,fn){try{const detail=await fn();steps.push({name,status:'passed',detail});console.log('PASS',name);}catch(e){steps.push({name,status:'failed',error:e.message});throw e;}}
 /** 查询只用于核验从界面打开的文件。 */
 async function state(){const r=await page.request.get(`${base}/api/phys/sessions/${sid}?context_id=${cid}`);assert.ok(r.ok());return r.json();}
 /** 原版的资产/属性上下同列，主视口占桌面六成以上。 */
 async function layout(width){
  const tree=await page.locator('.vis-pipeline').boundingBox(),properties=await page.locator('.vis-properties').boundingBox(),view=await page.getByTestId('viewport-0').boundingBox();
  assert.ok(tree&&properties&&view);assert.ok(Math.abs(tree.x-properties.x)<4,'属性与管线应在同一左侧列');
  assert.ok(Math.abs(tree.width-properties.width)<8,'左侧双面板应同宽');assert.ok(properties.y>=tree.y+tree.height-4,'属性应排列在资产面板下方');
  assert.ok(view.x>=tree.x+tree.width,'主画布应在左栏右侧');assert.ok(view.width>=width*.6,'桌面主画布宽度至少六成');
  assert.ok(view.height>=500,'桌面主画布不能被多排文字工具压缩');
  const overflow=await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth);assert.equal(overflow,false,'不能出现页面横向溢出');
  return {tree,properties,view};
 }
 try{
  await page.goto(target);await page.screenshot({path:path.join(evidence,'launcher.png')});
  await page.getByRole('button',{name:'打开工作台',exact:true}).click();await page.locator('[data-testid="viewport-0"][data-render-status="ready"]').waitFor({timeout:90000});
  await step('桌面左侧双面板与空工作台',async()=>{const s=await state();assert.deepEqual(s.snapshot.spec.sources,[]);const result=await layout(1500);await page.screenshot({path:path.join(evidence,'empty-desktop.png')});return result;});
  await step('分隔条键盘调整与文件菜单不被裁切',async()=>{
   const width=page.getByRole('separator',{name:'调整侧栏宽度'}),height=page.getByRole('separator',{name:'调整资产面板高度'});
   const before=await page.locator('.vis-pipeline').boundingBox();await width.focus();await width.press('ArrowRight');const wider=await page.locator('.vis-pipeline').boundingBox();assert.ok(wider.width>before.width);await width.press('ArrowLeft');
   await height.focus();await height.press('ArrowUp');const shorter=await page.locator('.vis-pipeline').boundingBox();assert.ok(shorter.height<before.height);await height.press('ArrowDown');
   await page.locator('.vis-file-menu summary').click();const last=page.getByRole('button',{name:'录制实际视口',exact:true});
   const unobstructed=await last.evaluate(element=>{const r=element.getBoundingClientRect();return element.contains(document.elementFromPoint(r.x+r.width/2,r.y+r.height/2));});
   assert.ok(unobstructed,'文件菜单末项不得被资产面板或属性面板裁切/遮挡');await page.screenshot({path:path.join(evidence,'file-menu.png')});await page.locator('.vis-file-menu summary').click();return {before,wider,shorter};
  });
  await step('具名图标分析工具与服务器文件入口',async()=>{
   const buttons=page.locator('.vis-analysis-bar').getByRole('button');assert.ok(await buttons.count()>=8);
   for(const label of ['矢量图','Slice 切面','Clip 剖切','流线','Isosurface 等值面','Contour 等高线','Probe 点采样','线上点采样']){const b=page.locator('.vis-analysis-bar').getByRole('button',{name:label,exact:true});assert.equal(await b.count(),1);assert.ok(await b.locator('svg').count()>0,`${label}应有图标`);}
   await page.locator('.vis-file-menu summary').click();await page.getByRole('button',{name:'打开服务器文件',exact:true}).click();const d=page.getByRole('dialog',{name:'打开服务器文件'});
   await d.locator('.jp-DirListing-itemText').getByText('解析标量向量.vti',{exact:true}).click();await page.screenshot({path:path.join(evidence,'server-browser.png')});
   await d.getByRole('button',{name:'打开选中文件'}).click();await d.waitFor({state:'hidden'});await page.locator('[data-testid="viewport-0"][data-render-status="ready"]').waitFor({timeout:60000});
   for(let i=0;i<100&&(await state()).snapshot.spec.sources.length!==1;i++)await page.waitForTimeout(100);
   assert.equal((await state()).snapshot.spec.sources.length,1);await page.waitForTimeout(500);
   await assertViewport(page,0,evidence,'model-pixels.png');const result=await layout(1500);await page.screenshot({path:path.join(evidence,'after-desktop.png')});return result;
  });
  await step('纯色与云图属性按需显示',async()=>{
   assert.equal(await page.getByLabel('调色板',{exact:true}).isVisible(),false,'纯色不展示无效调色板');
   await page.getByLabel('云图物理量',{exact:true}).selectOption('point|Temperature');assert.ok(await page.getByLabel('调色板',{exact:true}).isVisible());
   await page.getByRole('button',{name:/^应用(?:属性)?$/}).click();for(let i=0;i<100&&(await state()).snapshot.spec.layers[0]?.field?.name!=='Temperature';i++)await page.waitForTimeout(100);
   assert.equal((await state()).snapshot.spec.layers[0].field.name,'Temperature');await page.waitForTimeout(500);await page.screenshot({path:path.join(evidence,'after-cloud.png')});
  });
  await step('窄桌面无横向溢出且主操作可达',async()=>{
   await page.setViewportSize({width:1100,height:800});await page.waitForTimeout(500);
   assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false);
   for(const label of ['Slice 切面','适窗','左右分割']){const b=page.getByRole('button',{name:label,exact:true});await b.scrollIntoViewIfNeeded();assert.ok(await b.isVisible());const rect=await b.boundingBox();assert.ok(rect.x>=0&&rect.x+rect.width<=1100,`${label}应在页面内`);}
   await page.screenshot({path:path.join(evidence,'after-1100.png')});
  });
  assert.deepEqual(errors,[]);
 }catch(e){console.error(e.stack);await page.screenshot({path:path.join(evidence,'failed.png')}).catch(()=>{});process.exitCode=1;}
 finally{fs.writeFileSync(path.join(evidence,'report.json'),JSON.stringify({target,steps,errors,note:'布局和本机像素验收；不代替全部科学功能与正式部署验收'},null,2));if(sid&&cid)await page.request.delete(`${base}/api/phys/sessions/${sid}?context_id=${cid}`).catch(()=>{});await browser.close();}
}
main().catch(e=>{console.error(e);process.exitCode=1;});
