// @vitest-environment jsdom
/** Studio宿主 ↔ VIS嵌入页：握手、来源校验、导入结果与无宿主调试。只替换工作台与网络边界。 */
import {act} from 'react';
import {createRoot,type Root} from 'react-dom/client';
import {afterEach,beforeEach,describe,expect,it,vi} from 'vitest';
const mocked=vi.hoisted(()=>({props:null as any}));
vi.mock('../src/workbench/Workbench',()=>({VisWorkbench:(props:any)=>{mocked.props=props;return <div aria-label="工作台替身"/>;}}));
import {visBaseUrl} from '../src/api/baseUrl';
import {FrameApp} from '../src/frame/FrameApp';
import {connectFrame,FrameError} from '../src/frame/host';
import {csrfHeader,waitForHost} from '../src/frame/page';
import {FRAME_PROTOCOL,isHostMessage,type HostMessage,type MessageTarget} from '../src/frame/protocol';

const ORIGIN='https://studio.test';
const flush=()=>act(async()=>{await new Promise(resolve=>setTimeout(resolve,0));});
/** 模拟两扇窗口：postMessage 在对方的事件目标上派发带来源的 message 事件。 */
function windows(origin=ORIGIN){
 const hostSelf=new EventTarget() as unknown as MessageTarget,pageSelf=new EventTarget() as unknown as MessageTarget;
 const deliver=(target:MessageTarget,data:unknown,source:unknown,ports:MessagePort[]=[],from=origin)=>(target as unknown as EventTarget).dispatchEvent(Object.assign(new Event('message'),{data,origin:from,source,ports}));
 const hostWindow:any={postMessage:(data:unknown)=>deliver(hostSelf,data,frameWindow)};
 const frameWindow:any={postMessage:(data:unknown,_origin:string,ports:MessagePort[]=[])=>deliver(pageSelf,data,hostWindow,ports)};
 return {hostSelf,pageSelf,hostWindow,frameWindow,deliver};
}
const cleanups:(()=>void)[]=[];
afterEach(()=>{while(cleanups.length)cleanups.pop()!();});

describe('服务根推导',()=>{
 it.each([
  ['https://studio.test/vis-backend/workspace/frame.html','/vis-backend'],
  ['https://studio.test/vis-backend/workspace-dev/frame.html?project=p','/vis-backend'],
  ['http://10.0.1.193:24569/workspace/','',],
  ['http://127.0.0.1:28092/frame.html',''],
 ])('%s → %s',(href,expected)=>{expect(visBaseUrl(href)).toBe(expected);});
});

describe('防伪令牌',()=>{
 it('只取指定Cookie并解码，拒绝换行',()=>{
  expect(csrfHeader('a=1; foundry_control_csrf_token=t%2B1; b=2','foundry_control_csrf_token')).toEqual({'X-CSRF-Token':'t+1'});
  expect(csrfHeader('x_foundry_control_csrf_token=t','foundry_control_csrf_token')).toEqual({});
  expect(csrfHeader('foundry_control_csrf_token=a%0Ab','foundry_control_csrf_token')).toEqual({});
 });
});

