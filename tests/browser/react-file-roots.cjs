/** 真实页面验证默认全盘、环境范围和可信接口覆盖；API仅读回自己创建的会话。 */
const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
const {chromium}=require(process.env.AI4E_VIS_PLAYWRIGHT||'playwright');
const config=JSON.parse(fs.readFileSync(process.env.AI4E_VIS_ROOT_CASES,'utf8'));
const evidence=process.env.AI4E_VIS_EVIDENCE;
/** 每项使用独立会话，正常点击导航和打开，最后释放本轮会话。 */
async function main(){
 fs.mkdirSync(evidence,{recursive:true});const browser=await chromium.launch({headless:true});const steps=[];
 try{for(const item of config){
  const page=await browser.newPage({viewport:{width:1500,height:1000}}),errors=[],http=[];let sid,cid;
  page.setDefaultTimeout(20000);
  page.on('pageerror',e=>errors.push(e.message));
  page.on('response',async response=>{if(response.url().endsWith('/api/phys/sessions')&&response.request().method()==='POST'){const b=await response.json();sid=b.session_id;cid=b.context_id;}if(response.status()>=400)http.push({path:new URL(response.url()).pathname,status:response.status()});});
  try{
   await page.goto(item.url);await page.getByRole('button',{name:'打开工作台',exact:true}).click();
   await page.locator('[data-testid="viewport-0"][data-render-status="ready"]').waitFor({timeout:60000});
   await page.locator('.vis-file-menu summary').click();await page.getByRole('button',{name:'打开服务器文件',exact:true}).click();
   const dialog=page.getByRole('dialog',{name:'打开服务器文件'}),roots=dialog.getByLabel('允许目录');
   if(item.denied){await dialog.getByText('本次用户没有获授权的浏览目录。',{exact:true}).waitFor();assert.equal(await roots.locator('option').count(),0);assert.equal(await dialog.getByRole('button',{name:'打开选中文件',exact:true}).isDisabled(),true);}
   else{
    await roots.locator('option').first().waitFor({state:'attached'});assert.deepEqual(await roots.locator('option').evaluateAll(xs=>xs.map(x=>x.value)),item.rootIds);
    for(const folder of item.folders){await dialog.locator('.jp-DirListing-itemText').getByText(folder,{exact:true}).dblclick();}
    await dialog.locator('.jp-DirListing-itemText').getByText(item.file,{exact:true}).click();
    await page.screenshot({path:path.join(evidence,item.name+'-browser.png')});
    await dialog.getByRole('button',{name:'打开选中文件',exact:true}).click();await dialog.waitFor({state:'hidden'});
    const origin=new URL(item.url).origin;let state;
    for(let i=0;i<100;i++){const r=await page.request.get(`${origin}/api/phys/sessions/${sid}?context_id=${cid}`);assert.ok(r.ok());state=await r.json();if(state.snapshot.spec.sources.some(x=>x.name===item.file))break;await page.waitForTimeout(100);}
    assert.ok(state.snapshot.spec.sources.some(x=>x.name===item.file));
    await page.locator('[data-testid="viewport-0"][data-render-status="ready"]').waitFor();
    await page.screenshot({path:path.join(evidence,item.name+'-opened.png')});
   }
   assert.deepEqual(errors,[]);assert.deepEqual(http,[]);steps.push({name:item.name,status:'passed',rootIds:item.rootIds,opened:item.file||null});console.log('PASS',item.name);
  }catch(error){steps.push({name:item.name,status:'failed',error:error.message,errors,http});await page.screenshot({path:path.join(evidence,item.name+'-failed.png')}).catch(()=>{});throw error;}
  finally{if(sid&&cid)await page.request.delete(`${new URL(item.url).origin}/api/phys/sessions/${sid}?context_id=${cid}`).catch(()=>{});await page.close();}
 }}finally{await browser.close();fs.writeFileSync(path.join(evidence,'report.json'),JSON.stringify({status:steps.length===config.length&&steps.every(x=>x.status==='passed')?'passed':'failed',steps},null,2));}
}
main().catch(error=>{console.error(error.stack);process.exitCode=1;});
