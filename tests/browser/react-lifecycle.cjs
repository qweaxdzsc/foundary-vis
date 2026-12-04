/** 在隔离候选中验证真实授权、会话重开、WebSocket重连与通知关闭；不替换网络响应。 */
const fs = require('node:fs');
const path = require('node:path');
const assert = require('node:assert/strict');
const { chromium } = require(process.env.AI4E_VIS_PLAYWRIGHT || 'playwright');
const { assertViewport } = require('./evidence.cjs');
const target = process.env.AI4E_VIS_TEST_URL;
const evidence = process.env.AI4E_VIS_EVIDENCE;
if (!target || !evidence) throw Error('必须指定隔离候选和证据目录');

/** 每一步留下真实请求、错误和独立结果，不把部分验收标成完整。 */
async function main() {
  fs.mkdirSync(evidence, { recursive: true });
  const browser = await chromium.launch({ headless: true, ...(process.env.AI4E_VIS_BROWSER_EXECUTABLE ? { executablePath: process.env.AI4E_VIS_BROWSER_EXECUTABLE } : {}) });
  const context = await browser.newContext({ viewport: { width: 1800, height: 1200 } });
  // 保留原生WebSocket；只登记真实实例，断线步骤会对真实socket调用close。
  await context.addInitScript(() => {
    const Original = window.WebSocket;
    window.__visTestSockets = [];
    window.WebSocket = class extends Original {
      constructor(...args) { super(...args); window.__visTestSockets.push(this); }
    };
  });
  const base = new URL(target).origin;
  const steps = [], errors = [], http = [], sessions = [], pages = [];
  let cid, sid, saved;
  /** 新页只记录真实响应；不使用route.fulfill、业务替身或私有Python内部对象。 */
  async function newPage() {
    const page = await context.newPage(); pages.push(page); page.setDefaultTimeout(20000);
    page.on('pageerror', error => errors.push(error.stack));
    page.on('response', async response => {
      if (response.url().endsWith('/api/phys/sessions') && response.request().method() === 'POST') {
        const value = await response.json().catch(() => ({}));
        if (value.session_id) sessions.push({ sid: value.session_id, cid: value.context_id });
      }
      if (response.status() >= 400) http.push({ path: new URL(response.url()).pathname, status: response.status(), body: await response.text().catch(() => '') });
    });
    return page;
  }
  /** 等权威快照而不是依赖截图或按钮文字判定业务成功。 */
  async function state(page, identity = sid) {
    const response = await page.request.get(`${base}/api/phys/sessions/${identity}?context_id=${encodeURIComponent(cid)}`);
    assert.ok(response.ok(), await response.text()); return response.json();
  }
  /** 有明确上限的状态回读，超时保留最后证据。 */
  async function until(page, predicate, identity = sid) {
    let value;
    for (let attempt = 0; attempt < 150; attempt++) {
      value = await state(page, identity); if (await predicate(value)) return value;
      await page.waitForTimeout(100);
    }
    fs.writeFileSync(path.join(evidence, 'timeout-state.json'), JSON.stringify(value, null, 2));
    throw Error('权威状态等待超时');
  }
  /** 步骤失败仍执行finally清理本次自己创建的会话。 */
  async function step(name, feature_ids, action) {
    try { const detail = await action(); steps.push({ name, feature_ids, status: 'passed', detail }); console.log('PASS', name); }
    catch (error) { steps.push({ name, feature_ids, status: 'failed', error: error.stack }); throw error; }
  }
  /** 用现有公开菜单打开正式fixture，保持服务器文件原位读取。 */
  async function openFixture(page) {
    await page.locator('.vis-file-menu summary').click();
    await page.getByRole('button', { name: '打开服务器文件', exact: true }).click();
    const dialog = page.getByRole('dialog', { name: '打开服务器文件' });
    await dialog.locator('.jp-DirListing-itemText').getByText('解析标量向量.vti', { exact: true }).click();
    await dialog.getByRole('button', { name: '打开选中文件' }).click();
    await dialog.waitFor({ state: 'hidden' });
  }
  let page;
  try {
    await step('失效context显示真实错误且不请求bootstrap扩权', ['L02'], async () => {
      const invalid = await newPage(), requested = [];
      invalid.on('request', request => requested.push(new URL(request.url()).pathname));
      const url = new URL(target); url.searchParams.set('context', `invalid-lifecycle-${Date.now()}`);
      await invalid.goto(url.href); await invalid.getByRole('alert').waitFor();
      assert.equal(requested.some(value => value.endsWith('/api/bootstrap')), false);
      assert.equal(await invalid.getByRole('button', { name: '打开工作台', exact: true }).isEnabled(), false);
      const message = await invalid.getByRole('alert').innerText(); assert.ok(message.length > 0);
      await invalid.close(); return { requested, message };
    });
    page = await newPage();
    await page.goto(target);
    await page.getByRole('button', { name: '打开工作台', exact: true }).click();
    await page.locator('.vis-workbench[data-session-id]').waitFor({ timeout: 90000 });
    sid = await page.locator('.vis-workbench').getAttribute('data-session-id');
    const created = sessions.find(value => value.sid === sid); assert.ok(created); cid = created.cid;
    await openFixture(page); await until(page, value => value.snapshot.spec.sources.length === 1);
    await page.locator('[data-testid="viewport-0"][data-render-status="ready"]').waitFor({ timeout: 60000 });
    await step('关闭通知不改变权威场景和修订', ['X08'], async () => {
      await page.locator('.vis-notice').waitFor(); const before = await state(page);
      await page.getByRole('button', { name: '关闭通知', exact: true }).click();
      await page.locator('.vis-notice').waitFor({ state: 'hidden' }); const after = await state(page);
      assert.equal(after.scene_revision, before.scene_revision); assert.deepEqual(after.snapshot.spec, before.snapshot.spec);
      return { scene_revision: after.scene_revision, source_id: after.snapshot.spec.sources[0].id };
    });
    await step('真实渲染WebSocket关闭后显式重连恢复有效画面', ['V11'], async () => {
      const closed = await page.evaluate(() => {
        const socket = window.__visTestSockets.find(value => value.readyState === WebSocket.OPEN && /\/api\/phys\/view\/.+\/ws/.test(value.url));
        if (!socket) return false; socket.close(1000, 'lifecycle acceptance disconnect'); return true;
      });
      assert.ok(closed, '必须关闭真实渲染WebSocket');
      const viewport = page.getByTestId('viewport-0');
      await viewport.locator('[role="alert"]').waitFor({ timeout: 15000 });
      await viewport.getByRole('button', { name: '重新连接', exact: true }).click();
      await page.locator('[data-testid="viewport-0"][data-render-status="ready"]').waitFor({ timeout: 60000 });
      const pixels = await assertViewport(page, 0, evidence, 'reconnected.png');
      const current = await state(page); assert.equal(current.snapshot.spec.sources.length, 1);
      return { pixels, same_session_id: sid };
    });
    await step('事件通知断线自动重连补快照并继续接收脚本变更', ['H02'], async () => {
      const before = await state(page);
      const count = await page.evaluate(() => window.__visTestSockets.filter(value => /\/events\?/.test(value.url)).length);
      assert.ok(await page.evaluate(() => {const socket=window.__visTestSockets.find(value=>value.readyState===WebSocket.OPEN&&/\/events\?/.test(value.url));if(!socket)return false;socket.close(1000,'event gap acceptance');return true;}));
      // 此处扮演统一后端的脚本调用方；UI必须靠新连接的通知/快照恢复，无手动刷新。
      async function scriptColor(color, requestId) {
        const current = await state(page);
        const response = await page.request.post(`${base}/api/phys/sessions/${sid}/commands`, {data:{context_id:cid,protocol_version:2,request_id:requestId,expected_scene_revision:current.scene_revision,command:{operation:'view_update',view:0,settings:{background:color}}}});
        assert.ok(response.ok(),await response.text());return response.json();
      }
      async function colorShown(expected){const input=page.getByLabel('背景颜色',{exact:true});for(let i=0;i<150;i++){if(await input.inputValue()===expected)return;await page.waitForTimeout(100);}assert.equal(await input.inputValue(),expected);}
      const first=await scriptColor([.2,.4,.6],`gap-${Date.now()}`);
      await page.waitForFunction(expected=>window.__visTestSockets.filter(value=>/\/events\?/.test(value.url)&&value.readyState===WebSocket.OPEN).length===1&&window.__visTestSockets.filter(value=>/\/events\?/.test(value.url)).length>expected,count,{timeout:15000});
      await colorShown('#336699');
      const second=await scriptColor([.4,.2,.6],`resumed-${Date.now()}`);
      await colorShown('#663399');
      assert.ok(second.scene_revision>first.scene_revision&&first.scene_revision>before.scene_revision);
      return {before_revision:before.scene_revision,reconnect_revision:first.scene_revision,next_revision:second.scene_revision,automatic:true,commands_from:'separate script consumer via real HTTP'};
    });
    await step('保存配置后以新会话重开同一固定修订', ['L03'], async () => {
      await page.locator('.vis-file-menu summary').click(); await page.getByRole('button', { name: '保存配置', exact: true }).click();
      const dialog = page.getByRole('dialog', { name: '保存配置' });
      const name = `lifecycle-${Date.now()}`; await dialog.getByLabel('配置名称').fill(name);
      const pending = page.waitForResponse(response => response.url().endsWith('/api/visualizations') && response.request().method() === 'POST');
      await dialog.getByRole('button', { name: '保存新配置', exact: true }).click();
      const response = await pending; assert.ok(response.ok(), await response.text()); saved = await response.json(); await dialog.waitFor({ state: 'hidden' });
      const before = await state(page), reopened = await newPage(), url = new URL(target);
      url.searchParams.set('context', cid); url.searchParams.set('asset', saved.visualization_id); url.searchParams.set('auto', '1');
      await reopened.goto(url.href); await reopened.locator('.vis-workbench[data-session-id]').waitFor({ timeout: 90000 });
      const nextId = await reopened.locator('.vis-workbench').getAttribute('data-session-id'); assert.notEqual(nextId, sid);
      const next = await until(reopened, value => value.snapshot.spec.sources.length === 1, nextId);
      assert.deepEqual(next.snapshot.spec.sources, before.snapshot.spec.sources); assert.deepEqual(next.snapshot.spec.pipeline, before.snapshot.spec.pipeline);
      await reopened.locator('[data-testid="viewport-0"][data-render-status="ready"]').waitFor({ timeout: 60000 });
      await assertViewport(reopened, 0, evidence, 'reopened.png'); await reopened.close();
      return { visualization_id: saved.visualization_id, revision: saved.revision, first_session: sid, reopened_session: nextId };
    });
    await step('本次会话被服务端关闭后显示真实失效错误', ['L05'], async () => {
      const response = await page.request.delete(`${base}/api/phys/sessions/${sid}?context_id=${encodeURIComponent(cid)}`); assert.ok(response.ok());
      await page.getByRole('button', { name: '刷新状态', exact: true }).click();
      await page.locator('.vis-error[role="alert"]').waitFor({ timeout: 15000 });
      const message = await page.locator('.vis-error[role="alert"]').innerText(); assert.ok(message.length > 1);
      const failed = await page.request.get(`${base}/api/phys/sessions/${sid}?context_id=${encodeURIComponent(cid)}`); assert.equal(failed.status(), 404);
      await page.screenshot({ path: path.join(evidence, 'closed-session-error.png') }); return { message, status: failed.status() };
    });
    assert.deepEqual(errors, [], '真实界面不得出现未处理异常');
    const unexpectedHttp = http.filter(value => !(value.path.startsWith('/api/contexts/invalid-lifecycle-') && [403,404,422].includes(value.status)) && !(value.path === `/api/phys/sessions/${sid}` && value.status === 404));
    assert.deepEqual(unexpectedHttp, [], '只允许本次故意制造的失效context/已关闭session失败');
    steps.push({ name: '宿主visible属性与后台页暂停', feature_ids: ['L06'], status: 'not_run', reason: '本脚本直接使用独立入口；未在实际宿主提供切换visible的交互，不能用伪造document.hidden当成真实浏览器显隐验收。' });
  } catch (error) {
    console.error(error.stack); if (page) await page.screenshot({ path: path.join(evidence, 'failed.png') }).catch(() => {}); process.exitCode = 1;
  } finally {
    fs.writeFileSync(path.join(evidence, 'report.json'), JSON.stringify({ target, steps, errors, http, sessions, saved, note: 'V11仅本次真实断线重连；X08仅关闭通知保持后台，不涵盖全部失败重试/录制菜单组合。L05主动关闭自己的会话，不证明TTL真实耗尽。' }, null, 2));
    for (const value of sessions) await context.request.delete(`${base}/api/phys/sessions/${value.sid}?context_id=${encodeURIComponent(value.cid)}`).catch(() => {});
    await browser.close();
  }
}
main().catch(error => { console.error(error); process.exitCode = 1; });