describe('宿主与嵌入页握手',()=>{
 function connect(origin=ORIGIN,timeoutMs=200){
  const w=windows(origin),received:HostMessage[]=[],hostMessages:any[]=[];
  let link:any;
  const host=connectFrame({contentWindow:w.frameWindow},{contextId:'ctx-1',visible:true,labels:{jobImport:'导入作业'}},{onMessage:message=>hostMessages.push(message),self:w.hostSelf,origin:ORIGIN,timeoutMs});
  const stop=waitForHost({host:w.hostWindow,self:w.pageSelf,origin,intervalMs:20,onProtocolError:()=>{},onMessage:message=>received.push(message),onLink:value=>{link=value;}});
  cleanups.push(()=>{host.dispose();stop();});
  return {w,host,received,hostMessages,link:()=>link};
 }
 it('交出授权后导入请求往返，失败保留HTTP状态',async()=>{
  const c=connect();
  await c.host.ready;
  expect(c.link().init).toMatchObject({contextId:'ctx-1',visible:true,labels:{jobImport:'导入作业'}});
  const ok=c.host.appendJobResults(['jr_1','jr_2'],'req-1');
  await vi.waitFor(()=>expect(c.received).toEqual([{type:'vis:import',requestId:'req-1',ids:['jr_1','jr_2']}]));
  c.link().send({type:'vis:result',requestId:'req-1',ok:true,value:{receipt:'r'}});
  await expect(ok).resolves.toEqual({receipt:'r'});
  const failed=c.host.jobImportReceipt('req-2');
  await vi.waitFor(()=>expect(c.received.at(-1)).toEqual({type:'vis:receipt',requestId:'req-2'}));
  c.link().send({type:'vis:result',requestId:'req-2',ok:false,error:{message:'网关超时',status:504}});
  await expect(failed).rejects.toMatchObject({name:'FrameError',message:'网关超时',status:504});
  c.link().send({type:'vis:dirty',value:true});
  c.link().send({type:'vis:request-import'});
  await vi.waitFor(()=>expect(c.hostMessages).toEqual([{type:'vis:dirty',value:true},{type:'vis:request-import'}]));
 });
 it('异源嵌入页的握手被丢弃，超时后拒绝',async()=>{
  const c=connect('https://evil.test',80);
  await expect(c.host.ready).rejects.toMatchObject({code:'timeout'});
  expect(c.link()).toBeUndefined();
 });
 it('协议版本不一致明确拒绝',async()=>{
  const w=windows();
  const host=connectFrame({contentWindow:w.frameWindow},{contextId:'c',visible:true},{onMessage:()=>{},self:w.hostSelf,origin:ORIGIN});
  cleanups.push(()=>host.dispose());
  w.deliver(w.hostSelf,{type:'vis:hello',protocol:FRAME_PROTOCOL+1},w.frameWindow);
  await expect(host.ready).rejects.toMatchObject({code:'protocol'});
 });
 it('嵌入页重新加载后重新交出授权并通知宿主',async()=>{
  const w=windows(),reload=vi.fn(),links:any[]=[];
  const host=connectFrame({contentWindow:w.frameWindow},{contextId:'c',visible:true},{onMessage:()=>{},onReload:reload,self:w.hostSelf,origin:ORIGIN});
  const first=waitForHost({host:w.hostWindow,self:w.pageSelf,origin:ORIGIN,onProtocolError:()=>{},onMessage:()=>{},onLink:value=>links.push(value)});
  await host.ready;
  host.setVisible(false);
  first();
  const second=waitForHost({host:w.hostWindow,self:w.pageSelf,origin:ORIGIN,onProtocolError:()=>{},onMessage:()=>{},onLink:value=>links.push(value)});
  cleanups.push(()=>{host.dispose();second();});
  expect(reload).toHaveBeenCalledTimes(1);
  expect(links.map(link=>link.init.visible)).toEqual([true,false]);
 });
 it('主题一定送达：握手前记下、连接后推送、重载随 init 补交',async()=>{
  const w=windows(),themes:string[]=[],links:any[]=[];
  const host=connectFrame({contentWindow:w.frameWindow},{contextId:'c',visible:true},{onMessage:()=>{},self:w.hostSelf,origin:ORIGIN});
  host.setTheme('dark');// 握手前切换
  const listen=()=>waitForHost({host:w.hostWindow,self:w.pageSelf,origin:ORIGIN,onProtocolError:()=>{},onMessage:message=>{if(message.type==='vis:theme')themes.push(message.value);},onLink:value=>links.push(value)});
  const first=listen();
  await host.ready;
  expect(links[0].init.theme).toBe('dark');
  host.setTheme('light');host.setTheme('light');// 重复值不重发
  await vi.waitFor(()=>expect(themes).toEqual(['light']));
  host.setTheme('dark');
  await vi.waitFor(()=>expect(themes).toEqual(['light','dark']));
  first();// 嵌入页重载
  const second=listen();
  cleanups.push(()=>{host.dispose();second();});
  expect(links[1].init.theme).toBe('dark');
 });
 it('可导入计数：握手前记下随 init 交出，之后变化才推送',async()=>{
  const w=windows(),counts:number[]=[],links:any[]=[];
  const host=connectFrame({contentWindow:w.frameWindow},{contextId:'c',visible:true},{onMessage:()=>{},self:w.hostSelf,origin:ORIGIN});
  host.setImportCount(3);
  const stop=waitForHost({host:w.hostWindow,self:w.pageSelf,origin:ORIGIN,onProtocolError:()=>{},onMessage:message=>{if(message.type==='vis:import-count')counts.push(message.value);},onLink:value=>links.push(value)});
  cleanups.push(()=>{host.dispose();stop();});
  await host.ready;
  expect(links[0].init.importCount).toBe(3);
  host.setImportCount(3);host.setImportCount(1);
  await vi.waitFor(()=>expect(counts).toEqual([1]));
 });
 it('不认识的主题值被丢弃',()=>{
  expect(isHostMessage({type:'vis:theme',value:'dark'})).toBe(true);
  expect(isHostMessage({type:'vis:theme',value:'#000'})).toBe(false);
  expect(isHostMessage({type:'vis:theme'})).toBe(false);
 });
 it('未连接时请求明确失败为未提交',async()=>{
  const w=windows();
  const host=connectFrame({contentWindow:w.frameWindow},{contextId:'c',visible:true},{onMessage:()=>{},self:w.hostSelf,origin:ORIGIN});
  cleanups.push(()=>host.dispose());
  await expect(host.appendJobResults(['a'],'r')).rejects.toBeInstanceOf(FrameError);
  await expect(host.appendJobResults(['a'],'r')).rejects.toMatchObject({status:409});
 });
});

