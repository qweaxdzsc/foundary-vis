/** Trame 文件操作的同源 HTTP 适配；不保存第二份场景，不依赖 React 或宿主业务。 */
(() => {
  /** 对象键排序仅用于判断当前场景是否与保存修订一致。 */
  function canonical(value) {
    if (Array.isArray(value)) return value.map(canonical);
    if (value && typeof value === 'object') return Object.fromEntries(Object.keys(value).sort().map(key => [key, canonical(value[key])]));
    return value;
  }
  /** 从实际 Trame 代理地址解析前缀与能力身份，不接受文件系统路径。 */
  function locationContext() {
    const match = window.location.pathname.match(/^(.*?)\/api\/phys\/view\/([^/]+)\/([^/]+)\//);
    if (!match) throw new Error('工作区地址无效，请通过 VIS 服务打开');
    return {base: match[1], context: decodeURIComponent(match[2]), session: decodeURIComponent(match[3])};
  }
  const env = locationContext();
  let asset = null, output = null, recorder = null, activeRequest = '', pollTimer = null, disposed = false;
  /** 保持后端错误可见，所有请求同源且只携带受控身份。 */
  async function api(path, body, options = {}) {
    const response = await fetch(env.base + path, {...(body === undefined ? {} : {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(body)}), ...options});
    const result = await response.json();
    if (!response.ok) throw new Error(typeof result.detail === 'string' ? result.detail : JSON.stringify(result.detail || result));
    return result;
  }
  /** 取得指定配置、输出的受控 URL。 */
  function scoped(path) { return `${path}${path.includes('?') ? '&' : '?'}context_id=${encodeURIComponent(env.context)}`; }
  /** 通过唯一会话命令通道取得事实。 */
  function command(body) { return api(`/api/phys/sessions/${env.session}/commands`, {context_id:env.context, command:body}); }
  const initialAsset = new URLSearchParams(location.search).get('asset');
  const initialized = initialAsset ? api(scoped(`/api/visualizations/${encodeURIComponent(initialAsset)}`)).then(value => { asset = value; }) : Promise.resolve();
  /** 生成清单下载地址；下载权限由服务再次校验。 */
  function outputState(value) {
    return {output_status:value.status, output_progress:typeof value.progress === 'object' ? JSON.stringify(value.progress) : String(value.progress ?? ''),
      file_notice:value.error ? String(value.error) : '',
      output_files:value.status === 'succeeded' ? (value.files || []).map(file => ({name:file.name,
        url:env.base + scoped(`/api/visualizations/${encodeURIComponent(value.visualization_id)}/exports/${encodeURIComponent(value.export_id)}/files/${encodeURIComponent(file.name)}`)})) : []};
  }
  /** 固定导出身份与请求代次，迟到状态不覆盖新的导出或表单。 */
  function watch(value, request, notify) {
    output = value;
    clearTimeout(pollTimer);
    const fixed = value.export_id;
    /** 每次轮询结束后再调度，避免慢请求重叠。 */
    async function next() {
      if (disposed || activeRequest !== request || output?.export_id !== fixed) return;
      try {
        const current = await api(scoped(`/api/visualizations/${value.visualization_id}/exports/${fixed}`));
        if (disposed || activeRequest !== request || output?.export_id !== fixed) return;
        output = current; notify({request_id:request, ...outputState(current)});
        if (['running','queued'].includes(current.status)) pollTimer = setTimeout(next, 500);
      } catch (error) { if (activeRequest === request) notify({request_id:request, error:error.message}); }
    }
    if (['running','queued'].includes(value.status)) pollTimer = setTimeout(next, 500);
    return outputState(value);
  }
  /** 真实文件选择与上传不允许输入服务端绝对路径。 */
  function upload() {
    return new Promise((resolve, reject) => {
      const input = document.createElement('input'); input.type = 'file'; input.multiple = true;
      input.style.display = 'none'; document.body.appendChild(input);
      input.addEventListener('cancel', () => { input.remove(); resolve(null); }, {once:true});
      input.addEventListener('change', async () => {
        try {
          if (!input.files.length) { resolve(null); return; }
          const form = new FormData(); [...input.files].forEach(file => form.append('files', file));
          resolve(await api('/api/artifacts', undefined, {method:'POST', body:form}));
        } catch (error) { reject(error); } finally { input.remove(); }
      }, {once:true});
      input.click();
    });
  }
  /** 释放实际浏览器媒体资源，不影响业务数据或其他会话。 */
  function stopMedia(value) {
    cancelAnimationFrame(value.animation);
    if (value.video) { value.video.pause(); value.video.srcObject = null; }
    [...value.stream.getTracks(), ...(value.sourceStream?.getTracks() || [])].forEach(track => track.stop());
  }
  /** 录制当前 VTK 视口；输出固定在开始时的资产与修订。 */
  async function record(request, notify) {
    if (recorder) {
      const running = recorder; recorder = null;
      running.request = request; running.notify = notify; running.media.stop();
      return {recording_active:false, file_notice:'正在保存录制'};
    }
    if (!asset) throw new Error('请先保存配置，再开始录制');
    if (typeof MediaRecorder === 'undefined' || !MediaRecorder.isTypeSupported('video/webm')) throw new Error('当前浏览器不支持 WebM 录制');
    const canvases = [...document.querySelectorAll('.phys-main canvas')].filter(canvas => canvas.width && canvas.height).sort((a,b) => b.width*b.height - a.width*a.height);
    if (!canvases.length) throw new Error('视口尚未连接');
    const source = canvases[0], direct = source.getContext('2d'), fixed = {...asset};
    const value = {sourceStream:null, video:null, stream:null, animation:null, request, notify};
    try {
      if (!direct) {
        value.sourceStream = source.captureStream(24); value.video = document.createElement('video');
        value.video.muted = true; value.video.srcObject = value.sourceStream;
        const started = value.video.play();
        const snapshot = await command({operation:'snapshot'}), view = snapshot.spec.views[0];
        await command({operation:'camera', view:view.id, camera:view.camera});
        await started;
      }
      const canvas = document.createElement('canvas'); canvas.width = 1280; canvas.height = 720;
      const ctx = canvas.getContext('2d');
      /** 合成远程图像/覆盖层或本地媒体帧，保持纵横比。 */
      function draw() {
        ctx.fillStyle = '#fff'; ctx.fillRect(0,0,1280,720);
        const image = direct ? source.parentElement.querySelector('img') : null;
        const frame = value.video || (image?.complete && image.naturalWidth ? image : source);
        const width = frame.videoWidth || frame.naturalWidth || frame.width, height = frame.videoHeight || frame.naturalHeight || frame.height;
        if (width && height) {
          const scale = Math.min(1280/width,720/height), w = width*scale, h = height*scale;
          ctx.drawImage(frame,(1280-w)/2,(720-h)/2,w,h);
          if (image && frame === image) ctx.drawImage(source,(1280-w)/2,(720-h)/2,w,h);
        }
        value.animation = requestAnimationFrame(draw);
      }
      draw(); value.stream = canvas.captureStream(24);
      value.media = new MediaRecorder(value.stream, {mimeType:'video/webm'});
      const chunks = [];
      value.media.ondataavailable = event => { if (event.data.size) chunks.push(event.data); };
      value.media.onstop = async () => {
        stopMedia(value);
        if (disposed) return;
        try {
          const result = await api(scoped(`/api/visualizations/${fixed.visualization_id}/recordings?revision=${fixed.revision}`), undefined,
            {method:'POST', headers:{'Content-Type':'video/webm'}, body:new Blob(chunks,{type:'video/webm'})});
          if (activeRequest === value.request) value.notify({request_id:value.request, recording_active:false,
            ...watch(result, value.request, value.notify), file_notice:'录制已保存'});
        } catch (error) { if (activeRequest === value.request) value.notify({request_id:value.request, recording_active:false,error:error.message}); }
      };
      value.media.start(250); recorder = value;
      return {recording_active:true, file_notice:'正在录制实际视口'};
    } catch (error) {
      cancelAnimationFrame(value.animation);
      [value.stream, value.sourceStream].filter(Boolean).forEach(stream => stream.getTracks().forEach(track => track.stop()));
      throw error;
    }
  }
  /** Trame 的浏览器触发器；表单结果通过同一会话 RPC 返回。 */
  async function dispatch(message, notify) {
    activeRequest = message.request_id;
    const request = activeRequest, payload = message.payload || {};
    try {
      await initialized;
      let result = {};
      if (message.action === 'prepare_save') {
        result = asset ? {file_name:asset.name} : {};
      } else if (message.action === 'list_examples') {
        const listed = await api(scoped('/api/examples'));
        result.file_items = listed.items.map(item => ({text:item.name,value:item.id}));
      } else if (message.action === 'open_server' || message.action === 'open_example') {
        const endpoint = message.action === 'open_server' ? 'files' : 'examples';
        await api(`/api/phys/sessions/${env.session}/${endpoint}`, {context_id:env.context,...payload});
        result = {close:true,file_notice:message.action === 'open_server' ? '服务器文件已打开' : '案例已导入'};
      } else if (message.action === 'upload_open') {
        const uploaded = await upload();
        if (uploaded) {
          for (const item of uploaded.items) await api(`/api/phys/sessions/${env.session}/sources`, {context_id:env.context,asset_id:item.artifact_id});
          result = {close:true,file_notice:'上传文件已打开'};
        }
      } else if (message.action === 'list_sources') {
        const listed = await api('/api/artifacts');
        result.file_items = listed.items.map(item => ({text:item.name || item.id, value:item.artifact_id || item.id}));
      } else if (message.action === 'list_assets') {
        const listed = await api(scoped('/api/visualizations'));
        result.file_items = listed.items.filter(item => item.kind === 'phys_field').map(item => ({text:`${item.name} · r${item.revision}`,value:item.visualization_id}));
      } else if (message.action === 'append') {
        await api(`/api/phys/sessions/${env.session}/sources`, {context_id:env.context, asset_id:payload.id, member:payload.member || ''});
        result = {close:true,file_notice:'资源已加入场景'};
      } else if (message.action === 'save') {
        const snapshot = await command({operation:'snapshot'});
        const saved = await api('/api/visualizations', {context_id:env.context, name:payload.name, spec:snapshot.spec,
          ...(asset ? {visualization_id:asset.visualization_id,expected_revision:asset.revision} : {}), request_id:request});
        asset = {...saved,spec:snapshot.spec};
        result = {close:true,file_name:saved.name,file_notice:`已保存 ${saved.name} · r${saved.revision}`};
      } else if (message.action === 'open') {
        const saved = await api(scoped(`/api/visualizations/${encodeURIComponent(payload.id)}`));
        await command({operation:'apply',spec:saved.spec});
        asset = saved;
        result = {close:true,file_name:saved.name,file_notice:`已打开 ${saved.name} · r${saved.revision}`};
      } else if (message.action === 'export') {
        if (!asset) throw new Error('请先保存配置，再导出固定修订');
        const current = await command({operation:'snapshot'});
        if (JSON.stringify(canonical(current.spec)) !== JSON.stringify(canonical(asset.spec))) throw new Error('画面有未保存改动，请先保存当前配置');
        const options = {...payload};
        if (options.format === 'csv') {
          if (!current.extraction) throw new Error('请先执行空间或时序提取');
          Object.assign(options,current.extraction);
        }
        const value = await api(`/api/visualizations/${asset.visualization_id}/exports`, {context_id:env.context,revision:asset.revision,options});
        result = {close:true,...watch(value, request, notify)};
      } else if (message.action === 'cancel') {
        if (!output) throw new Error('没有正在进行的导出');
        const value = await api(`/api/visualizations/${output.visualization_id}/exports/${output.export_id}/cancel`, {context_id:env.context});
        result = watch(value,request,notify);
      } else if (message.action === 'record') result = await record(request,notify);
      else throw new Error('未知文件操作');
      if (output && ['running','queued'].includes(output.status) && !['export','cancel'].includes(message.action)) Object.assign(result, watch(output,request,notify));
      if (!disposed && activeRequest === request) notify({request_id:request,...result});
    } catch (error) { if (!disposed && activeRequest === request) notify({request_id:request,error:error.message}); }
  }
  window.ai4eWorkspace = {dispatch,
    /** 成熟浏览器直接使用现有分页 API；取消请求不影响其他文件操作。 */
    serverFiles(payload, signal) {return api(scoped('/api/server-files') + '&' + new URLSearchParams(payload), undefined, {signal});},
  };
  window.addEventListener('pagehide', () => {
    disposed = true; clearTimeout(pollTimer);
    if (recorder) { recorder.media.stop(); recorder = null; }
  }, {once:true});
})();
