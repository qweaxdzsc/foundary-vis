/** LIC往返的方向轴真实回归：读取实际vtk.js相机，核对坐标轴像素而非关闭坐标轴。 */
const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
const {execFileSync}=require('node:child_process');
const {chromium}=require(process.env.AI4E_VIS_PLAYWRIGHT||'playwright');
const target=process.env.AI4E_VIS_TEST_URL,evidence=process.env.AI4E_VIS_EVIDENCE;
/** 仅读取当前测试视口的React引用，诊断真实渲染相机，不替换组件或交互。 */
async function cameras(page){return page.evaluate(()=>{const node=document.querySelector('.vis-render-canvas'),key=Object.keys(node).find(k=>k.startsWith('__reactFiber$'));for(let fiber=node[key];fiber;fiber=fiber.return){for(let hook=fiber.memoizedState;hook&&typeof hook==='object';hook=hook.next){const runtime=hook.memoizedState?.current;if(typeof runtime?.view?.getRenderWindow==='function')return runtime.view.getRenderWindow().getRenderers().map(r=>{const c=r.getActiveCamera();return {layer:r.getLayer(),position:[...c.getPosition()],focal:[...c.getFocalPoint()],up:[...c.getViewUp()],parallel:c.getParallelProjection(),scale:c.getParallelScale(),clipping:[...c.getClippingRange()]};});}}return null;});}
/** 自有会话的全部写入经真实UI，回读API和渲染实例只作断言。 */
async function main(){
 if(!target||!evidence)throw Error('必须提供自有context和证据目录');fs.mkdirSync(evidence,{recursive:true});
 const browser=await chromium.launch({headless:true}),page=await browser.newPage({viewport:{width:1280,height:800}});page.setDefaultTimeout(20000);
 const origin=new URL(target).origin,steps=[],errors=[],http=[];let sid,cid;
 page.on('pageerror',e=>errors.push(e.message));page.on('response',async r=>{if(r.status()>=400)http.push({path:new URL(r.url()).pathname,status:r.status()});if(new URL(r.url()).pathname==='/api/phys/sessions'&&r.request().method()==='POST'&&r.ok()){const s=await r.json();sid=s.session_id;cid=s.context_id;}});
 /** 等待权威状态，避免受控表单或GPU交接尚未完成就截旧画面。 */
 async function state(){const r=await page.request.get(`${origin}/api/phys/sessions/${sid}?context_id=${cid}`);assert.ok(r.ok());return r.json();}
 async function until(predicate){for(let i=0;i<150;i++){const s=await state();if(predicate(s))return s;await page.waitForTimeout(100);}throw Error('等待权威状态超时');}
 async function ready(mode){await page.locator(`[data-testid="viewport-0"][data-mode="${mode}"][data-render-status="ready"]`).waitFor({timeout:60000});await page.waitForTimeout(400);}
 /** 独立科学视口截图，同时测量方向标记区域，不能让纯蓝方块通过。 */
 async function capture(name,check=true){
  const file=path.join(evidence,name+'.png');await page.getByTestId('viewport-0').screenshot({path:file});const actual=await cameras(page);
  const metrics=JSON.parse(execFileSync(path.resolve(__dirname,'../../.venv/bin/python'),['-c',`from PIL import Image
import json,sys,numpy as np
a=np.asarray(Image.open(sys.argv[1]).convert('RGB'));h,w=a.shape[:2];m=a[int(h*.78):int(h*.98),int(w*.015):int(w*.18)].astype(int)
blue=(m[:,:,2]>180)&(m[:,:,0]<80)&(m[:,:,1]<80)
bg=a[int(h*.5),int(w*.5)].astype(int);ink=np.max(np.abs(m-bg),axis=2)>25
print(json.dumps({'blue_pixels':int(blue.sum()),'marker_pixels':int(ink.sum()),'marker_area':int(blue.size),'blue_fraction':float(blue.mean())}))`,file],{encoding:'utf8'}));
  const result={name,cameras:actual,metrics};steps.push(result);console.log(name,JSON.stringify(result));
  if(check){assert.ok(metrics.blue_fraction<.15,'方向轴被巨大蓝块占据');assert.ok(metrics.marker_pixels>10,'坐标轴不应消失');const main=actual.find(c=>c.layer===0),axis=actual.find(c=>c.layer===2);assert.ok(axis,'坐标轴renderer不能被删掉');assert.equal(axis.parallel,true);assert.equal(axis.scale,1.4);assert.ok(axis.position.every(Number.isFinite));const direction=c=>{const v=c.position.map((x,i)=>x-c.focal[i]),length=Math.hypot(...v);return v.map(x=>x/length);};assert.ok(direction(axis).every((x,i)=>Math.abs(x-direction(main)[i])<1e-8),'方向轴必须跟随真实主相机');}return result;
 }
 /** 切换LIC并等真实图像，声明参数与纹理交接使用同一科学对象。 */
 async function lic(){await page.getByLabel('显示模式',{exact:true}).selectOption('surface_lic');await page.getByRole('button',{name:/^应用(?:属性)?$/}).click();await until(s=>s.snapshot.spec.layers.some(l=>l.visible&&l.style?.mode==='surface_lic'));await ready('remote');}
 try{
  await page.goto(target);await page.getByRole('button',{name:'打开工作台',exact:true}).click();await ready('local');
  await page.locator('.vis-file-menu summary').click();await page.getByRole('button',{name:'打开服务器文件',exact:true}).click();const d=page.getByRole('dialog',{name:'打开服务器文件'});await d.locator('.jp-DirListing-itemText').getByText(process.env.AI4E_VIS_CFD_FILE||'cylinder-flow-3d.vtk',{exact:true}).click();await d.getByRole('button',{name:'打开选中文件',exact:true}).click();await d.waitFor({state:'hidden'});await until(s=>s.snapshot.spec.pipeline.length===1);
  await page.getByRole('button',{name:'顶',exact:true}).click();await ready('local');await capture('local-before',false);
  await page.getByLabel('云图物理量',{exact:true}).selectOption('point|Pressure');await lic();await capture('lic-visible',false);
  await page.getByRole('button',{name:'隐藏 基础显示',exact:true}).click();await until(s=>s.snapshot.spec.layers.every(l=>!l.visible));await ready('local');await capture('lic-hidden-local');
  await page.getByRole('button',{name:'显示 基础显示',exact:true}).click();await ready('remote');await page.getByLabel('显示模式',{exact:true}).selectOption('surface');await page.getByRole('button',{name:/^应用(?:属性)?$/}).click();await until(s=>s.snapshot.spec.layers[0].style.mode==='surface');await ready('local');await capture('surface-restored');
  const box=await page.locator('.vis-render-canvas').boundingBox();await page.mouse.move(box.x+box.width*.6,box.y+box.height*.4);await page.mouse.down();for(let i=1;i<=8;i++){await page.mouse.move(box.x+box.width*.6+i*8,box.y+box.height*.4+i*4);await page.waitForTimeout(40);}await page.mouse.up();await page.waitForTimeout(500);await capture('local-rotated');
  await lic();await page.getByRole('button',{name:'隐藏 基础显示',exact:true}).click();await until(s=>s.snapshot.spec.layers.every(l=>!l.visible));await ready('local');await capture('rotated-lic-hidden-local');
  assert.deepEqual(errors,[]);assert.deepEqual(http,[]);
 }catch(error){steps.push({name:'failure',error:error.stack});console.error(error.message);process.exitCode=1;}
 finally{fs.writeFileSync(path.join(evidence,'report.json'),JSON.stringify({steps,errors,http},null,2));if(sid&&cid)await page.request.delete(`${origin}/api/phys/sessions/${sid}?context_id=${cid}`).catch(()=>{});await browser.close();}
}
main().catch(e=>{console.error(e);process.exitCode=1;});
