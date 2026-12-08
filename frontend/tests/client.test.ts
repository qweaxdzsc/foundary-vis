/** 传输契约验证真实请求编码，不用mock结果冒充科学计算验收。 */
import {describe,it,expect,vi} from 'vitest';
import {createVisClient,VisError,xhrFormUpload,type UploadProgress} from '../src/api/client';
const reply=(value:unknown,status=200)=>new Response(JSON.stringify(value),{status,headers:{'Content-Type':'application/json'}});
describe('统一HTTP契约',()=>{
 it('工具栏屏障等待在途相机帧，失败后仍可继续其他业务命令',async()=>{const client=createVisClient({baseUrl:'',contextId:'c'});let finish!:()=>void;const frame=new Promise<void>(resolve=>{finish=resolve;});expect(client.trackRendering(frame)).toBe(frame);let settled=false;const barrier=client.settleRendering().then(()=>{settled=true;});await Promise.resolve();expect(settled).toBe(false);finish();await barrier;expect(settled).toBe(true);const failed=Promise.reject(new Error('camera disconnected'));client.trackRendering(failed);await expect(client.settleRendering()).resolves.toBeUndefined();await expect(client.settleRendering()).resolves.toBeUndefined();});
 it('保留网关前缀，上下文授权和精确v2命令身份',async()=>{const transport=vi.fn(async()=>reply({snapshot:{},result:{accepted:true}}));const client=createVisClient({baseUrl:'https://vis.test/gateway/',contextId:'用户 /甲',transport});await client.command('session /1',{operation:'time',value:2},9,'intent-a');expect(transport).toHaveBeenCalledTimes(1);const [url,init]=transport.mock.calls[0] as unknown as [string,RequestInit];expect(url).toBe('https://vis.test/gateway/api/phys/sessions/session%20%2F1/commands');expect(init.credentials).toBe('same-origin');expect(JSON.parse(init.body as string)).toEqual({context_id:'用户 /甲',protocol_version:2,request_id:'intent-a',expected_scene_revision:9,command:{operation:'time',value:2}});});
 it('不因未知网络结果重放有副作用请求',async()=>{const transport=vi.fn(async()=>{throw new TypeError('network lost');});const client=createVisClient({baseUrl:'',contextId:'c',transport});await expect(client.command('s',{operation:'object_delete',id:'o'})).rejects.toThrow('network lost');expect(transport).toHaveBeenCalledTimes(1);});
 it('保留真实403错误code与request_id',async()=>{const transport=vi.fn(async()=>reply({error:{code:'ROOT_DENIED',message:'禁止访问',request_id:'req-7'}},403));const client=createVisClient({baseUrl:'',contextId:'c',transport});try{await client.files('no');throw new Error('unexpected success');}catch(error){expect(error).toBeInstanceOf(VisError);expect(error).toMatchObject({status:403,code:'ROOT_DENIED',requestId:'req-7',message:'禁止访问'});}});
 it('只读query与来源原路径请求保留context，不混命令通道',async()=>{const transport=vi.fn(async()=>reply({}));const client=createVisClient({baseUrl:'/vis',contextId:'c',transport});await client.query('s',{operation:'probe',input:'o',positions:[[.5,.25,0]]});await client.openServerFile('s',{root_id:'nas',path:'results/a.vtk',block:2});expect(transport.mock.calls.map(call=>(call as unknown as [string])[0])).toEqual(['/vis/api/phys/sessions/s/queries','/vis/api/phys/sessions/s/files']);const body=JSON.parse((transport.mock.calls[1] as unknown as [string,RequestInit])[1].body as string);expect(body).toEqual({context_id:'c',root_id:'nas',path:'results/a.vtk',block:2});expect(JSON.stringify(body)).not.toContain('absolute_path');});
 it('导出下载身份固定至所存修订任务',()=>{const client=createVisClient({baseUrl:'https://vis.test/prefix',contextId:'c /1'});expect(client.downloadUrl({visualization_id:'v1',export_id:'e7',revision:3,content_hash:'fixed-content',status:'succeeded',format:'png',files:[]},'a b.png')).toBe('https://vis.test/prefix/api/visualizations/v1/exports/e7/files/a%20b.png?context_id=c%20%2F1');});
 it('缺少context才在同部署前缀bootstrap，已有但失效context不能回落到默认用户',async()=>{const transport=vi.fn(async(url:string)=>url.endsWith('/api/bootstrap')?reply({context_id:'issued'}):reply({context_id:'issued'}));const fresh=createVisClient({baseUrl:'https://vis.test/prefix/',transport});expect(await fresh.initialize()).toBe('issued');expect(transport.mock.calls.map(([url])=>url)).toEqual(['https://vis.test/prefix/api/bootstrap','https://vis.test/prefix/api/contexts/issued']);const rejected=vi.fn(async()=>reply({error:{code:'CONTEXT_DENIED',message:'已失效'}},403));const explicit=createVisClient({baseUrl:'/prefix',contextId:'expired',transport:rejected});await expect(explicit.initialize()).rejects.toMatchObject({code:'CONTEXT_DENIED',status:403});expect(rejected).toHaveBeenCalledTimes(1);expect(rejected.mock.calls[0]).toEqual(['/prefix/api/contexts/expired',expect.anything()]);expect(explicit.contextId).toBe('expired');});
 it('事件WS地址保持HTTPS与相对代理前缀和context，不复用HTTP scheme',()=>{const client=createVisClient({baseUrl:'https://vis.test/prefix/',contextId:'context /x'});expect(client.eventsUrl('sid /1')).toBe('wss://vis.test/prefix/api/phys/sessions/sid%20%2F1/events?context_id=context%20%2Fx');});
 it('修订冲突保留code和请求身份，客户端不擅自覆盖再提交',async()=>{const transport=vi.fn(async()=>reply({request_id:'intent-409',error:{code:'REVISION_CONFLICT',message:'修订已变更'}},409));const client=createVisClient({baseUrl:'',contextId:'c',transport});await expect(client.command('s',{operation:'time',value:2},1,'intent-409')).rejects.toMatchObject({status:409,code:'REVISION_CONFLICT',requestId:'intent-409'});expect(transport).toHaveBeenCalledOnce();});

 it('登录授权类错误代码显示中文提示，原代码保留在code',async()=>{const cases:Array<[number,string,string]>=[[401,'vis_control_access_denied','你的账号已在其他地方登录或登录已过期，请刷新后重新登录'],[403,'vis_control_access_denied','你没有这个项目或任务的访问权限'],[401,'vis_login_required','登录已失效，请刷新后重新登录'],[503,'vis_control_unavailable','暂时连不上账号服务，请稍后重试']];for(const [status,code,message] of cases){const client=createVisClient({baseUrl:'',contextId:'c',transport:async()=>reply({detail:code},status)});await expect(client.capabilities()).rejects.toMatchObject({status,code,message});}const other=createVisClient({baseUrl:'',contextId:'c',transport:async()=>reply({detail:'something_else'},400)});await expect(other.capabilities()).rejects.toMatchObject({message:'something_else'});});

 it('uploadTransport 与 xhrFormUpload 传递字节级进度、阶段切换、AbortSignal 与统一错误解析',async()=>{
  const instances:any[]=[];
  class FakeXHR {
   method='';url='';withCredentials=false;headers:Record<string,string>={};
   status=0;statusText='';responseText='';body:any=null;aborted=false;
   upload:{onprogress?:(e:any)=>void;onload?:()=>void}={};
   onload?:()=>void;onerror?:()=>void;onabort?:()=>void;
   open(method:string,url:string){this.method=method;this.url=url;}
   setRequestHeader(name:string,value:string){this.headers[name]=value;}
   getResponseHeader(){return 'application/json';}
   send(body:any){this.body=body;instances.push(this);}
   abort(){this.aborted=true;this.onabort?.();}
  }
  const origXhr=(globalThis as any).XMLHttpRequest;
  (globalThis as any).XMLHttpRequest=FakeXHR;
  try{
   const events:UploadProgress[]=[];
   const client=createVisClient({
    baseUrl:'/vis-backend',
    contextId:'ctx /1',
    transport:vi.fn(async()=>{throw new Error('upload should use uploadTransport');}),
    uploadTransport:(url,init)=>xhrFormUpload(url,{...init,headers:{...init.headers,'X-CSRF-Token':'tok-1'}}),
   });
   const pending=client.upload([new File(['abc'],'demo.vtp')],undefined,{onProgress:p=>events.push(p)});
   expect(instances).toHaveLength(1);
   const xhr=instances[0];
   expect(xhr.method).toBe('POST');
   expect(xhr.url).toBe('/vis-backend/api/artifacts');
   expect(xhr.withCredentials).toBe(true);
   expect(xhr.headers).toEqual({'X-VIS-Context':'ctx%20%2F1','X-CSRF-Token':'tok-1'});
   xhr.upload.onprogress?.({lengthComputable:true,loaded:250,total:1000});
   xhr.upload.onprogress?.({lengthComputable:true,loaded:1000,total:1000});
   xhr.upload.onload?.();
   xhr.status=201;xhr.responseText=JSON.stringify({items:[{artifact_id:'art-1'}]});
   xhr.onload?.();
   await expect(pending).resolves.toEqual({items:[{artifact_id:'art-1'}]});
   expect(events).toEqual([
    {loaded:250,total:1000,percent:25,phase:'uploading'},
    {loaded:1000,total:1000,percent:99,phase:'processing'},
    {loaded:1000,total:1000,percent:99,phase:'processing'},
   ]);

   // AbortSignal 立即中断在途 XHR 并拒绝为 AbortError
   const controller=new AbortController();
   const cancelling=client.upload([new File(['abc'],'cancel.vtp')],controller.signal,{onProgress:()=>{}});
   expect(instances).toHaveLength(2);
   controller.abort();
   expect(instances[1].aborted).toBe(true);
   await expect(cancelling).rejects.toMatchObject({name:'AbortError'});

   // 服务端错误走统一的 VisError + authMessage 解析
   const failing=client.upload([new File(['abc'],'ro.vtp')],undefined,{onProgress:()=>{}});
   instances[2].status=403;instances[2].responseText=JSON.stringify({detail:'vis_write_forbidden'});
   instances[2].onload?.();
   await expect(failing).rejects.toMatchObject({status:403,code:'vis_write_forbidden',message:'当前任务为只读权限，无法上传文件或保存配置'});
  }finally{
   (globalThis as any).XMLHttpRequest=origXhr;
  }
 });
});
