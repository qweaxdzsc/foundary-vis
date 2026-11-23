/** 显式隔离 VIS 的真实浏览器验收；依赖外部已准备的 Playwright，不创建前端工程。 */
const fs = require('node:fs');
const path = require('node:path');
const assert = require('node:assert/strict');
const {randomUUID} = require('node:crypto');
const {chromium} = require(process.env.AI4E_VIS_PLAYWRIGHT || 'playwright');
const target = process.env.AI4E_VIS_TEST_URL;
const evidence = process.env.AI4E_VIS_EVIDENCE;
if (!target || !evidence) throw new Error('必须显式指定隔离目标 AI4E_VIS_TEST_URL 和证据目录 AI4E_VIS_EVIDENCE');
const sample = path.resolve(__dirname,'../../src/ai4e_viz/resources/examples/turbine_blade_mesh.vtu');

/** 从实际界面导入、保存、重开、输出并录制；失败保存截图，始终关闭本次浏览器。 */
async function main() {
  fs.mkdirSync(evidence,{recursive:true});
  const browser = await chromium.launch({headless:true});
  const page = await browser.newPage({viewport:{width:1500,height:1050}});
  page.setDefaultTimeout(20000);
  const errors=[], steps=[], identities=[], requests=[];
  let session, context;
  page.on('request',request=>requests.push({method:request.method(),path:new URL(request.url()).pathname}));
  page.on('pageerror',error=>errors.push(error.message));
  page.on('response',async response=>{
    if (!response.url().endsWith('/api/phys/sessions')) return;
    try {const value=await response.json();session=value.session_id;context=value.context_id;identities.push({session,context});} catch {}
  });
  /** 只记录操作结果，不保存会话连接secret。 */
  function passed(name,value={}) { steps.push({name,...value}); console.log('PASS',name,JSON.stringify(value)); }
  try {
    await page.goto(target);
    if(process.env.AI4E_VIS_TEST_RENDERER==='remote') await page.getByLabel('渲染方式').selectOption('remote');
    await page.getByRole('button',{name:'新建工作区',exact:true}).click();
    const f=page.frameLocator('#view');
    await f.getByText('三维物理场可视化',{exact:true}).waitFor({timeout:90000});
    const origin=new URL(target).origin;
    const initial=await (await page.request.post(`${origin}/api/phys/sessions/${session}/commands`,{data:{context_id:context,command:{operation:'snapshot'}}})).json();
    assert.deepEqual(initial.spec.sources,[]);assert.deepEqual(initial.spec.pipeline,[]);
    await f.getByText('工作区为空，请从「文件」打开结果或导入案例。',{exact:true}).waitFor();
    await page.screenshot({path:path.join(evidence,'empty.png')});
    passed('新工作区默认无来源、无对象、无案例');
    const modal=f.locator('.v-dialog--active');
    /** 菜单操作由真实用户路径触发，不注入界面事件或服务状态。 */
    async function menu(name,item) {await f.getByRole('button',{name,exact:true}).click();await f.getByText(item,{exact:true}).click();}
    /** 等待弹窗关闭动画再进行下一个实际操作。 */
    async function closed() {await modal.waitFor({state:'hidden',timeout:30000});}
    // 仅从界面浏览部署者已配置的目录，不能通过API注入待测试文件。
    if(process.env.AI4E_VIS_TEST_SERVER_FILE) {
      await menu('文件','打开服务器文件');
      const beforeUploads=requests.filter(value=>value.method==='POST' && value.path==='/api/artifacts').length;
      const parts=process.env.AI4E_VIS_TEST_SERVER_FILE.split('/');
      const files=modal.locator('.jp-FileBrowser');
      await files.waitFor();
      const item=name=>files.locator('.jp-DirListing-itemText').filter({hasText:new RegExp(`^${name.replace(/[.*+?^${}()|[\]\\]/g,'\\$&')}$`)});
      for(const part of parts.slice(0,-1)) await item(part).dblclick();
      const file=item(parts.at(-1));await file.waitFor();
      // 真实官方组件的面包屑、刷新、过滤、排序及键盘选择。
      await files.getByRole('button',{name:'刷新目录',exact:true}).click();await file.waitFor();
      if(parts.length>1) {
        await files.getByRole('button',{name:'回到授权目录',exact:true}).click();
        await item(parts[0]).waitFor();
        for(const part of parts.slice(0,-1))await item(part).dblclick();
      }
      const filter=files.getByPlaceholder('Filter files by name');
      await filter.fill('不匹配文件名');await file.waitFor({state:'hidden'});
      await filter.fill(parts.at(-1));await file.waitFor();
      await filter.fill('');
      await files.locator('.jp-DirListing-headerItemText').filter({hasText:'Name'}).first().click();
      await file.click();await page.keyboard.press('Enter');
      await page.waitForFunction(({field,expected})=>field.value===expected,{field:await f.getByLabel('已选文件',{exact:true}).elementHandle(),expected:process.env.AI4E_VIS_TEST_SERVER_FILE});
      assert.equal(await files.locator('input[type=file]').count(),0);
      await page.screenshot({path:path.join(evidence,'file-browser.png')});
      await modal.getByRole('button',{name:'确认',exact:true}).click();await closed();
      await f.getByText('服务器文件已打开',{exact:true}).waitFor();
      const loaded=await (await page.request.post(`${origin}/api/phys/sessions/${session}/commands`,{data:{context_id:context,command:{operation:'snapshot'}}})).json();
      assert.equal(loaded.spec.sources.length,1);assert.equal(loaded.spec.sources[0].name,parts.at(-1));
      assert.ok(loaded.spec.sources[0].ref.asset_id.startsWith('file-'));
      assert.equal(requests.filter(value=>value.method==='POST' && value.path==='/api/artifacts').length,beforeUploads);
      await page.screenshot({path:path.join(evidence,'server-file.png')});
      passed('JupyterLab导航/过滤/排序/键盘与原位打开',{name:parts.at(-1),sources:1});
    }
    await menu('文件','导入案例');
    await f.getByLabel('选择资源或配置',{exact:true}).click();
    await f.getByText('涡轮叶片',{exact:true}).click();
    await modal.getByRole('button',{name:'确认',exact:true}).click();await closed();
    await f.getByText('案例已导入',{exact:true}).waitFor();
    await f.getByText(/30720 点 · 60800 单元/).waitFor();
    const withExample=await (await page.request.post(`${origin}/api/phys/sessions/${session}/commands`,{data:{context_id:context,command:{operation:'snapshot'}}})).json();
    const sourceCount=withExample.spec.sources.length;
    assert.ok(withExample.spec.sources.some(value=>value.name==='涡轮叶片'));
    passed('明确选择后才导入真实叶片案例');
    await menu('文件','应用外部配置');
    await f.getByLabel('场景配置 JSON',{exact:true}).fill('{broken');
    await modal.getByRole('button',{name:'确认',exact:true}).click();
    await modal.getByText(/Expecting property/).waitFor();
    await modal.getByRole('button',{name:'取消',exact:true}).click();await closed();
    await f.getByText(/30720 点 · 60800 单元/).waitFor();passed('非法配置保留原画面');
    await menu('文件','上传文件并打开');
    // 每次使用唯一中文名和内容，避免持久化入口已有同名资源造成选择歧义。
    const uploadName=`中文叶片-${randomUUID()}.vtu`;
    const chooser=page.waitForEvent('filechooser');await f.getByRole('button',{name:'选择电脑文件并打开',exact:true}).click();
    await (await chooser).setFiles({name:uploadName,mimeType:'application/octet-stream',buffer:Buffer.concat([fs.readFileSync(sample),Buffer.from(`\n<!-- VIS acceptance ${randomUUID()} -->\n`)])});
    await closed();
    await f.getByText('上传文件已打开',{exact:true}).waitFor();passed('独立上传菜单选择中文文件并直接打开');
    const name=`Trame验收-${Date.now()}`;
    await menu('文件','保存配置');await f.getByLabel('配置名称',{exact:true}).fill(name);
    await modal.getByRole('button',{name:'确认',exact:true}).click();await closed();
    await f.getByText(`已保存 ${name} · r1`,{exact:true}).waitFor();passed('保存修订');
    // 使用实际 API 回读身份与来源；界面动作仍全部通过 Trame 执行。
    const list=await (await page.request.get(`${origin}/api/visualizations?context_id=${encodeURIComponent(context)}`)).json();
    const asset=list.items.find(value=>value.name===name);assert.ok(asset);
    const saved=await (await page.request.get(`${origin}/api/visualizations/${asset.visualization_id}?context_id=${encodeURIComponent(context)}`)).json();
    assert.equal(saved.spec.sources.length,sourceCount+1);
    await menu('文件','打开已保存配置');await f.getByLabel('选择资源或配置',{exact:true}).click();
    await f.getByText(`${name} · r1`,{exact:true}).click();
    await modal.getByRole('button',{name:'确认',exact:true}).click();await closed();
    await f.getByText(`已打开 ${name} · r1`,{exact:true}).waitFor();passed('重开同一保存修订',{visualization_id:asset.visualization_id,revision:asset.revision,sources:saved.spec.sources.length});
    await menu('导出','图片 / 数据');
    await modal.getByText('透明背景',{exact:true}).click();
    await modal.getByRole('button',{name:'确认',exact:true}).click();await closed();
    const link=f.locator('.phys-file-status a').first();await link.waitFor({timeout:90000});
    const download=await page.request.get(new URL(await link.getAttribute('href'),target).href);
    const bytes=await download.body();assert.equal(download.status(),200);assert.equal(bytes.subarray(0,8).toString('hex'),'89504e470d0a1a0a');
    assert.equal(bytes.readUInt32BE(16),1280);assert.equal(bytes.readUInt32BE(20),720);
    fs.writeFileSync(path.join(evidence,'export.png'),bytes);passed('透明 PNG 下载读回',{bytes:bytes.length,width:1280,height:720});
    await page.screenshot({path:path.join(evidence,'workspace.png')});
    await menu('导出','录制实际操作');
    await f.getByRole('button',{name:'停止录制',exact:true}).waitFor({timeout:30000});
    await f.getByRole('button',{name:'右',exact:true}).click();
    await f.getByRole('button',{name:'停止录制',exact:true}).click();
    await f.getByText('录制已保存',{exact:true}).waitFor({timeout:30000});
    const video=f.locator('.phys-file-status a').filter({hasText:/recording\.webm/}).first();await video.waitFor();
    const recording=await page.request.get(new URL(await video.getAttribute('href'),target).href), content=await recording.body();
    assert.equal(recording.status(),200);assert.ok(content.length>100);assert.equal(content.subarray(0,4).toString('hex'),'1a45dfa3');
    fs.writeFileSync(path.join(evidence,'recording.webm'),content);passed('实际视口录制上传及下载',{bytes:content.length});
    assert.deepEqual(errors,[]);passed('无浏览器脚本异常');
  } catch (error) {
    await page.screenshot({path:path.join(evidence,'failure.png')}).catch(()=>{});
    throw error;
  } finally {
    fs.writeFileSync(path.join(evidence,'browser.json'),JSON.stringify({time:new Date().toISOString(),target,renderer:process.env.AI4E_VIS_TEST_RENDERER||'local',identities,steps,errors},null,2));
    if (session && context) await page.request.delete(new URL(`/api/phys/sessions/${session}?context_id=${encodeURIComponent(context)}`,target).href).catch(()=>{});
    await browser.close();
  }
}
main().catch(error=>{console.error(error);process.exitCode=1;});
