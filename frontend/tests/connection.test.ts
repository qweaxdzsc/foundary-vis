// @vitest-environment jsdom
/** 握手与远程订阅的异常注入：取消只关闭本连接，绝不发送退出共享服务的RPC。 */
import {beforeEach,afterEach,describe,it,expect,vi} from 'vitest';
const mocked=vi.hoisted(()=>({smartClass:null as any,connection:null as any,connect:vi.fn(),destroy:vi.fn(),unsubscribe:vi.fn(),connected:false,streamDelete:vi.fn(),model:null as any}));
vi.mock('@kitware/vtk.js/IO/Core/WSLinkClient',()=>({default:{setSmartConnectClass:(value:any)=>{mocked.smartClass=value;},newInstance:()=>mocked.connection}}));
vi.mock('wslink/src/SmartConnect',()=>({default:{extend:(api:any,model:any)=>{model.gc=[{destroy:mocked.destroy}];model.subscriptions=[{unsubscribe:mocked.unsubscribe}];mocked.model=model;api.connect=()=>{};}}}));
import {openRenderConnection,renderErrorText} from '../src/render/connection';
import {createVisClient} from '../src/api/client';
const client={url:()=>'/api'} as any,details={mode:'local',ws_url:'/render/ws',secret:'test-only-secret'} as any;
beforeEach(()=>{vi.clearAllMocks();mocked.connected=false;let smart:any;mocked.connection={connect:vi.fn((value:any)=>{smart=mocked.smartClass.newInstance(value);return mocked.connect();}),get:()=>({smartConnect:smart}),disconnect:vi.fn(),delete:vi.fn(),getConnection:()=>({getSession:()=>({call:vi.fn()})}),getImageStream:()=>({delete:mocked.streamDelete,get:()=>({connected:mocked.connected})}),onConnectionClose:vi.fn(),onConnectionError:vi.fn()};mocked.connect.mockResolvedValue(undefined);});
afterEach(()=>{vi.useRealTimers();});
describe('渲染连接异常与取消',()=>{
 it.each([
  ['https://vis.test/nested','/api/phys/view/c/s/ws','wss://vis.test/nested/api/phys/view/c/s/ws'],
  ['http://vis.test/nested/','api/phys/view/c/s/ws','ws://vis.test/nested/api/phys/view/c/s/ws'],
  ['/nested','/api/phys/view/c/s/ws','ws://localhost:3000/nested/api/phys/view/c/s/ws'],
  ['https://vis.test/nested','wss://render.test/render/ws','wss://render.test/render/ws'],
  ['https://vis.test/nested','https://render.test/render/ws','wss://render.test/render/ws'],
 ])('服务内渲染地址保留基址前缀且安全绝对地址不降级：%s %s',async(baseUrl,ws_url,expected)=>{
  const value=await openRenderConnection(createVisClient({baseUrl}),{...details,ws_url},vi.fn());
  expect(mocked.connection.connect).toHaveBeenCalledWith({sessionURL:expected,secret:details.secret});value.close();
 });
 it('尚未建立握手就取消，立即释放传输和订阅且不等待永远不完成的connect',async()=>{mocked.connect.mockReturnValue(new Promise(()=>{}));const controller=new AbortController(),pending=openRenderConnection(client,details,vi.fn(),controller.signal);controller.abort();await expect(pending).rejects.toMatchObject({name:'AbortError'});expect(mocked.destroy).toHaveBeenCalledExactlyOnceWith(-1);expect(mocked.unsubscribe).toHaveBeenCalledOnce();expect(mocked.connection.disconnect).toHaveBeenCalledExactlyOnceWith(-1);expect(mocked.connection.delete).toHaveBeenCalledOnce();});
 it('远程握手已完成而图像订阅迟迟未ready时也可取消',async()=>{const controller=new AbortController(),pending=openRenderConnection(client,{...details,mode:'remote'},vi.fn(),controller.signal);await Promise.resolve();await Promise.resolve();controller.abort();await expect(pending).rejects.toMatchObject({name:'AbortError'});expect(mocked.destroy).toHaveBeenCalledOnce();expect(mocked.streamDelete).toHaveBeenCalledOnce();});
 it('正常连接反复close仍只回收一次，不停止借用会话所在的服务',async()=>{const value=await openRenderConnection(client,details,vi.fn());value.close();value.close();expect(mocked.connection.disconnect).toHaveBeenCalledExactlyOnceWith(-1);expect(mocked.destroy).toHaveBeenCalledExactlyOnceWith(-1);expect(mocked.connection.delete).toHaveBeenCalledOnce();});
 it('连接拒绝保留原错误并释放已创建的socket',async()=>{mocked.connect.mockRejectedValueOnce(new Error('authentication rejected'));await expect(openRenderConnection(client,details,vi.fn())).rejects.toThrow('authentication rejected');expect(mocked.destroy).toHaveBeenCalledExactlyOnceWith(-1);expect(mocked.connection.delete).toHaveBeenCalledOnce();});
});
describe('渲染连接错误转中文',()=>{
 it.each([
  [{type:'error'},'渲染连接失败：可视化服务拒绝或中断了连接，请检查服务地址与访问来源后重新连接'],
  [{type:'close',code:1006,reason:''},'渲染连接失败：可视化服务拒绝或中断了连接（代码 1006），请检查服务地址与访问来源后重新连接'],
  [{},'渲染连接失败，请检查可视化服务后重新连接'],
  [null,'渲染连接失败，请检查可视化服务后重新连接'],
  [new Error('未收到远程渲染首帧，请重新连接'),'未收到远程渲染首帧，请重新连接'],
  [new Error('timeout'),'渲染连接失败：timeout'],
  [{message:{nested:true}},'渲染连接失败，请检查可视化服务后重新连接'],
 ])('任意错误都给出中文原因：%o',(value,expected)=>{const text=renderErrorText(value);expect(text).toBe(expected);expect(text).not.toContain('[object');});
});
