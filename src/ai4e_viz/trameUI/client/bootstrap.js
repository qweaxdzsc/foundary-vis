/** 唯一入口的轻量会话装配页；完整业务 UI 在 iframe 内由 Trame 提供。 */
(() => {
  const base = window.location.pathname.replace(/\/workspace\/?(?:index.html)?$/, '');
  const params = new URLSearchParams(window.location.search);
  let context = params.get('context'), session = null, pending = false, timer = null;
  const error = document.getElementById('error'), frame = document.getElementById('view');
  /** 请求失败显示实际后端错误。 */
  async function api(path, body, options = {}) {
    const response = await fetch(base + path, {...(body ? {method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)} : {}),...options});
    const value = await response.json();
    if (!response.ok) throw new Error(typeof value.detail === 'string' ? value.detail : JSON.stringify(value.detail || value));
    return value;
  }
  /** 只在工作进程就绪后替换页面；失败保留重试入口。 */
  async function open(assetId) {
    if (pending) return; pending = true; document.getElementById('start').disabled = true; error.textContent = '';
    try {
      const saved = assetId ? await api(`/api/visualizations/${encodeURIComponent(assetId)}?context_id=${encodeURIComponent(context)}`) : null;
      session = await api('/api/phys/sessions', {context_id:context,...(saved ? {spec:saved.spec} : {renderer:document.getElementById('renderer').value})});
      const path = base + `/api/phys/view/${encodeURIComponent(context)}/${session.session_id}/`;
      const socket = new URL(path + 'ws', window.location.href); socket.protocol = location.protocol === 'https:' ? 'wss:' : 'ws:';
      frame.src = path + '?' + new URLSearchParams({sessionURL:socket.href, secret:session.secret, ...(assetId ? {asset:assetId} : {})});
      frame.hidden = false; document.getElementById('launch').hidden = true;
      // 使 Trame 在首次加载时恢复当前保存身份，版本事实仍通过服务读取。
      frame.dataset.asset = assetId || '';
      timer = setInterval(() => api(`/api/phys/sessions/${session.session_id}/heartbeat`,{context_id:context}).catch(fail), 30000);
    } catch (value) { fail(value); } finally { pending = false; document.getElementById('start').disabled = false; }
  }
  /** 保留可见失败，不将过期会话当成成功连接。 */
  function fail(value) { error.textContent = value.message || String(value); }
  document.getElementById('start').addEventListener('click', () => open());
  document.getElementById('saved').addEventListener('change', event => { if(event.target.value) open(event.target.value); });
  /** 入口只用同源会话身份和列表，不承载文件业务表单。 */
  async function initialize() {
    try {
      if (!context) context = (await api('/api/bootstrap')).context_id;
      const list = await api(`/api/visualizations?context_id=${encodeURIComponent(context)}`);
      for (const item of list.items.filter(value => value.kind === 'phys_field')) {
        const option = document.createElement('option'); option.value = item.visualization_id;
        option.textContent = `${item.name} · r${item.revision}`; document.getElementById('saved').appendChild(option);
      }
      if (params.get('auto') === '1' || params.get('asset')) await open(params.get('asset'));
    } catch (value) { fail(value); }
  }
  window.addEventListener('pagehide', () => {
    clearInterval(timer);
    if (session) fetch(base + `/api/phys/sessions/${session.session_id}?context_id=${encodeURIComponent(context)}`, {method:'DELETE',keepalive:true}).catch(()=>{});
  },{once:true});
  // 宿主仅通过有来源与源窗口校验的显隐消息影响租约中的同一个工作区。
  window.addEventListener('message', event => {
    if (event.origin !== location.origin || event.source !== window.parent || event.data?.type !== 'ai4e-vis:visibility' || typeof event.data.visible !== 'boolean' || typeof event.data.request_id !== 'string') return;
    if (session) api(`/api/phys/sessions/${session.session_id}/commands`, {context_id:context,command:{operation:'visibility',visible:event.data.visible}}).catch(fail);
    frame.contentWindow?.postMessage(event.data, location.origin);
  });
  initialize();
})();
