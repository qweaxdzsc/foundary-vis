/** React挂载JupyterLab官方FileBrowser；完整路径定位仍由后端验证当前目录权限。 */
import {useEffect,useRef,useState} from 'react';
import type {VisClient} from '../api/client';
import type {DirectoryPage} from '../api/types';
import {createDirectoryConnector} from './connector';
type Located={root_id:string;directory:string;selection:{root_id:string;path:string}|null};
type BrowserWidget={dispose:()=>void;navigate:(directory:string,selection?:string)=>Promise<{root_id:string;path:string}|null>};
declare global {interface Window {PhysJupyterFiles?:{mount:(node:HTMLElement,adapter:any,root:string,onSelect:(item:any)=>void,onError:(message:string)=>void)=>BrowserWidget}}}
let loading:Promise<void>|undefined;
/** 载入固定版本的官方widget；宿主可显式指定静态资源地址。 */
function loadAssets(base:string){if(window.PhysJupyterFiles)return Promise.resolve();if(!loading)loading=new Promise((resolve,reject)=>{const css=document.createElement('link');css.rel='stylesheet';css.href=new URL('file-browser.css',base).href;document.head.appendChild(css);const script=document.createElement('script');script.src=new URL('file-browser.js',base).href;script.onload=()=>resolve();script.onerror=()=>{loading=undefined;reject(new Error('官方文件浏览组件资源加载失败'));};document.head.appendChild(script);});return loading;}
/** 外层地址框只导航官方目录组件；选择/打开继续使用授权根与相对路径。 */
export function ServerFileBrowser({client,onSelect,assetsUrl}:{client:VisClient;onSelect:(item:{root_id:string;path:string}|null)=>void;assetsUrl?:string}){
 const node=useRef<HTMLDivElement>(null),widget=useRef<BrowserWidget|null>(null),generation=useRef(0),pending=useRef<AbortController|null>(null);
 const [initial,setInitial]=useState<DirectoryPage|null>(null),[root,setRoot]=useState(''),[error,setError]=useState(''),[location,setLocation]=useState(''),[destination,setDestination]=useState<Located|null>(null),[busy,setBusy]=useState(false);
 const adapter=useRef<ReturnType<typeof createDirectoryConnector>|null>(null),onSelectRef=useRef(onSelect);onSelectRef.current=onSelect;
 useEffect(()=>{const abort=new AbortController();client.files('','',0,abort.signal).then(async value=>{await loadAssets(new URL(assetsUrl||(import.meta.env.DEV?'/vendor/jupyterlab/':'vendor/jupyterlab/'),document.baseURI).href);if(abort.signal.aborted)return;adapter.current=createDirectoryConnector((r,p,o)=>client.files(r,p,o,abort.signal),value);setInitial(value);setRoot(value.root_id);}).catch(exc=>{if(!abort.signal.aborted)setError(exc.message);});return()=>{abort.abort();pending.current?.abort();generation.current++;};},[client,assetsUrl]);
 useEffect(()=>{onSelectRef.current(null);if(!root||!adapter.current||!node.current||!window.PhysJupyterFiles)return;const mounted=window.PhysJupyterFiles.mount(node.current,adapter.current,root,item=>onSelectRef.current(item),setError);widget.current=mounted;return()=>{widget.current=null;mounted.dispose();};},[root,initial]);
 useEffect(()=>{const mounted=widget.current;if(!destination||destination.root_id!==root||!mounted)return;let canceled=false;const serial=generation.current;void mounted.navigate(destination.directory,destination.selection?.path).then(item=>{if(!canceled&&serial===generation.current)onSelectRef.current(item);}).catch(exc=>{if(!canceled){onSelectRef.current(null);setError(exc.message);}});return()=>{canceled=true;};},[destination,root,initial]);
 /** 迟到的地址解析不能覆盖用户新输入或切根后的选择。 */
 async function locate(){const serial=++generation.current;pending.current?.abort();const abort=new AbortController();pending.current=abort;setBusy(true);setError('');onSelectRef.current(null);try{const value=await client.locateFile(location,abort.signal);if(serial!==generation.current)return;setRoot(value.root_id);setDestination(value);}catch(exc){if(!abort.signal.aborted&&serial===generation.current)setError((exc as Error).message);}finally{if(serial===generation.current)setBusy(false);}}
 /** 改地址立即撤销旧选择，避免打开旧文件。 */
 function resetLocation(){generation.current++;pending.current?.abort();setBusy(false);setDestination(null);onSelectRef.current(null);}
 return <section aria-label="授权服务器文件"><p>用户：{initial?(initial.username||'本机用户'):'正在获取'} · 路径属于VIS服务器；未配置目录限制时可浏览系统可读目录</p>
 {initial&&<><label>允许目录<select aria-label="允许目录" value={root} onChange={event=>{resetLocation();setRoot(event.target.value);}}>{initial.roots.map(value=><option value={value.value} key={value.value}>{value.text}</option>)}</select></label>
 <div className="vis-server-location"><label>文件或目录路径<input aria-label="文件或目录路径" type="text" placeholder="粘贴服务器上的完整路径，然后定位" value={location} onChange={event=>{resetLocation();setLocation(event.target.value);}} onKeyDown={event=>{if(event.key==='Enter'){event.preventDefault();void locate();}}}/></label><button disabled={busy||!location.trim()||!initial.roots.length} onClick={()=>void locate()}>{busy?'正在定位…':'定位路径'}</button></div></>}
 {initial&&!initial.roots.length&&<p>本次用户没有获授权的浏览目录。</p>}{error&&<p role="alert">{error}</p>}<div ref={node} className="phys-jupyter vis-file-browser"/></section>;
}
