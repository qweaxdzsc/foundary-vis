// @vitest-environment jsdom
/** 实际React输出查询生命周期：网络使用边界替身，不重放输出写入。 */
import {act} from 'react';
import {createRoot,type Root} from 'react-dom/client';
import {afterEach,beforeEach,describe,expect,it,vi,type Mock} from 'vitest';
vi.mock('../src/render/RenderViewport',()=>({RenderViewport:()=>null}));
vi.mock('../src/file-browser/ServerFileBrowser',()=>({ServerFileBrowser:()=>null}));
import {useExportPolling} from '../src/workbench/Workbench';
import {VisError,type VisClient} from '../src/api/client';
import type {ExportJob} from '../src/api/types';
const task=(id='a',status:ExportJob['status']='running'):ExportJob=>({visualization_id:'v',export_id:id,content_hash:'fixed',revision:1,status,format:'csv',files:[]});
const deferred=()=>{let resolve!:(value:ExportJob)=>void;return {promise:new Promise<ExportJob>(yes=>{resolve=yes;}),resolve};};
let root:Root,host:HTMLDivElement,client:VisClient,received:Mock<(job:ExportJob)=>void>,ready:Mock<(job:ExportJob)=>void>,failed:Mock<(message:string)=>void>;
/** 宿主组件使用与正式工作台相同的轮询hook与显式恢复按钮。 */
function Harness({job}:{job:ExportJob|null}){const result=useExportPolling(client,job,received,ready,failed);return <>{result.error&&<p role="alert">{result.error}</p>}{result.canRetry&&<button onClick={result.retry}>重新查询输出状态</button>}</>;}
async function show(job:ExportJob|null=task()){await act(async()=>root.render(<Harness job={job}/>));}
async function tick(ms:number){await act(async()=>vi.advanceTimersByTimeAsync(ms));}
beforeEach(()=>{(globalThis as any).IS_REACT_ACT_ENVIRONMENT=true;vi.useFakeTimers();host=document.createElement('div');document.body.append(host);root=createRoot(host);received=vi.fn();ready=vi.fn();failed=vi.fn();client={exportState:vi.fn(),export:vi.fn()} as unknown as VisClient;});
afterEach(async()=>{await act(async()=>root.unmount());host.remove();vi.useRealTimers();});
describe('输出状态只读恢复',()=>{
 it('瞬时网络失败可见且自动恢复成功，从不重发export POST',async()=>{vi.mocked(client.exportState).mockRejectedValueOnce(new TypeError('network lost')).mockResolvedValueOnce(task('a','succeeded'));await show();await tick(500);expect(host.textContent).toContain('network lost');expect(host.textContent).toContain('正在重新查询');await tick(1000);expect(ready).toHaveBeenCalledExactlyOnceWith(task('a','succeeded'));expect(host.querySelector('[role="alert"]')).toBeNull();expect(client.export).not.toHaveBeenCalled();await tick(30000);expect(client.exportState).toHaveBeenCalledTimes(2);});
 it('502/503/504有限三次后暂停，可显式恢复已有任务而不创建新任务',async()=>{vi.mocked(client.exportState).mockRejectedValueOnce(new VisError('upstream 502',502)).mockRejectedValueOnce(new VisError('upstream 503',503)).mockRejectedValueOnce(new VisError('upstream 504',504)).mockResolvedValueOnce(task('a','succeeded'));await show();await tick(3500);expect(client.exportState).toHaveBeenCalledTimes(3);expect(host.textContent).toContain('查询已暂停');await tick(30000);expect(client.exportState).toHaveBeenCalledTimes(3);await act(async()=>host.querySelector('button')!.click());await tick(500);expect(ready).toHaveBeenCalledOnce();expect(client.export).not.toHaveBeenCalled();});
 it.each([401,403,404])('%s身份/权限错误立即停，不自动重试或提供盲重试',async status=>{vi.mocked(client.exportState).mockRejectedValue(new VisError('身份失效',status));await show();await tick(500);await tick(60000);expect(client.exportState).toHaveBeenCalledOnce();expect(host.textContent).toContain('身份失效');expect(host.querySelector('button')).toBeNull();expect(client.export).not.toHaveBeenCalled();});
 it('在途查询不重叠，15秒超时abort后只读恢复',async()=>{const pending=deferred();let signal:AbortSignal|undefined;vi.mocked(client.exportState).mockImplementationOnce(async(_asset,_job,receivedSignal)=>{signal=receivedSignal;return pending.promise;}).mockResolvedValueOnce(task('a','succeeded'));await show();await tick(500);await tick(14999);expect(client.exportState).toHaveBeenCalledOnce();expect(signal?.aborted).toBe(false);await tick(1);expect(signal?.aborted).toBe(true);expect(host.textContent).toContain('超过15秒');await tick(1000);expect(ready).toHaveBeenCalledOnce();await act(async()=>pending.resolve(task('a','failed')));expect(failed).not.toHaveBeenCalled();expect(client.export).not.toHaveBeenCalled();});
 it('换job取消旧请求，迟到成功不能替换新job或通知宿主',async()=>{const old=deferred();let signal:AbortSignal|undefined;vi.mocked(client.exportState).mockImplementationOnce(async(_asset,_job,s)=>{signal=s;return old.promise;}).mockResolvedValueOnce(task('b','succeeded'));await show();await tick(500);await show(task('b'));expect(signal?.aborted).toBe(true);await act(async()=>old.resolve(task('a','succeeded')));expect(ready).not.toHaveBeenCalled();await tick(500);expect(received).toHaveBeenCalledExactlyOnceWith(task('b','succeeded'));expect(ready).toHaveBeenCalledExactlyOnceWith(task('b','succeeded'));});
 it('卸载取消请求，晚到回执不写状态或通知',async()=>{const old=deferred();let signal:AbortSignal|undefined;vi.mocked(client.exportState).mockImplementationOnce(async(_asset,_job,s)=>{signal=s;return old.promise;});await show();await tick(500);await act(async()=>root.unmount());root=createRoot(host);expect(signal?.aborted).toBe(true);await act(async()=>old.resolve(task('a','succeeded')));expect(received).not.toHaveBeenCalled();expect(ready).not.toHaveBeenCalled();await tick(30000);expect(client.exportState).toHaveBeenCalledOnce();});
});
