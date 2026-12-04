/** 独立入口显式选择模式或保存配置；新会话默认无案例。 */
import {useEffect,useState} from 'react';
import type {VisClient} from '../api/client';
import type {Asset,Spec,ViewMode} from '../api/types';
import {VisWorkbench} from './Workbench';
import {LauncherMark} from './WorkbenchChrome';
/** 入口只创建或重开工作台，不内置科学数据。 */
export function Launcher({client}:{client:VisClient}){
 const [mode,setMode]=useState<ViewMode>('local'),[assets,setAssets]=useState<Asset[]>([]),[selected,setSelected]=useState(''),[started,setStarted]=useState(false),[initialSpec,setSpec]=useState<Spec>(),[initialAsset,setAsset]=useState<Asset>(),[error,setError]=useState(''),[ready,setReady]=useState(false);
 useEffect(()=>{let disposed=false;client.initialize().then(()=>client.assets()).then(value=>{if(!disposed){setAssets(value.items.filter(x=>x.kind==='phys_field'));setReady(true);const params=new URLSearchParams(location.search);if(params.get('asset')){setSelected(params.get('asset')!);if(params.get('auto'))void start(params.get('asset')!);}}}).catch(exc=>{if(!disposed)setError(exc.message);});return()=>{disposed=true;};},[client]);
 /** 先读取固定修订再创建会话，失败保持入口可重试。 */
 async function start(assetId=selected){try{setError('');if(assetId){const value=await client.asset(assetId);if(!value.spec)throw new Error('保存配置缺少spec');setSpec(value.spec);setAsset(value);}setStarted(true);}catch(exc){setError((exc as Error).message);}}
 if(started)return <VisWorkbench client={client} initialViewMode={mode} initialSpec={initialSpec} initialAsset={initialAsset}/>;
 return <main className="vis-launcher"><LauncherMark/><h1>三维物理场可视化</h1><p className="vis-launcher-description">从服务器结果、上传文件或显式案例开始，创建你的可视化工作区。</p><div className="vis-launcher-fields"><label>渲染模式<select aria-label="渲染模式" value={mode} onChange={e=>setMode(e.target.value as ViewMode)}><option value="local">LocalView 浏览器本地渲染</option><option value="remote">RemoteView 服务器远程渲染</option></select></label><label>打开保存配置<select aria-label="打开保存配置" value={selected} onChange={e=>setSelected(e.target.value)}><option value="">新建空工作台</option>{assets.map(a=><option key={a.visualization_id} value={a.visualization_id}>{a.name} · r{a.revision}</option>)}</select></label><p className="vis-launcher-mode-note">{mode==='local'?'LocalView · 浏览器本地交互渲染':'RemoteView · 服务器远程交互渲染'}</p></div><button className="vis-launcher-open" disabled={!ready} onClick={()=>void start()}>打开工作台</button>{error&&<p role="alert">{error}</p>}</main>;
}