describe('嵌入页',()=>{
 let root:Root,node:HTMLDivElement;
 beforeEach(()=>{mocked.props=null;node=document.createElement('div');document.body.appendChild(node);root=createRoot(node);});
 afterEach(()=>{act(()=>root.unmount());node.remove();vi.unstubAllGlobals();});
 it('宿主交来授权：工作台用该授权，导入经端口往返',async()=>{
  const fakeHost:any={postMessage:vi.fn()};
  act(()=>root.render(<FrameApp baseUrl="/vis-backend" assetsUrl="https://studio.test/vendor/" host={fakeHost} readCookie={()=>''}/>));
  expect(fakeHost.postMessage).toHaveBeenCalledWith({type:'vis:hello',protocol:FRAME_PROTOCOL},location.origin);
  const channel=new MessageChannel(),fromFrame:any[]=[];
  channel.port1.onmessage=event=>fromFrame.push(event.data);
  cleanups.push(()=>channel.port1.close());
  await act(async()=>{window.dispatchEvent(Object.assign(new Event('message'),{data:{type:'vis:init',protocol:FRAME_PROTOCOL,init:{contextId:'ctx-9',visible:false,labels:{jobImport:'从作业导入'}}},origin:location.origin,source:fakeHost,ports:[channel.port2]}));});
  expect(mocked.props.client.contextId).toBe('ctx-9');
  expect(mocked.props).toMatchObject({visible:false,session:{warmup:true},embedded:true,jobImportLabel:'从作业导入',fileBrowserAssetsUrl:'https://studio.test/vendor/'});
  mocked.props.onJobImport();
  mocked.props.onDirtyChange(true);
  // 工作台未就绪：明确失败为未提交。
  channel.port1.postMessage({type:'vis:import',requestId:'r0',ids:['a']});
  await vi.waitFor(()=>expect(fromFrame).toContainEqual({type:'vis:result',requestId:'r0',ok:false,error:{message:'VIS 工作台尚未就绪',status:409}}));
  const appendJobResults=vi.fn().mockResolvedValue({ok:1}),jobImportReceipt=vi.fn().mockRejectedValue(Object.assign(new Error('超时'),{status:504}));
  const setFrameVisibility=vi.fn();
  mocked.props.onControllerReady({appendJobResults,jobImportReceipt,setFrameVisibility});
  channel.port1.postMessage({type:'vis:import',requestId:'r1',ids:['a','b']});
  channel.port1.postMessage({type:'vis:receipt',requestId:'r2'});
  await vi.waitFor(()=>expect(fromFrame).toEqual(expect.arrayContaining([
   {type:'vis:request-import'},{type:'vis:dirty',value:true},
   {type:'vis:result',requestId:'r1',ok:true,value:{ok:1}},
   {type:'vis:result',requestId:'r2',ok:false,error:{message:'超时',status:504}},
  ])));
  expect(appendJobResults).toHaveBeenCalledWith(['a','b'],'r1');
  channel.port1.postMessage({type:'vis:visible',value:true});
  await vi.waitFor(()=>expect(mocked.props.visible).toBe(true));
  expect(setFrameVisibility).toHaveBeenCalledExactlyOnceWith(true);
  // 旧宿主 init 不带主题：亮色；之后宿主推送暗色，工作台与整页都切换。
  expect(mocked.props.theme).toBe('light');
  channel.port1.postMessage({type:'vis:theme',value:'dark'});
  await vi.waitFor(()=>expect(mocked.props.theme).toBe('dark'));
  expect(document.documentElement.dataset.visTheme).toBe('dark');
 });
 it('init 带暗色主题时工作台首帧就是暗色',async()=>{
  const fakeHost:any={postMessage:vi.fn()},channel=new MessageChannel();
  cleanups.push(()=>channel.port1.close());
  act(()=>root.render(<FrameApp baseUrl="" assetsUrl="/v/" host={fakeHost} readCookie={()=>''}/>));
  await act(async()=>{window.dispatchEvent(Object.assign(new Event('message'),{data:{type:'vis:init',protocol:FRAME_PROTOCOL,init:{contextId:'c',visible:true,theme:'dark'}},origin:location.origin,source:fakeHost,ports:[channel.port2]}));});
  expect(mocked.props.theme).toBe('dark');
 });
 it('无宿主且带项目任务：带防伪令牌自行申请授权',async()=>{
  const fetchMock=vi.fn().mockResolvedValue(new Response(JSON.stringify({context_id:'ctx-dev'}),{status:201,headers:{'content-type':'application/json'}}));
  vi.stubGlobal('fetch',fetchMock);
  act(()=>root.render(<FrameApp baseUrl="/vis-backend" assetsUrl="/v/" host={null} search="?project=p1&task=t1" readCookie={()=>'foundry_control_csrf_token=tok'}/>));
  await flush();
  const [url,init]=fetchMock.mock.calls[0];
  expect(url).toBe('/vis-backend/api/access-contexts');
  expect(JSON.parse(init.body)).toEqual({project_id:'p1',task_id:'t1'});
  expect(new Headers(init.headers).get('X-CSRF-Token')).toBe('tok');
  expect(mocked.props.client.contextId).toBe('ctx-dev');
  expect(mocked.props.onJobImport).toBeUndefined();
 });
 it('无宿主也无项目任务：只提示用途，不申请授权',async()=>{
  const fetchMock=vi.fn();vi.stubGlobal('fetch',fetchMock);
  act(()=>root.render(<FrameApp baseUrl="" assetsUrl="/v/" host={null} search=""/>));
  await flush();
  expect(node.textContent).toContain('供 Studio 嵌入');
  expect(fetchMock).not.toHaveBeenCalled();
 });
 it('401与CSRF过期403自动单飞refresh-token并带新CSRF重试，真403与续期失败不循环',async()=>{
  let cookie='foundry_control_csrf_token=csrf-old';
  let refreshCount=0;
  const seen:Array<{url:string;csrf:string|null}>=[];
  const fetchMock=vi.fn(async(url:string,init?:RequestInit)=>{
   const csrf=new Headers(init?.headers).get('X-CSRF-Token');
   seen.push({url,csrf});
   if(url==='/api/v1/refresh-token'){
    refreshCount++;
    await new Promise(resolve=>setTimeout(resolve,10));
    if(refreshCount===1){cookie='foundry_control_csrf_token=csrf-new';return new Response(JSON.stringify({result:'success'}),{status:200,headers:{'content-type':'application/json'}});}
    if(refreshCount===2){cookie='foundry_control_csrf_token=csrf-v3';return new Response(JSON.stringify({result:'success'}),{status:200,headers:{'content-type':'application/json'}});}
    return new Response(JSON.stringify({result:'fail'}),{status:401,headers:{'content-type':'application/json'}});
   }
   if(url.includes('/api/capabilities')&&csrf==='csrf-old')return new Response(JSON.stringify({detail:'vis_control_access_denied'}),{status:401,headers:{'content-type':'application/json'}});
   if(url.includes('/api/examples')&&!csrf)return new Response(JSON.stringify({detail:'vis_csrf_required'}),{status:403,headers:{'content-type':'application/json'}});
   if(url.includes('/api/artifacts'))return new Response(JSON.stringify({detail:'vis_control_access_denied'}),{status:403,headers:{'content-type':'application/json'}});
   if(url.includes('/api/visualizations'))return new Response(JSON.stringify({detail:'vis_control_access_denied'}),{status:401,headers:{'content-type':'application/json'}});
   return new Response(JSON.stringify({ok:true,items:[]}),{status:200,headers:{'content-type':'application/json'}});
  });
  vi.stubGlobal('fetch',fetchMock);
  const fakeHost:any={postMessage:vi.fn()},channel=new MessageChannel();
  cleanups.push(()=>channel.port1.close());
  act(()=>root.render(<FrameApp baseUrl="/vis-backend" assetsUrl="/v/" host={fakeHost} readCookie={()=>cookie}/>));
  await act(async()=>{window.dispatchEvent(Object.assign(new Event('message'),{data:{type:'vis:init',protocol:FRAME_PROTOCOL,init:{contextId:'ctx-1',visible:true}},origin:location.origin,source:fakeHost,ports:[channel.port2]}));});
  const vis=mocked.props.client;
  // 1) 两个并发401合并成一次refresh-token，并带新CSRF重试成功
  const [a,b]=await Promise.all([vis.capabilities(),vis.capabilities()]);
  expect(a).toEqual({ok:true,items:[]});
  expect(b).toEqual({ok:true,items:[]});
  expect(refreshCount).toBe(1);
  // 2) CSRF Cookie到期消失(403)时自动续期并带新CSRF重试成功
  cookie='';
  await expect(vis.examples()).resolves.toEqual({ok:true,items:[]});
  expect(refreshCount).toBe(2);
  // 3) CSRF存在时的真403权限拒绝不触发refresh-token
  await expect(vis.artifacts()).rejects.toMatchObject({status:403});
  expect(refreshCount).toBe(2);
  // 4) refresh-token本身401失败时直接返回原401，不死循环
  await expect(vis.assets()).rejects.toMatchObject({status:401});
  expect(refreshCount).toBe(3);
  expect(seen.some(item=>item.url.includes('/api/capabilities')&&item.csrf==='csrf-new')).toBe(true);
  expect(seen.some(item=>item.url.includes('/api/examples')&&item.csrf==='csrf-v3')).toBe(true);
 });
 it('嵌入态上传走XMLHttpRequest上报真实进度，401自动refresh-token后带新CSRF重试，取消时不重试',async()=>{
  let cookie='foundry_control_csrf_token=csrf-old';
  let refreshCount=0;
  const xhrs:any[]=[];
  class FakeXHR {
   method='';url='';withCredentials=false;headers:Record<string,string>={};
   status=0;statusText='';responseText='';aborted=false;
   upload:{onprogress?:(e:any)=>void;onload?:()=>void}={};
   onload?:()=>void;onerror?:()=>void;onabort?:()=>void;
   open(method:string,url:string){this.method=method;this.url=url;}
   setRequestHeader(name:string,value:string){this.headers[name]=value;}
   getResponseHeader(){return 'application/json';}
   abort(){this.aborted=true;this.onabort?.();}
   send(){
    xhrs.push(this);
    const attempt=xhrs.length;
    queueMicrotask(()=>{
     if(this.aborted)return;
     if(attempt===1){
      this.upload.onprogress?.({lengthComputable:true,loaded:500,total:1000});
      this.status=401;this.responseText=JSON.stringify({detail:'vis_control_access_denied'});
      this.onload?.();
     }else if(attempt===2){
      this.upload.onprogress?.({lengthComputable:true,loaded:400,total:1000});
      this.upload.onprogress?.({lengthComputable:true,loaded:1000,total:1000});
      this.upload.onload?.();
      this.status=201;this.responseText=JSON.stringify({items:[{artifact_id:'art-ok',artifact:{id:'art-ok',name:'sample.vtp'}}]});
      this.onload?.();
     }
    });
   }
  }
  const fetchMock=vi.fn(async(url:string)=>{
   if(url==='/api/v1/refresh-token'){
    refreshCount++;
    cookie='foundry_control_csrf_token=csrf-refreshed';
    return new Response(JSON.stringify({result:'success'}),{status:200,headers:{'content-type':'application/json'}});
   }
   throw new Error(`unexpected fetch ${url}`);
  });
  vi.stubGlobal('fetch',fetchMock);
  vi.stubGlobal('XMLHttpRequest',FakeXHR as any);
  const fakeHost:any={postMessage:vi.fn()},channel=new MessageChannel();
  cleanups.push(()=>channel.port1.close());
  act(()=>root.render(<FrameApp baseUrl="/vis-backend" assetsUrl="/v/" host={fakeHost} readCookie={()=>cookie}/>));
  await act(async()=>{window.dispatchEvent(Object.assign(new Event('message'),{data:{type:'vis:init',protocol:FRAME_PROTOCOL,init:{contextId:'ctx-up',visible:true}},origin:location.origin,source:fakeHost,ports:[channel.port2]}));});
  const vis=mocked.props.client;
  const progress:any[]=[];
  const result=await vis.upload([new File(['mesh'],'sample.vtp')],undefined,{onProgress:(p:any)=>progress.push(p)});
  expect(result.items[0].artifact_id).toBe('art-ok');
  expect(refreshCount).toBe(1);
  expect(xhrs).toHaveLength(2);
  expect(xhrs[0].url).toBe('/vis-backend/api/artifacts');
  expect(xhrs[0].headers).toMatchObject({'X-VIS-Context':'ctx-up','X-CSRF-Token':'csrf-old'});
  expect(xhrs[1].headers).toMatchObject({'X-VIS-Context':'ctx-up','X-CSRF-Token':'csrf-refreshed'});
  expect(progress.map(p=>[p.percent,p.phase])).toEqual([[50,'uploading'],[40,'uploading'],[99,'processing'],[99,'processing']]);

  // 取消在途上传：直接中断 XHR，不触发 refresh-token
  const controller=new AbortController();
  const cancelling=vis.upload([new File(['mesh'],'cancel.vtp')],controller.signal,{onProgress:()=>{}});
  controller.abort();
  await expect(cancelling).rejects.toMatchObject({name:'AbortError'});
  expect(xhrs[2].aborted).toBe(true);
  expect(refreshCount).toBe(1);
 });
});
