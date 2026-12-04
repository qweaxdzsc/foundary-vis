/** 示例宿主不安装Python，通过可替换transport和同一React包嵌入工作台。 */
import {useMemo,useState} from 'react';
import {createVisClient,VisWorkbench,type ExportJob,type Transport} from '@foundry/vis';
import '@foundry/vis/style.css';
import {changeSlice,insertClip,saveAndExport} from './analysis';
/** 浏览器身份由宿主现有认证负责；示例不内置token或私有服务地址。 */
export function App({baseUrl,contextId,borrowedSessionId}:{baseUrl:string;contextId:string;borrowedSessionId?:string}){const [visible,setVisible]=useState(true),[mounted,setMounted]=useState(true);const [sessionId,setSession]=useState(''),[result,setResult]=useState(''),[files,setFiles]=useState<{name:string;url:string}[]>([]);
 const client=useMemo(()=>{const transport:Transport=async(url,init)=>{const headers=new Headers(init?.headers);headers.set('X-VIS-Host','package-example');return fetch(url,{...init,headers,credentials:'same-origin'});};return createVisClient({baseUrl,contextId,transport});},[baseUrl,contextId]);
 /** 扩展按钮保持业务失败可见，成功后工作台通过事件通知回读同一权威会话。 */
 async function perform(action:()=>Promise<unknown>){try{setResult('处理中');await action();setResult('实际后端调用完成');}catch(error){setResult((error as Error).message);}}
 function exported(job:ExportJob){setFiles(job.files.map(file=>({name:file.name,url:client.downloadUrl(job,file.name)})));}
 return <><nav className="host-example"><button onClick={()=>{setMounted(value=>!value);setSession('');}}>{mounted?'卸载VIS':'挂载VIS'}</button><button disabled={!mounted} aria-pressed={visible} onClick={()=>setVisible(value=>!value)}>{visible?'隐藏VIS':'显示VIS'}</button><button disabled={!sessionId} onClick={()=>void perform(()=>changeSlice(client,sessionId))}>修改既有Slice参数</button><button disabled={!sessionId} onClick={()=>void perform(()=>insertClip(client,sessionId))}>插入既有Clip步骤</button><button disabled={!sessionId} onClick={()=>void perform(async()=>{const value=await saveAndExport(client,sessionId);setFiles(value.files);})}>保存并导出PNG</button><output>{result}</output>{files.map(file=><a key={file.name} href={file.url} download>{file.name}</a>)}</nav><div style={{display:visible?undefined:'none'}}>{mounted&&<VisWorkbench client={client} session={borrowedSessionId?{ownership:'borrowed',id:borrowedSessionId}:{ownership:'owned'}} visible={visible} onSessionReady={setSession} onExportReady={exported}/>}</div></>;}
