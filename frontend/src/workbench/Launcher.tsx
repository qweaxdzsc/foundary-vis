/** 独立入口显式选择继续任务工作区、新建空工作台或打开历史保存配置。 */
import {useEffect,useState} from 'react';
import type {VisClient} from '../api/client';
import type {Asset,Spec,TaskWorkspaceInfo,ViewMode} from '../api/types';
import {VisWorkbench} from './Workbench';
import {LauncherMark} from './WorkbenchChrome';

const TASK_WORKSPACE_OPTION='__task_workspace__';

/** 入口只创建或重开工作台，优先引导继续 OSS 上当前任务已保存的共享工作区。 */
export function Launcher({client}:{client:VisClient}){
 const [mode,setMode]=useState<ViewMode>('local');
 const [assets,setAssets]=useState<Asset[]>([]);
 const [taskWorkspace,setTaskWorkspace]=useState<TaskWorkspaceInfo|null>(null);
 const [selected,setSelected]=useState('');
 const [started,setStarted]=useState(false);
 const [initialSpec,setSpec]=useState<Spec>();
 const [initialAsset,setAsset]=useState<Asset>();
 const [restoreTaskWorkspace,setRestoreTaskWorkspace]=useState(true);
 const [error,setError]=useState('');
 const [ready,setReady]=useState(false);

 useEffect(()=>{
  let disposed=false;
  client.initialize()
   .then(()=>Promise.all([
    client.assets(),
    typeof client.taskWorkspace==='function'?client.taskWorkspace().catch(()=>null):Promise.resolve(null),
   ]))
   .then(([assetRes,wsInfo])=>{
    if(disposed)return;
    setAssets(assetRes.items.filter(x=>x.kind==='phys_field'));
    setTaskWorkspace(wsInfo);
    setReady(true);
    const params=new URLSearchParams(location.search);
    if(params.get('asset')){
     setSelected(params.get('asset')!);
     if(params.get('auto'))void start(params.get('asset')!,wsInfo);
    }else if(wsInfo?.exists){
     setSelected(TASK_WORKSPACE_OPTION);
    }
   })
   .catch(exc=>{if(!disposed)setError(exc.message);});
  return()=>{disposed=true;};
 },[client]);

 /** 先读取固定修订或准备恢复任务工作区，失败保持入口可重试。 */
 async function start(choice=selected,wsInfo=taskWorkspace){
  try{
   setError('');
   if(choice===TASK_WORKSPACE_OPTION){
    setSpec(undefined);setAsset(undefined);setRestoreTaskWorkspace(true);setStarted(true);
    return;
   }
   if(choice){
    const value=await client.asset(choice);
    if(!value.spec)throw new Error('保存配置缺少spec');
    setSpec(value.spec);setAsset(value);setRestoreTaskWorkspace(false);setStarted(true);
    return;
   }
   // 未选已有配置：若任务尚未保存过工作区则绑定任务持久化，若已有工作区但用户显式选「新建空工作台」则空启动
   setSpec(undefined);setAsset(undefined);setRestoreTaskWorkspace(!wsInfo?.exists);setStarted(true);
  }catch(exc){setError((exc as Error).message);}
 }

 if(started){
  return <VisWorkbench client={client} session={{ownership:'owned',restoreTaskWorkspace,clientSource:'standalone'}} initialViewMode={mode} initialSpec={initialSpec} initialAsset={initialAsset}/>;
 }

 const holder=taskWorkspace?.lock?.locked?(taskWorkspace.lock.holder_username||taskWorkspace.lock.holder_user_id||'其他成员'):'';
 return <main className="vis-launcher">
  <LauncherMark/>
  <h1>三维物理场可视化</h1>
  <p className="vis-launcher-description">从任务已保存工作区、服务器结果、上传文件或显式案例开始，进入可视化工作区。</p>
  {taskWorkspace?.exists&&<div className="vis-launcher-workspace" role="status">
   <strong>已检测到任务工作区 · r{taskWorkspace.latest_revision}</strong>
   <span>{taskWorkspace.source_count} 个三维来源 · {taskWorkspace.data_asset_count} 个数据/媒体资产{taskWorkspace.updated_by?` · 最近保存：${taskWorkspace.updated_by}`:''}</span>
   {holder&&<span className="vis-launcher-lock-hint">当前由 {holder} 正在编辑（进入后可自由旋转浏览或按需接管编辑）</span>}
  </div>}
  <div className="vis-launcher-fields">
   <label>渲染模式<select aria-label="渲染模式" value={mode} onChange={e=>setMode(e.target.value as ViewMode)}><option value="local">LocalView 浏览器本地渲染</option><option value="remote">RemoteView 服务器远程渲染</option></select></label>
   <label>打开工作区或保存配置<select aria-label="打开保存配置" value={selected} onChange={e=>setSelected(e.target.value)}>
    {taskWorkspace?.exists&&<option value={TASK_WORKSPACE_OPTION}>继续任务上次工作区 · r{taskWorkspace.latest_revision}</option>}
    <option value="">新建空工作台</option>
    {assets.map(a=><option key={a.visualization_id} value={a.visualization_id}>{a.name} · r{a.revision}</option>)}
   </select></label>
   <p className="vis-launcher-mode-note">{mode==='local'?'LocalView · 浏览器本地交互渲染':'RemoteView · 服务器远程交互渲染'}</p>
  </div>
  <button className="vis-launcher-open" disabled={!ready} onClick={()=>void start()}>{selected===TASK_WORKSPACE_OPTION?'继续任务工作区':'打开工作台'}</button>
  {error&&<p role="alert">{error}</p>}
 </main>;
}
