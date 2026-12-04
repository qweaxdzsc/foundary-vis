/** 已知0/1双面场的Local、Remote及固定PNG颜色对照，不以非空像素代替科学颜色正确。 */
const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
const {execFileSync}=require('node:child_process');
const {chromium}=require(process.env.AI4E_VIS_PLAYWRIGHT||'playwright');
const target=process.env.AI4E_VIS_TEST_URL,evidence=process.env.AI4E_VIS_EVIDENCE;
/** 实际读回像素；中央区域排除工具栏与色标，要求两块物理面各有大量预期色。 */
function colors(file,tolerance){return JSON.parse(execFileSync(path.resolve(__dirname,'../../.venv/bin/python'),['-c',`from PIL import Image
import json,sys
im=Image.open(sys.argv[1]).convert('RGB');w,h=im.size
im=im.crop((int(w*.15),int(h*.15),int(w*.85),int(h*.85)))
t=int(sys.argv[2]);expected=[(68,1,84),(253,231,37)]
counts=[sum(n for n,p in im.getcolors(im.width*im.height) if max(abs(p[i]-rgb[i]) for i in range(3))<=t) for rgb in expected]
assert min(counts)>500,counts
print(json.dumps({'expected_rgb':expected,'pixel_counts':counts,'tolerance':t}))`,file,String(tolerance)],{encoding:'utf8'}));}
/** 只在独立验收context创建自己的会话，动作全部经过React，API用于事实回读。 */
async function main(){
 fs.mkdirSync(evidence,{recursive:true});const browser=await chromium.launch({headless:true}),steps=[];let page,sid,cid;
 const base=new URL(target).origin;
 try{for(const mode of ['local','remote']){
  page=await browser.newPage({viewport:{width:1500,height:1000}});page.setDefaultTimeout(25000);
  page.on('response',async r=>{if(new URL(r.url()).pathname==='/api/phys/sessions'&&r.request().method()==='POST'&&r.ok()){const s=await r.json();sid=s.session_id;cid=s.context_id;}});
  await page.goto(target);await page.getByLabel('渲染模式',{exact:true}).selectOption(mode);await page.getByRole('button',{name:'打开工作台',exact:true}).click();
  await page.locator(`[data-testid="viewport-0"][data-render-status="ready"]`).waitFor({timeout:90000});
  await page.locator('.vis-file-menu summary').click();await page.getByRole('button',{name:'打开服务器文件',exact:true}).click();
  const d=page.getByRole('dialog',{name:'打开服务器文件'});await d.locator('.jp-DirListing-itemText').getByText('颜色真值.vtp',{exact:true}).click();await d.getByRole('button',{name:'打开选中文件'}).click();await d.waitFor({state:'hidden'});
  await page.getByLabel('云图物理量',{exact:true}).selectOption('point|Known');await page.getByLabel('光照',{exact:true}).uncheck();await page.getByRole('button',{name:/^应用(?:属性)?$/}).click();
  await page.getByRole('button',{name:'顶',exact:true}).click();await page.getByRole('button',{name:'适窗',exact:true}).click();
  const file=path.join(evidence,`${mode}.png`);let check;
  // 实际渲染到达后逐次读像素；任一次失败不能当作成功，超时保留最终截图。
  for(let i=0;i<50;i++){await page.waitForTimeout(200);await page.getByTestId('viewport-0').screenshot({path:file});try{check=colors(file,mode==='remote'?8:2);break;}catch(error){if(i===49)throw error;}}
  const state=await (await page.request.get(`${base}/api/phys/sessions/${sid}?context_id=${cid}`)).json();assert.equal(state.snapshot.spec.layers[0].field.name,'Known');assert.equal(state.snapshot.spec.layers[0].style.lighting,false);
  await page.locator('.vis-file-menu summary').click();await page.getByRole('button',{name:'保存配置',exact:true}).click();const save=page.getByRole('dialog',{name:'保存配置'});await save.getByLabel('配置名称').fill(`颜色真值-${mode}-${Date.now()}`);await save.getByRole('button',{name:'保存新配置',exact:true}).click();await save.waitFor({state:'hidden'});
  await page.locator('.vis-file-menu summary').click();await page.getByRole('button',{name:'导出结果',exact:true}).click();const exp=page.getByRole('dialog',{name:'导出结果'});await exp.getByRole('button',{name:'开始导出'}).click();await exp.waitFor({state:'hidden'});const region=page.getByRole('region',{name:'输出状态'});await region.getByText('png · succeeded',{exact:true}).waitFor({timeout:90000});const link=region.locator('a[download]').first(),r=await page.request.get(new URL(await link.getAttribute('href'),base).href);assert.ok(r.ok());const png=path.join(evidence,`${mode}-fixed.png`);fs.writeFileSync(png,await r.body());const fixed=colors(png,2);
  steps.push({name:`${mode}云图真值与固定PNG一致`,feature_ids:['D02','D03','X02'],status:'passed',detail:{screen:check,fixed_png:fixed,points:8,known_values:[0,1],field:'Known'}});console.log('PASS',steps.at(-1).name);
  await page.close();const request=await browser.newContext();await request.request.delete(`${base}/api/phys/sessions/${sid}?context_id=${cid}`);await request.close();page=null;sid=null;
 }}catch(error){steps.push({name:'云图颜色真值',status:'failed',error:error.stack});console.error(error.stack);process.exitCode=1;}
 finally{if(page){if(sid&&cid)await page.request.delete(`${base}/api/phys/sessions/${sid}?context_id=${cid}`).catch(()=>{});await page.close();}fs.writeFileSync(path.join(evidence,'report.json'),JSON.stringify({steps,note:'真实已知场双面颜色；不代替所有字段、Slice或所有平台的组合'},null,2));await browser.close();}
}
main().catch(error=>{console.error(error.stack);process.exitCode=1;});
