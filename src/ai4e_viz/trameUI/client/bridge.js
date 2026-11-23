/** 隐藏后再显示才通知视口测量；已可见时重复消息不派发 resize，避免工作进程连读网格。 */
window.addEventListener('message',event=>{
  if(event.origin!==window.location.origin||event.source!==window.parent||event.data?.type!=='ai4e-vis:visibility'||typeof event.data.request_id!=='string')return;
  const visible=event.data.visible===true;
  if(visible&&!window.__ai4eVisShown){
    window.__ai4eVisShown=true;
    requestAnimationFrame(()=>window.dispatchEvent(new Event('resize')));
  }
  if(!visible)window.__ai4eVisShown=false;
});
