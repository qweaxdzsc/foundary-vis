/** 完整React物理场工作台：具名表单和统一业务接口替代旧PythonUI。 */
import {lazy,Suspense,useCallback,useEffect,useRef,useState} from 'react';
import {Box,Boxes,ChartLine,ChevronsLeft,ChevronsRight,ChevronUp,FileText,Film,Lock,Maximize2,Minimize2,Plus,X,CircleDot,ChartNoAxesCombined,ChevronDown,Columns2,Copy,Crosshair,Download,Eye,EyeOff,FolderOpen,Hand,Maximize,MousePointer2,Pause,Pin,Play,RefreshCw,Rewind,RotateCcw,Rows2,Search,SkipBack,SkipForward,Square,Tag,Trash2,ZoomIn,ArrowRight,MoreHorizontal,Pencil,RectangleHorizontal,LayoutPanelTop,Table2,Palette,Grid3x3,Image as ImageIcon,Axis3d,Check as CheckIcon} from 'lucide-react';
import {AnalysisTool,ToolButton,analysisIcon} from './WorkbenchChrome';
import {DataView,OverlayChart,MODE_LABEL,MODE_MAX,assetFits,defaultDataMode,formatLabel,isDataFile,type DataAsset,type DataMode,type DataWindow} from './DataView';
import {AssetInfoPanel} from './AssetInfoPanel';
import {assetTooltip,parseDataAssetMeta,parseSourceMeta,rootSourceOf} from './assetMeta';
import {UploadModal,type UploadOutcomeItem} from './UploadModal';
import {computeStageBoxes,layoutButtonInfos,resolveStageLayout,type StageLayoutMode} from './stageLayout';
import {ExamplePicker} from './ExamplePicker';
import {ResultSheet,toSheet} from './ResultSheet';
import {AllFeatures,Menu,PinnedTools,SidePanel,usePanels,usePins,useOutsideClose,type FeatureGroup} from './layout';
import type {ExampleItem,FormatCategory,VisClient} from '../api/client';
import type {Asset,Command,Data,ExportJob,Layer,Node,Snapshot,Spec,View,ViewMode,WorkspaceUiState} from '../api/types';
import {useVisSession,type SessionOptions} from '../session/useSession';
import {AutoSaveController,classifyFrontendOperation,type AutoSaveCategory,type AutoSaveStatus} from '../session/autoSave';
import {clearDraft,finishDraftView,visibilityReceipt,type VisibilityReceipt,type Draft} from '../session/state';
import type {CaptureSource} from '../render/capture';
import type {ProbeOverlayItem} from '../render/RenderViewport';
import {CameraLinks} from '../render/cameraLink';
import {ServerFileBrowser} from '../file-browser/ServerFileBrowser';
import {ParameterEditor,TOOL_LABELS,fieldKey,fieldValue} from './ParameterEditor';
import {DisplayEditor,hexRgb,rgbHex} from './DisplayEditor';
import {ChartView,ResultTable,formatNumber} from './ChartView';
import {ExportProgress} from './ExportProgress';
import {Dialog,NumberField,Row,SelectField,Check} from './controls';
import {splitForView,withSplitRatio,animationTimes,rangeIdentity} from './presentation';
import {startRecording,type Recording} from './recording';
import {useSystemTheme,type VisTheme} from './theme';
import {DEFAULT_SESSION_ASSET_LIMITS,parseSessionLimits,type SessionAssetLimits} from './limits';
// 首次连接时与服务端创建会话并行下载，空工作台优先获取工具栏和授权。
const loadViewport=()=>import('../render/RenderViewport');
const RenderViewport=lazy(()=>loadViewport().then(module=>({default:module.RenderViewport})));
/** 为指定三维视图构建权威 Probe 数值标注，数值直接来自后端 snapshot.probes。 */
function formatProbeValue(value:unknown):string{
 if(Array.isArray(value))return value.length===1?formatProbeValue(value[0]):value.map(item=>typeof item==='number'?formatNumber(item):String(item??'—')).join(', ');
 if(typeof value==='number')return formatNumber(value);
 return value===null||value===undefined?'缺失':String(value);
}
function buildViewProbes(spec:Spec,snapshot:Snapshot,viewId:number):ProbeOverlayItem[]{
 const probeRows=(snapshot.probes||{}) as Record<string,Data>;
 const missingSet=new Set(snapshot.missing||[]);
 return (spec.probes||[]).map(probe=>{
  const viewState=(probe.views?.[String(viewId)]||{}) as Data;
  const visible=Boolean(viewState.visible);
  const labelVisible=viewState.label!==false;
  const row=probeRows[probe.id];
  const values=(row?.fields||row?.values||{}) as Record<string,unknown>;
  const selected=(probe.fields&&probe.fields.length?probe.fields:Object.keys(values)) as string[];
  const lines:{label:string;value:string}[]=[];
  if(!row||!row.valid){
   lines.push({label:'状态',value:missingSet.has(probe.input)?'缺帧':'域外'});
  }else if(!selected.length){
   lines.push({label:'提示',value:'无选中物理量'});
  }else{
   const shortNames=selected.map(k=>k.includes(':')?k.slice(k.indexOf(':')+1):k);
   for(let i=0;i<selected.length;i++){
    const key=selected[i],shortName=shortNames[i];
    const label=shortNames.filter(n=>n===shortName).length>1?key:shortName;
    lines.push({label,value:formatProbeValue(values[key])});
   }
  }
  const pos=Array.isArray(probe.position)&&probe.position.length>=3?probe.position:[0,0,0];
  return {id:probe.id,name:probe.name||'Probe',position:[Number(pos[0]),Number(pos[1]),Number(pos[2])],lines,visible,labelVisible};
 });
}
export interface VisWorkbenchController {setFrameVisibility?:(visible:boolean)=>void;appendJobResults:(artifactIds:string[],requestId:string)=>Promise<unknown>;jobImportReceipt:(requestId:string)=>Promise<unknown>}
/** 工具栏默认固定的是全部分析工具；用户可在「全部功能」里增减。 */
/** 可新建的空白数据视图，顺序即菜单顺序。 */
const DATA_MODES:{mode:DataMode;icon:typeof Table2;hint:string}[]=[{mode:'table',icon:Table2,hint:'显示一个表格类文件或探针 / 线段结果'},{mode:'chart',icon:ChartLine,hint:'最多叠加 4 个表格类文件，比较多个样本'},{mode:'text',icon:FileText,hint:'显示一个文本文件'},{mode:'tensor',icon:Boxes,hint:'显示一个张量文件'},{mode:'image',icon:ImageIcon,hint:'独立图片视口：缩放、平移、旋转与多页查看'},{mode:'video',icon:Film,hint:'独立视频视口：进度拖动、倍速、循环与逐帧步进'}];
const ANALYSIS_PINS=Object.keys(TOOL_LABELS).filter(k=>k!=='surface').map(k=>`分析/${k}`);
export interface VisWorkbenchProps {connectionMessage?:string;onReconnect?:()=>void;sourceAccess?:boolean;sourceAccessError?:string;embedded?:boolean;onJobImport?:()=>void;jobImportLabel?:string;/** 作业中尚未导入的结果数，>0 时在作业导入入口显示「N 个可导入」。 */jobImportCount?:number;onDirtyChange?:(dirty:boolean)=>void;onControllerReady?:(controller:VisWorkbenchController|null)=>void;onAssetCountChange?:(count:number,limit:number)=>void;assetLimits?:Partial<SessionAssetLimits>;client:VisClient;session?:SessionOptions;initialViewMode?:ViewMode;initialSpec?:Spec;initialAsset?:Asset;fileBrowserAssetsUrl?:string;visible?:boolean;onExportReady?:(result:ExportJob)=>void;onSessionReady?:(id:string)=>void;
 /** 宿主界面的明暗；不传时独立运行跟随系统，嵌入时用亮色。 */
 theme?:VisTheme}
/** 未连接时仅提供空布局供React展示，不作为会话快照提交到服务端。 */
const emptyWorkspace:Snapshot={
 spec:{
  schema_version:2,kind:'phys_field',renderer:'local',
  sources:[],pipeline:[],probes:[],layers:[],
  views:[{id:0,name:'RenderView1',type:'render',axes:true,shadows:false}],
  layout:{view:0},link_groups:[],
 },
 datasets:{},times:[],source_times:{},missing:[],seed_surfaces:[],
};
/** 逻辑三维来源计数：同一 .vtm 展开的多个子块共用 ref.asset_id + revision，合并计 1 个会话配额。 */
function logicalSourceCount(sources:Data[]|undefined):number{
 if(!sources?.length)return 0;
 const keys=new Set<string>();
 for(const source of sources){
  const ref=source?.ref;
  keys.add(ref?.asset_id?`${ref.asset_id}:${ref.revision||''}:${ref.member||''}`:`id:${source?.id}`);
 }
 return keys.size;
}
const COMPOSITE_UPLOAD_EXTS=new Set(['.pvd','.vtm','.pvtu','.pvtp','.pvti','.pvtr','.pvts']);
/** 稳定JSON比较只用于客户端未保存提示，服务端仍执行修订校验。 */
function canonical(value:any):string{if(Array.isArray(value))return '['+value.map(canonical).join(',')+']';if(value&&typeof value==='object')return '{'+Object.keys(value).sort().map(k=>JSON.stringify(k)+':'+canonical(value[k])).join(',')+'}';return JSON.stringify(value);}
/** 计算布局叶子的相对位置，仅负责显示已经验证的分割树。 */
export function layoutFrames(tree:Data,box=[0,0,1,1]):Record<number,number[]>{if(tree.view!==undefined)return {[tree.view]:box};if(!tree.children)return {};const ratio=tree.ratio??.5,[x,y,w,h]=box;const horizontal=(tree.direction||tree.axis)==='horizontal';const a=horizontal?[x,y,w*ratio,h]:[x,y,w,h*ratio],b=horizontal?[x+w*ratio,y,w*(1-ratio),h]:[x,y+h*ratio,w,h*(1-ratio)];return {...layoutFrames(tree.children[0],a),...layoutFrames(tree.children[1],b)};}
/** UI重新应用时清理旧版取样清单，并把符号缩放档位转换为已有后端参数。 */
export function appliedParameters(node:Node):Data{const parameters:Data=structuredClone(node.parameters||{});if(node.type==='plot_over_line')parameters.fields=[];if(node.type==='contour'){parameters.levels={mode:'automatic',count:parameters.levels?.count??10,range:parameters.levels?.range??null};delete parameters.values;}if(node.type==='glyph'){parameters.shape={type:parameters.shape?.type||'arrow'};if(parameters.scale_mode==='scalar'&&fieldKey(parameters.scale_field)===fieldKey(parameters.field)){parameters.scale_mode='vector';delete parameters.scale_field;}}return parameters;}
/** 只读输出查询可恢复；每次等待结束才发下一次，绝不重放创建输出请求。 */
export function useExportPolling(client:VisClient,job:ExportJob|null,onJob:(job:ExportJob)=>void,onReady:(job:ExportJob)=>void,onFailed:(message:string)=>void){
 const [error,setError]=useState(''),[canRetry,setCanRetry]=useState(false),[retry,setRetry]=useState(0);
 const callbacks=useRef({onJob,onReady,onFailed});callbacks.current={onJob,onReady,onFailed};
 const pending=!!job&&['queued','running'].includes(job.status);
 useEffect(()=>{
  setError('');setCanRetry(false);if(!job||!pending)return;
  let stopped=false,failures=0,timer:ReturnType<typeof setTimeout>|undefined,deadline:ReturnType<typeof setTimeout>|undefined,controller:AbortController|undefined;
  const {visualization_id,export_id}=job;
  /** 有限自动恢复只作用于只读GET；鉴权和身份失效必须停下交给用户。 */
  async function poll(){
   controller=new AbortController();
   try{
    const timeout=new Promise<never>((_,reject)=>{deadline=setTimeout(()=>{controller?.abort();const failure=new Error('输出状态查询超过15秒');failure.name='TimeoutError';reject(failure);},15000);});
    const value=await Promise.race([client.exportState(visualization_id,export_id,controller.signal),timeout]);clearTimeout(deadline);
    if(stopped)return;failures=0;setError('');setCanRetry(false);callbacks.current.onJob(value);
    if(value.status==='succeeded')callbacks.current.onReady(value);
    else if(value.status==='failed')callbacks.current.onFailed(value.error||'输出失败');
    else if(['queued','running'].includes(value.status))timer=setTimeout(poll,500);
   }catch(caught){
    clearTimeout(deadline);if(stopped)return;
    const failure=caught as Error & {status?:number};
    const recoverable=[502,503,504].includes(failure.status??0)||failure instanceof TypeError||['TimeoutError','AbortError'].includes(failure.name);
    failures++;
    if(recoverable&&failures<3){setError(`${failure.message}；正在重新查询输出状态（${failures}/3）`);timer=setTimeout(poll,500*2**failures);}
    else{setError(`${failure.message}；输出状态查询已暂停${recoverable?'，可重新查询已有任务':''}`);setCanRetry(recoverable);}
   }
  }
  timer=setTimeout(poll,500);
  return()=>{stopped=true;clearTimeout(timer);clearTimeout(deadline);controller?.abort();};
 },[client,job?.visualization_id,job?.export_id,pending,retry]);
 return {error,canRetry,retry:()=>setRetry(value=>value+1)};
}
/** 工作台生命周期与后端会话一一对应，所有科学结果只从统一接口取得。 */
export function VisWorkbench({connectionMessage,onReconnect,sourceAccess=true,sourceAccessError='source_access_denied',embedded=false,onJobImport,jobImportLabel='作业导入',jobImportCount,onDirtyChange,onControllerReady,onAssetCountChange,assetLimits,client,session={ownership:'owned'},initialViewMode='local',initialSpec,initialAsset,fileBrowserAssetsUrl,visible,onExportReady,onSessionReady,theme}:VisWorkbenchProps){
 const system=useSystemTheme(),appliedTheme=theme??(embedded?'light':system);
 const {panels,toggle:togglePanel}=usePanels(),[leftWidth,setLeftWidth]=useState(268),[rightWidth,setRightWidth]=useState(312);
 const toolbar=usePins(ANALYSIS_PINS);
 /** 数据视图（表格/文本/折线）与舞台布局通过独立 ui_revision 通道与后端双向同步，不触碰三维科学场景。 */
 const [dataAssets,setDataAssets]=useState<DataAsset[]>([]),[dataWindows,setDataWindows]=useState<DataWindow[]>([]),[flash,setFlash]=useState<{text:string;kind:'warn'|'info'}|null>(null),[activeData,setActiveData]=useState<string|null>(null),[selectedDataAsset,setSelectedDataAsset]=useState<string|null>(null),[viewLayout,setViewLayout]=useState<StageLayoutMode>('columns'),[resultData,setResultData]=useState<Record<string,Data>>({}),[propertyTab,setPropertyTab]=useState<'display'|'parameters'|'source'>('parameters');const treeSearch=useRef<HTMLInputElement>(null);const lastMultiLayout=useRef<Exclude<StageLayoutMode,'single'>>('columns');
 /** 资产与窗口分开保存；导入时可能在同一轮里连开多个文件，所以用同步的引用计算下一步。 */
 const assetsRef=useRef<DataAsset[]>([]),windowsRef=useRef<DataWindow[]>([]),activeDataRef=useRef<string|null>(null),viewLayoutRef=useRef<StageLayoutMode>('columns'),activeViewRef=useRef<number>(0),windowSeq=useRef(0),flashTimer=useRef<ReturnType<typeof setTimeout>|undefined>(undefined);activeDataRef.current=activeData;viewLayoutRef.current=viewLayout;
 const uiClientIdRef=useRef<string>(typeof crypto!=='undefined'&&typeof crypto.randomUUID==='function'?crypto.randomUUID():`vis-ui-${Math.random().toString(36).slice(2)}`);
 const lastAppliedUiRevRef=useRef<number>(-1),hydratingUiRef=useRef(false),uiPushTimerRef=useRef<ReturnType<typeof setTimeout>|undefined>(undefined);
 const pendingUiKindRef=useRef<AutoSaveCategory>('readonly');
 const autoSaveRef=useRef<AutoSaveController|null>(null);
 const [isWritable,setIsWritable]=useState(true);
 const isWritableRef=useRef(true);isWritableRef.current=isWritable;
 const [autoSaveStatus,setAutoSaveStatus]=useState<AutoSaveStatus>({state:'idle',dirty:false,lastSavedRevision:0,lastSavedAt:null,lastError:''});
 const uiSyncCallbacksRef=useRef<{getToken:()=>number|undefined;onLockError:(exc:unknown)=>void;onToken:(token:number,rev?:number)=>void;onError:(msg:string)=>void}>({
  getToken:()=>undefined,onLockError:()=>{},onToken:()=>{},onError:()=>{},
 });
 /** 独立工作台界面状态防抖回写：区分纯切窗（免锁）、改布局（微调防抖）与增删资产/窗口（关键点 0s 落盘）。 */
 const scheduleUiSync=useCallback((changeKind:AutoSaveCategory='readonly')=>{
  if(hydratingUiRef.current)return;
  if(changeKind==='milestone'||(changeKind==='debounced'&&pendingUiKindRef.current==='readonly')){
   pendingUiKindRef.current=changeKind;
  }
  clearTimeout(uiPushTimerRef.current);
  uiPushTimerRef.current=setTimeout(()=>{
   const kind=pendingUiKindRef.current;
   pendingUiKindRef.current='readonly';
   const sid=identityRef.current;
   if(!sid||typeof client.updateWorkspaceUi!=='function')return;
   // 处于他人持锁或只读复查模式时，纯焦点切换（readonly）仅留本地浏览，不回写服务端
   if(kind==='readonly'&&(!isWritableRef.current||(lockRefInWorkbench.current?.locked&&!lockRefInWorkbench.current?.is_owner)))return;
   const resultKeys=new Set(assetsRef.current.filter(a=>!!a.result).map(a=>a.key));
   const active_target=activeDataRef.current&&windowsRef.current.some(w=>w.key===activeDataRef.current)?`data:${activeDataRef.current}`:`view:${activeViewRef.current}`;
   const payload:WorkspaceUiState={
    layout:viewLayoutRef.current,
    active_target,
    data_assets:assetsRef.current.filter(a=>!a.result).map(a=>({
     key:a.key,name:a.name,root_id:a.root_id,path:a.path,
     ...(a.file_name?{file_name:a.file_name}:{}),
     ...(a.display_path?{display_path:a.display_path}:{}),
     ...(a.version_id?{version_id:a.version_id}:{}),
     ...(a.job_id?{job_id:a.job_id}:{}),
    })),
    data_windows:windowsRef.current.map(w=>({key:w.key,mode:w.mode,assets:w.assets.filter(k=>!resultKeys.has(k))})),
   };
   const token=uiSyncCallbacksRef.current.getToken();
   void client.updateWorkspaceUi(sid,payload,{clientId:uiClientIdRef.current,...(token!==undefined?{fencingToken:token}:{})}).then(res=>{
    if(res&&typeof res.ui_revision==='number')lastAppliedUiRevRef.current=Math.max(lastAppliedUiRevRef.current,res.ui_revision);
    if(res&&typeof res.fencing_token==='number'&&res.fencing_token>0){
     uiSyncCallbacksRef.current.onToken(res.fencing_token,res.workspace_revision);
    }
    if(isWritableRef.current){
     if(kind==='milestone'){
      autoSaveRef.current?.markSaved(res?.workspace_revision);
     }else if(kind==='debounced'){
      autoSaveRef.current?.markDirty();
     }
    }
   }).catch(exc=>{
    if((exc as {status?:number})?.status===423){
     uiSyncCallbacksRef.current.onLockError(exc);
     uiSyncCallbacksRef.current.onError((exc as Error).message);
    }
   });
  },150);
 },[client]);
 const selectLayout=(next:StageLayoutMode)=>{viewLayoutRef.current=next;setViewLayout(next);if(next!=='single')lastMultiLayout.current=next;scheduleUiSync('debounced');};
 const commitAssets=(next:DataAsset[])=>{assetsRef.current=next;setDataAssets(next);scheduleUiSync('milestone');},commitWindows=(next:DataWindow[])=>{windowsRef.current=next;setDataWindows(next);scheduleUiSync('milestone');},focusData=(key:string|null)=>{activeDataRef.current=key;setActiveData(key);scheduleUiSync('readonly');};
 /** 快速提示：两秒后自动消失，不打断操作。 */
 const quick=(text:string,kind:'warn'|'info'='warn')=>{clearTimeout(flashTimer.current);setFlash({text,kind});flashTimer.current=setTimeout(()=>setFlash(null),2200);};
 useEffect(()=>()=>clearTimeout(flashTimer.current),[]);const [scrub,setScrub]=useState<number|null>(null);
 const [preferredMode,setPreferredMode]=useState(initialViewMode); useEffect(()=>{if(session.enabled!==false)void loadViewport().catch(()=>{});},[session.enabled]);
 const workspace=useVisSession(client,session,preferredMode,initialSpec);const {id,state,status,error,setError,busy:sessionBusy,run,refresh,command:sessionCommand}=workspace;const connected=status==='ready'&&!!state,busy=sessionBusy||!connected;const snapshot=state?.snapshot||emptyWorkspace,spec=snapshot.spec;
 const connectedRef=useRef(false);connectedRef.current=connected;
 const lockRefInWorkbench=useRef(workspace.lock);lockRefInWorkbench.current=workspace.lock;
 uiSyncCallbacksRef.current={
  getToken:()=>workspace.fencingTokenRef?.current,
  onLockError:exc=>workspace.syncLockFromError?.(exc),
  onToken:(token,rev)=>{
   const newlyAcquired=!lockRefInWorkbench.current?.is_owner;
   if(workspace.fencingTokenRef)workspace.fencingTokenRef.current=token;
   if(typeof rev==='number'&&rev>0)autoSaveRef.current?.markSaved(rev);
   if(newlyAcquired&&identityRef.current)void refresh().catch(()=>{});
  },
  onError:msg=>setError(msg),
 };
 /** 初始化四重混合自动保存控制器：仅可写会话生效，只读用户零落盘、零锁请求。 */
 useEffect(()=>{
  const controller=new AutoSaveController({
   enabled:()=>connectedRef.current&&isWritableRef.current&&!!identityRef.current&&(!lockRefInWorkbench.current?.locked||!!lockRefInWorkbench.current?.is_owner),
   onSave:(reason,opts)=>workspace.saveWorkspace?workspace.saveWorkspace(reason,opts):Promise.resolve(),
   onStatusChange:next=>setAutoSaveStatus(next),
  });
  autoSaveRef.current=controller;
  const flushOnHide=()=>{if(document.hidden&&controller.isDirty()&&isWritableRef.current)void controller.flush('visibility_hidden',{keepalive:true});};
  const flushOnUnload=()=>{if(controller.isDirty()&&isWritableRef.current)void controller.flush('pagehide',{keepalive:true});};
  document.addEventListener('visibilitychange',flushOnHide);
  window.addEventListener('pagehide',flushOnUnload);
  return()=>{
   document.removeEventListener('visibilitychange',flushOnHide);
   window.removeEventListener('pagehide',flushOnUnload);
   controller.dispose();
   if(autoSaveRef.current===controller)autoSaveRef.current=null;
  };
 },[workspace.saveWorkspace]);
 /** 查询当前授权上下文的可写权限，识别只读复查模式。 */
 useEffect(()=>{
  let canceled=false;
  if(status!=='ready')return;
  if(typeof client.context==='function'){
   void Promise.resolve().then(()=>client.context()).then(ctx=>{
    if(!canceled&&ctx&&typeof ctx.target?.writable==='boolean')setIsWritable(ctx.target.writable);
   }).catch(()=>{});
  }
  return()=>{canceled=true;};
 },[client,status,id]);
 /** 会话恢复或新建后将自动保存基准修订号对齐当前 OSS 修订。 */
 useEffect(()=>{
  if(workspace.workspaceRevision>0&&!autoSaveRef.current?.isDirty()){
   autoSaveRef.current?.markSaved(workspace.workspaceRevision);
  }
 },[workspace.workspaceRevision]);
 /** 切会话时重置自动保存脏标记，避免跨会话串保存。 */
 useEffect(()=>{autoSaveRef.current?.reset(0);},[id]);
 const [selected,setSelected]=useState('');const [activeView,setActiveView]=useState(0);activeViewRef.current=activeView;const [drafts,setDrafts]=useState<Record<string,Draft>>({});const draftsRef=useRef<Record<string,Draft>>({});draftsRef.current=drafts;const ownSceneRevsRef=useRef<Set<number>>(new Set());const ownMutationActiveRef=useRef(0);const prevSceneRevRef=useRef<number|undefined>(undefined);
 /** 渲染就绪栅栏观测状态：汇总三维视口与非三维数据视图的完成态，不改变原渲染主流程。 */
 const visibilityOnly=useRef<VisibilityReceipt|undefined>(undefined);
 const [settledViews,setSettledViews]=useState<Record<number,{scene:number;pres:number}>>({});
 const [busyDataWindows,setBusyDataWindows]=useState<Record<string,boolean>>({});
 const [hydratedUiRev,setHydratedUiRev]=useState(0);
 const [settledUiRev,setSettledUiRev]=useState(0);
 const handleRenderSettled=useCallback((viewId:number,rev:number,pres?:number)=>{setSettledViews(prev=>prev[viewId]?.scene===rev&&prev[viewId]?.pres===(pres??0)?prev:{...prev,[viewId]:{scene:rev,pres:pres??0}});},[]);
 const handleDataLoading=useCallback((windowKey:string,loading:boolean)=>{setBusyDataWindows(prev=>!!prev[windowKey]===loading?prev:{...prev,[windowKey]:loading});},[]);const [search,setSearch]=useState('');const [interaction,setInteraction]=useState('rotate');const [dialog,setDialog]=useState('');const [items,setItems]=useState<Data[]>([]);const [uploadItems,setUploadItems]=useState<UploadOutcomeItem[]>([]);const [canCancelUpload,setCanCancelUpload]=useState(false);const uploadAbortRef=useRef<AbortController|null>(null);const [fileSelection,setFileSelection]=useState<{root_id:string;path:string}|null>(null);const [block,setBlock]=useState<string>('');const [selectedItem,setSelectedItem]=useState('');const [formats,setFormats]=useState<FormatCategory[]>();const [limits,setLimits]=useState<SessionAssetLimits>(()=>({...DEFAULT_SESSION_ASSET_LIMITS,...assetLimits}));const limitsRef=useRef(limits);limitsRef.current=limits;const sourcesCountRef=useRef(0);sourcesCountRef.current=logicalSourceCount(spec?.sources);const openDataRef=useRef<(item:{root_id:string;path:string;name?:string;file_name?:string;display_path?:string;version_id?:string;job_id?:string},mode?:DataMode,openWindow?:boolean)=>boolean>(()=>false);const [member,setMember]=useState('');const [name,setName]=useState(initialAsset?.name||'可视化配置');const [json,setJson]=useState('');const [asset,setAsset]=useState<Asset|undefined>(initialAsset);const [savedSpec,setSavedSpec]=useState(initialSpec?canonical(initialSpec):'');const [notice,setNotice]=useState('');const [capabilities,setCapabilities]=useState<Data>({});const [range,setRange]=useState<number[]>();const [rangeError,setRangeError]=useState('');const [chart,setChart]=useState<Data>({});const chartIntent=useRef<Data>({});const chartRequest=useRef(0);const [viewCharts,setViewCharts]=useState<Record<number,Data>>({});const [history,setHistory]=useState<Data>({});const [queryResult,setQueryResult]=useState<Data>({});const [job,setJob]=useState<ExportJob|null>(null);const [exportOptions,setExportOptions]=useState<Data>({format:'png',width:1280,height:720,fps:24,view:'all',transparent_background:false});const [animation,setAnimation]=useState({start:0,stop:0,stride:1,reverse:false});const [recording,setRecording]=useState(false);const recorder=useRef<Recording|null>(null);const recordingAbort=useRef<AbortController|null>(null);const [manualTimes,setManualTimes]=useState(false);const [animationError,setAnimationError]=useState('');const pendingAction=useRef<(()=>Promise<void>|void)|null>(null);const root=useRef<HTMLDivElement>(null);const fileMenu=useRef<HTMLDetailsElement>(null);useOutsideClose(fileMenu);const captures=useRef(new Map<number,CaptureSource>());const [preview,setPreview]=useState<Data|null>(null);const [previewVisibility,setPreviewVisibility]=useState<Record<string,boolean>>({});const identityRef=useRef(id);identityRef.current=id;const fileGeneration=useRef(0);const ranges=useRef(new Map<string,number[]>());const [dragging,setDragging]=useState(false);const fileBusy=useRef<number|null>(null);const renderTransitions=useRef(new Map<number,{sessionId:string;revision:number;id:string;layer:Layer|undefined;spec:Spec}>());const [pickEnabled,setPickEnabled]=useState(false);const nodeEdits=useRef(new Map<string,number>());const isoFollows=useRef(new Map<string,{serial:number;promise:Promise<Node|null>}>());const fieldRequest=useRef<{key:string;promise:Promise<Data>}|null>(null);
 const sourcesAllowed=useRef(sourceAccess);sourcesAllowed.current=sourceAccess;
 /** 宿主撤回新来源权限时关闭来源弹窗；迟到选择和上传不能重新追加。 */
 useEffect(()=>{if(!sourceAccess&&['server','upload','artifact','example'].includes(dialog)){fileGeneration.current++;fileBusy.current=null;setDialog('');setItems([]);setUploadItems([]);setFileSelection(null);}},[sourceAccess,dialog]);
 function requireSourceAccess(){if(!sourcesAllowed.current)throw new Error(sourceAccessError);}
 const renderedFileGeneration=fileGeneration.current;const view=spec?.views.find(v=>v.id===activeView)||spec?.views[0];const mode=view?.renderer||preferredMode;const committed=spec&&[...spec.pipeline,...(spec.probes||[]),...spec.sources].find(n=>n.id===selected);const draft=drafts[selected];const node=draft?.node||committed;const nodeParameters:Data=node?.parameters||{};const kind=node?.type||(node?.position?'probe':'surface');const profile=snapshot?.datasets[draft?.isNew||kind==='probe'?node?.input||'':selected]||snapshot?.datasets[node?.input||''];const fields=profile?.fields||[];const matchedLayer=spec?.layers.find(l=>l.input===selected&&l.view===activeView);const layer:Partial<Layer>=matchedLayer||{input:selected,view:activeView};const display={...layer,...draft?.displayByView[activeView]};const dirty=Object.values(drafts).filter(d=>d.dirty||d.isNew);const selectedRef=useRef(selected);selectedRef.current=selected;const nodeRef=useRef(node);nodeRef.current=node;
 /** 多瞬态来源各自独立维护时间轴；当前下拉选中的数据源驱动底部时间轴与播放，单来源或旧快照回退 snapshot.times。 */
 const sourceTimesMap=(snapshot.source_times||{}) as Record<string,number[]>;
 const temporalSources=(spec?.sources||[]).filter(source=>(sourceTimesMap[source.id]?.length??0)>0);
 const activeTimeSourceId=temporalSources.some(source=>source.id===spec.time?.active_source)?String(spec.time!.active_source):(temporalSources[0]?.id||'');
 const activeTimeline=activeTimeSourceId&&sourceTimesMap[activeTimeSourceId]?.length?sourceTimesMap[activeTimeSourceId]:(snapshot.times||[]);
 const perSourceTimes=(spec.time?.per_source||{}) as Record<string,number>;
 const rawTimeValue=activeTimeSourceId&&perSourceTimes[activeTimeSourceId]!==undefined?perSourceTimes[activeTimeSourceId]:spec.time?.value;
 const activeTimeValue=rawTimeValue!==undefined&&rawTimeValue!==null?Number(rawTimeValue):undefined;
 /** 宿主动作复用会话队列与回读，追加不清空草稿、窗口或相机；批量导入受会话上限保护并顺序缓慢加载。 */
 useEffect(()=>{let canceled=false;if(status!=='ready'||typeof client.formats!=='function')return;void Promise.resolve().then(()=>client.formats()).then(value=>{if(!canceled&&value){setLimits(previous=>({...parseSessionLimits(value,previous),...assetLimits}));}}).catch(()=>{});return()=>{canceled=true;};},[client,status,assetLimits]);
 useEffect(()=>{onAssetCountChange?.(logicalSourceCount(spec?.sources)+dataAssets.length,limits.maxSessionAssets);},[spec?.sources,dataAssets.length,limits.maxSessionAssets,onAssetCountChange]);
 useEffect(()=>{if(!id||status!=='ready')return;type Receipt={data_files?:{root_id:string;path:string;name:string;file_name?:string;version_id?:string;job_id?:string;view:string}[]};
  /* 张量、表格、折线、文本类作业文件按顺序缓慢加载，避免一次性并发冲垮浏览器；默认自动打开前 N 个窗口，其余加入左侧资产栏并提示。 */
  const openFiles=async(receipt:Receipt|null|undefined)=>{
   const files=receipt?.data_files??[];
   const {autoOpenDataWindows,sequentialLoadDelayMs}=limitsRef.current;
   let openedCount=0,queuedCount=0;
   for(let index=0;index<files.length;index++){
    const file=files[index];
    if(files.length>1){
     setNotice(`正在按顺序加载资产 ${index+1} / ${files.length}…`);
     if(index>0&&sequentialLoadDelayMs>0)await new Promise(resolve=>setTimeout(resolve,sequentialLoadDelayMs));
    }
    const shouldOpen=openedCount<autoOpenDataWindows;
    const added=openDataRef.current({root_id:file.root_id,path:file.path,name:file.name,file_name:file.file_name,version_id:file.version_id,job_id:file.job_id},file.view==='mesh'?undefined:file.view as DataMode,shouldOpen);
    if(added){if(shouldOpen)openedCount++;else queuedCount++;}
   }
   if(queuedCount>0)setNotice(`已按顺序导入 ${files.length} 个数据资产：默认打开前 ${openedCount} 个视图，其余 ${queuedCount} 个已加入左侧资产栏，点击小眼睛可按需显示`);
   else if(files.length>1)setNotice(`已按顺序导入 ${files.length} 个数据资产`);
   return receipt;
  };
  const controller:VisWorkbenchController={setFrameVisibility:show=>notifyVisibility.current?.(show),appendJobResults:async(artifactIds,requestId)=>{
   const currentTotal=sourcesCountRef.current+assetsRef.current.length,max=limitsRef.current.maxSessionAssets;
   if(currentTotal+artifactIds.length>max){
    const remaining=Math.max(0,max-currentTotal);
    const message=`单个会话最多只能加载 ${max} 个可视化资产（当前已有 ${currentTotal} 个，最多还可导入 ${remaining} 个）`;
    quick(message);
    throw Object.assign(new Error(message),{status:400});
   }
   ownMutationActiveRef.current++;
   try{
    const token=workspace.fencingTokenRef?.current;
    const receipt=await workspace.enqueue(sid=>client.post<Receipt & {workspace_revision?:number}>(`/api/phys/sessions/${encodeURIComponent(sid)}/job-imports`,{context_id:client.contextId,request_id:requestId,artifact_ids:artifactIds,...(token===undefined?{}:{fencing_token:token})}));
    if(receipt&&typeof receipt.workspace_revision==='number'&&receipt.workspace_revision>0)autoSaveRef.current?.markSaved(receipt.workspace_revision);
    return openFiles(receipt);
   }finally{ownMutationActiveRef.current=Math.max(0,ownMutationActiveRef.current-1);}
  },jobImportReceipt:requestId=>workspace.enqueue(sid=>client.request<Receipt>(`/api/phys/sessions/${encodeURIComponent(sid)}/job-imports/${encodeURIComponent(requestId)}?context_id=${encodeURIComponent(client.contextId)}`)).then(openFiles)};onControllerReady?.(controller);return()=>onControllerReady?.(null);},[id,status,client,workspace.enqueue,onControllerReady]);
 useEffect(()=>{onDirtyChange?.(!!dirty.length||autoSaveStatus.dirty||(!!spec?.sources.length&&!workspace.workspaceRevision&&canonical(spec)!==savedSpec));},[spec,savedSpec,dirty.length,autoSaveStatus.dirty,workspace.workspaceRevision,onDirtyChange]);
 const [cameraLinks]=useState(()=>new CameraLinks());cameraLinks.configure(spec?.link_groups||[]);
 /** 拾取只属于发起时的目标、会话、视图和相机；回到相同值也不能复用已过期请求。 */
 const planeDragGeneration=useRef(0);
 const pickSequence=useRef(0),pickScope=canonical({id,session,status,selected,activeView,mode,interaction,pickEnabled,node,draft,sceneRevision:state?.scene_revision,views:spec?.views.map(value=>({id:value.id,camera:value.camera,renderer:value.renderer})),layout:spec?.layout});
 const pickAuthority=useRef({scope:pickScope,client});
 if(pickAuthority.current.scope!==pickScope||pickAuthority.current.client!==client){pickSequence.current++;pickAuthority.current={scope:pickScope,client};}
 /** 同步撤销旧拾取，早于异步相机命令回执和React下一次状态提交。 */
 function invalidatePick(){pickSequence.current++;}
 /** 父回调自身也持有代次；视口取消不能只在await之后才阻止草稿副作用。 */
 function invalidatePlaneDrag(){planeDragGeneration.current++;}
 /** 画面上的任何新按下都先结束旧拾取所属的交互代次。 */
 function activateView(identity:number){const changed=identity!==activeViewRef.current||activeDataRef.current!==null;invalidatePick();if(identity!==activeView)invalidatePlaneDrag();activeViewRef.current=identity;setActiveView(identity);activeDataRef.current=null;setActiveData(null);setSelectedDataAsset(null);if(changed)scheduleUiSync('readonly');}
 /** 只记录本次LIC过渡的原子提交回执；同时按操作三分类驱动四重混合自动保存。 */
 const command=useCallback((body:Data,revision=true)=>{if(!['preview_update','preview_clear','plane_drag','visibility'].includes(body.operation))invalidatePick();if(!['preview_update','plane_drag'].includes(body.operation))invalidatePlaneDrag();return sessionCommand(body,revision,(receipt,previous)=>{if(body.operation==='visibility')visibilityOnly.current=visibilityReceipt(identityRef.current,previous,receipt,visibilityOnly.current);
 const category=classifyFrontendOperation(body.operation);if(isWritableRef.current){if(category==='milestone')autoSaveRef.current?.markSaved(receipt.workspace_revision);else if(category==='debounced')autoSaveRef.current?.markDirty();}if(typeof receipt.scene_revision==='number'&&receipt.scene_revision>(previous?.scene_revision??-1)&&!['preview_update','preview_clear','plane_drag','visibility','presentation_update','playback','camera'].includes(body.operation))ownSceneRevsRef.current.add(receipt.scene_revision);if(!previous)return;const display=body.operation==='display'?body:body.display;if(!display?.style?.mode)return;const viewId=Number(body.view??previous.snapshot.spec.views[0]?.id??0);if(display.style.mode!=='surface_lic'){renderTransitions.current.delete(viewId);return;}const layer=previous.snapshot.spec.layers.find(value=>value.input===body.id&&value.view===viewId);if(layer?.style?.mode==='surface_lic')return;renderTransitions.current.set(viewId,{sessionId:identityRef.current,revision:receipt.scene_revision,id:body.id,layer:layer?structuredClone(layer):undefined,spec:structuredClone(previous.snapshot.spec)});});},[sessionCommand]);
 /** 握手/首帧失败仅补偿仍停留在该次LIC提交的场景；后续修订绝不覆盖。 */
 async function renderFailed(viewId:number,message:string){const pending=renderTransitions.current.get(viewId);if(!pending||pending.sessionId!==identityRef.current){setError(message);return;}renderTransitions.current.delete(viewId);const before=pending.layer;const body:Command=before?{operation:'display',id:pending.id,view:viewId,field:before.field??null,color:before.color||{},style:before.style||{},helpers:before.helpers||{}}:{operation:'apply',spec:pending.spec};try{await client.command(pending.sessionId,body,pending.revision);await refresh();setError(`${message}；已恢复进入LIC前的显示和渲染模式`);}catch(error){await refresh().catch(()=>{});setError(`${message}；自动回退未执行：${(error as Error).message}`);}}
 useEffect(()=>{if(id&&status==='ready')onSessionReady?.(id);},[id,status,onSessionReady]);
 useEffect(()=>{let canceled=false;if(status==='ready')client.capabilities().then(value=>{if(!canceled)setCapabilities(value);}).catch(exc=>{if(!canceled)setError(exc.message);});return()=>{canceled=true;};},[client,status]);
 // 隐藏创建只尝试一次。若后台名额不足或已被回收，首次显示时转走普通创建路径。
 const preparing=useRef(!!session.warmup);
 useEffect(()=>{
  if(visible&&preparing.current&&(status==='failed'||status==='lost')){
   preparing.current=false;workspace.retryWarmup();
  }
 },[visible,status]);
 // 宿主消息可直接进入原命令队列。首次渲染和仅传 props 的宿主共用同一去重逻辑。
 const notifyVisibility=useRef<((show:boolean)=>void)|undefined>(undefined);
 const lastVisibility=useRef<{id:string;show:boolean}|undefined>(undefined);
 useEffect(()=>{
  if(!id)return;
  const send=(show:boolean)=>{
   if(identityRef.current!==id||(lastVisibility.current?.id===id&&lastVisibility.current.show===show))return;
   lastVisibility.current={id,show};
   const activating=show&&preparing.current;
   if(activating)preparing.current=false;
   void command({operation:'visibility',visible:show},false).catch(exc=>{
    if(identityRef.current!==id)return;
    if(lastVisibility.current?.show===show)lastVisibility.current=undefined;
    if(activating&&exc.status===404)workspace.retryWarmup();
    else setError(exc.message);
   });
  };
  notifyVisibility.current=send;
  if(visible!==undefined)send(visible);
  return()=>{notifyVisibility.current=undefined;};
 },[id,visible,command]);
 useEffect(()=>{setAnimation(value=>({...value,stop:Math.max(0,(activeTimeline.length||1)-1)}));},[activeTimeline.length,activeTimeSourceId]);
 /** 三维视图全部关掉后，焦点交给最后一个数据窗口，小眼睛仍有作用对象。 */
 useEffect(()=>{if(spec&&!spec.views.length&&!activeData&&dataWindows.length)focusData(dataWindows[dataWindows.length-1].key);},[spec?.views.length,activeData,dataWindows]);
 useEffect(()=>{if(spec&&!spec.views.some(v=>v.id===activeView))setActiveView(spec.views[0]?.id??0);if(spec&&!selected&&spec.pipeline.length)setSelected(spec.pipeline[0].id);},[spec,activeView,selected]);
 useEffect(()=>{if(!node||!id)return;const missingSet=new Set(snapshot.missing||[]);if(missingSet.has(node.id)||(node.input&&missingSet.has(node.input))){setRange(undefined);setRangeError('');return;}let canceled=false;const key=JSON.stringify([id,node.id,node.input||node.id,nodeParameters.field]),request=fieldRequest.current?.key===key?fieldRequest.current.promise:client.query<Data>(id,{operation:'field_info',input:node.input||node.id,...(nodeParameters.field?{field:nodeParameters.field}:{})});request.then(value=>{if(!canceled){setRange(value.range);setRangeError(value.reason||'');}}).catch(error=>{if(!canceled){setRange(undefined);setRangeError(error.message||'无法读取字段范围');}});return()=>{canceled=true;};},[client,id,node?.id,JSON.stringify(nodeParameters.field),JSON.stringify(snapshot.missing||[])]);
 const outputPolling=useExportPolling(client,job,setJob,value=>{onExportReady?.(value);setNotice('输出成功，可下载读回');},setError);
 useEffect(()=>()=>{clearTimeout(uiPushTimerRef.current);invalidatePick();invalidatePlaneDrag();recordingAbort.current?.abort();recorder.current?.cancel();uploadAbortRef.current?.abort();},[]);
 /** 会话切换时重置独立 UI 同步与渲染就绪状态，避免跨会话串用旧修订。 */
 useEffect(()=>{clearTimeout(uiPushTimerRef.current);lastAppliedUiRevRef.current=-1;ownSceneRevsRef.current.clear();prevSceneRevRef.current=undefined;setSettledViews({});setBusyDataWindows({});setHydratedUiRev(0);setSettledUiRev(0);},[id]);
 /** 接收后端推送的 workspace_ui 变更（带 client_id 回音过滤），不触发三维视口重绘。 */
 useEffect(()=>{
  if(!id||!state)return;
  const rev=state.ui_revision??0;
  const ui=state.workspace_ui as WorkspaceUiState|undefined;
  if(rev<=lastAppliedUiRevRef.current)return;
  lastAppliedUiRevRef.current=rev;
  setHydratedUiRev(rev);
  if(!ui||!Object.keys(ui).length)return;
  if(ui.updated_by&&ui.updated_by===uiClientIdRef.current)return;
  hydratingUiRef.current=true;
  try{
   if(ui.layout&&['single','columns','rows','focus'].includes(ui.layout)){
    const nextLayout=ui.layout as StageLayoutMode;
    viewLayoutRef.current=nextLayout;setViewLayout(nextLayout);
    if(nextLayout!=='single')lastMultiLayout.current=nextLayout;
   }
   let mergedAssets=assetsRef.current;
   if(Array.isArray(ui.data_assets)){
    const localResults=assetsRef.current.filter(a=>!!a.result);
    const incomingAssets:DataAsset[]=ui.data_assets.map(a=>({
     key:a.key,name:a.name,root_id:a.root_id,path:a.path,
     file_name:a.file_name??undefined,display_path:a.display_path??undefined,
     version_id:a.version_id??undefined,job_id:a.job_id??undefined,
    }));
    mergedAssets=[...incomingAssets,...localResults.filter(r=>!incomingAssets.some(a=>a.key===r.key))];
    assetsRef.current=mergedAssets;setDataAssets(mergedAssets);
   }
   if(Array.isArray(ui.data_windows)){
    const prevByKey=new Map(windowsRef.current.map(w=>[w.key,`${w.mode}|${w.assets.join(',')}`]));
    const incomingWindows:DataWindow[]=ui.data_windows.map(w=>({key:w.key,mode:w.mode as DataMode,assets:[...(w.assets||[])]}));
    const pendingKeys:string[]=[];
    for(const w of incomingWindows){
     const match=/^data-(\d+)$/.exec(w.key);
     if(match)windowSeq.current=Math.max(windowSeq.current,Number(match[1]));
     const sig=`${w.mode}|${w.assets.join(',')}`;
     const hasFileAsset=w.assets.some(k=>{const found=mergedAssets.find(a=>a.key===k);return !!found&&!found.result;});
     if(hasFileAsset&&prevByKey.get(w.key)!==sig)pendingKeys.push(w.key);
    }
    if(pendingKeys.length){
     setBusyDataWindows(prev=>{const next={...prev};for(const k of pendingKeys)next[k]=true;return next;});
    }
    windowsRef.current=incomingWindows;setDataWindows(incomingWindows);
   }
   if(typeof ui.active_target==='string'){
    if(ui.active_target.startsWith('data:')){
     const dk=ui.active_target.slice(5);activeDataRef.current=dk;setActiveData(dk);
    }else if(ui.active_target.startsWith('view:')){
     const vid=Number(ui.active_target.slice(5));
     if(Number.isFinite(vid)){activeDataRef.current=null;setActiveData(null);activeViewRef.current=vid;setActiveView(vid);}
    }
   }
  }finally{hydratingUiRef.current=false;}
 },[id,state?.ui_revision,state?.workspace_ui]);
 /** 外部变更保护未应用草稿：自动清理已被外部删除对象的失效草稿，保留冲突草稿并温和提示。 */
 useEffect(()=>{
  if(!id||!state)return;
  const rev=state.scene_revision;
  const previous=prevSceneRevRef.current;
  prevSceneRevRef.current=rev;
  if(previous===undefined||rev<=previous)return;
  if(ownSceneRevsRef.current.has(rev)||ownMutationActiveRef.current>0)return;
  const currentDrafts=draftsRef.current;
  const keys=Object.keys(currentDrafts);
  if(!keys.length)return;
  const currentSpec=state.snapshot.spec;
  const committedIds=new Set<string>([
   ...(currentSpec.sources||[]).map(s=>s.id),
   ...(currentSpec.pipeline||[]).map(n=>n.id),
   ...(currentSpec.probes||[]).map(p=>p.id),
  ]);
  const kept:Record<string,Draft>={};
  let removedCount=0,keptConflictCount=0;
  for(const [draftId,entry] of Object.entries(currentDrafts)){
   if(entry.isNew){
    if(!entry.node.input||committedIds.has(entry.node.input))kept[draftId]=entry;
    else removedCount++;
   }else if(committedIds.has(draftId)){
    kept[draftId]=entry;
    keptConflictCount++;
   }else{
    removedCount++;
   }
  }
  if(removedCount>0)setDrafts(kept);
  if(removedCount>0&&keptConflictCount>0)setNotice('外部更新已移除部分失效草稿对象，其余未应用草稿已保留，请确认是否覆盖或取消草稿');
  else if(removedCount>0)setNotice('当前草稿对应对象已被外部删除，已自动清理失效草稿');
  else if(keptConflictCount>0)setNotice('当前对象已被外部更新，未应用草稿已保留，请确认是否覆盖或取消草稿');
 },[id,state?.scene_revision,state?.snapshot]);
 /** 文件菜单行为遵循桌面菜单：选项、外点和Escape均关闭弹层。 */
 useEffect(()=>{const outside=(event:PointerEvent)=>{if(fileMenu.current&&!fileMenu.current.contains(event.target as HTMLElement))fileMenu.current.open=false;};const escape=(event:KeyboardEvent)=>{if(event.key==='Escape'&&fileMenu.current)fileMenu.current.open=false;};document.addEventListener('pointerdown',outside);document.addEventListener('keydown',escape);return()=>{document.removeEventListener('pointerdown',outside);document.removeEventListener('keydown',escape);};},[]);
 /** 参数草稿自动刷新真实附件；辅助平面显隐按分析对象记录并同步 Display 的 helpers.plane_visible，避免多视图相机联动切视口后复活已关闭平面。 */
 const previewKey=selected,isPlaneFilter=kind==='slice'||kind==='clip',helperPlaneVisible=isPlaneFilter?(display.helpers?.plane_visible??true):true,layerHiddenInView=isPlaneFilter&&!draft?.isNew&&(!matchedLayer||matchedLayer.visible===false);
 const canPreview=view?.type!=='line_chart'&&['slice','clip','probe','streamline','plot_over_line'].includes(kind),previewVisible=canPreview&&!layerHiddenInView&&(previewVisibility[previewKey]??(kind==='streamline'?false:helperPlaneVisible));
 const planeDragScope=canonical({id,session,status,selected,activeView,mode,visible,previewVisible}),planeDragAuthority=useRef({scope:planeDragScope,client});
 if(planeDragAuthority.current.scope!==planeDragScope||planeDragAuthority.current.client!==client){invalidatePlaneDrag();planeDragAuthority.current={scope:planeDragScope,client};}
 const previewDefinition=node&&previewVisible?JSON.stringify({kind,...(kind==='streamline'?{id:node.id}:{}),input:node.input||node.id,view:activeView,parameters:kind==='probe'?{position:node.position}:node.parameters}):'';
 const backendPlaneVisible=(snapshot.attachments?.plane_widget as Data|undefined)?.visible;
 /** 后端因 link_views / apply / display 撤下辅助平面时立即清空前端陈旧命中几何，阻止悬停误复活。 */
 useEffect(()=>{if(backendPlaneVisible===false&&!dragging)setPreview(null);},[backendPlaneVisible,state?.scene_revision,dragging]);
 useEffect(()=>{let canceled=false;const sid=id;if(!sid)return;const owner=`${sid}:${selected}:${activeView}`;
  // 同一草稿更新几何时保留手柄；清空会使视口认为预览关闭，取消仍按住的拖动。
  // 切对象、窗口或隐藏预览仍立即撤销旧命中几何，不能让迟到回执复活它。
  setPreview(previous=>previewDefinition&&previous?.owner===owner?previous:null);
  const timer=setTimeout(()=>{const action=previewDefinition&&!root.current?.querySelector('.vis-parameter-fieldset input[aria-invalid="true"]')?{operation:'preview_update',...JSON.parse(previewDefinition)}:{operation:'preview_clear'};void command(action,false).then(value=>{if(!canceled&&identityRef.current===sid)setPreview(action.operation==='preview_update'?{...value,owner}:null);}).catch(exc=>{if(!canceled&&identityRef.current===sid)setError(exc.message);});},90);return()=>{canceled=true;clearTimeout(timer);};},[id,selected,activeView,previewDefinition,command]);
 /** Probe应用及重开直接显示同一权威采样行，不要求再按一次当前数值。 */
 useEffect(()=>{if(kind!=='probe')return;const row=snapshot?.probes?.[selected];setQueryResult(!draft?.isNew&&row?{rows:[row]}:{});},[kind,selected,state?.scene_revision,draft?.isNew]);
 /** 结果表格视图读取与折线图相同的 chart_data；场景版本变化（重新取样、改参数）后刷新。 */
 const resultLines=dataAssets.filter(d=>d.result?.kind==='plot_over_line').map(d=>d.result!.node).join('|');
 useEffect(()=>{if(!id||!resultLines)return;let canceled=false;void Promise.all(resultLines.split('|').map(async node=>[node,await client.query<Data>(id,{operation:'chart_data',id:node})] as const)).then(values=>{if(!canceled)setResultData(previous=>({...previous,...Object.fromEntries(values)}));}).catch(exc=>{if(!canceled)setError(exc.message);});return()=>{canceled=true;};},[client,id,resultLines,state?.scene_revision]);
 /** 图窗与提取表格读取同一个后端chart_data结果。 */
 useEffect(()=>{if(!id||kind!=='plot_over_line'||draft?.isNew)return;let canceled=false;const request=chartRequest.current;client.query<Data>(id,{operation:'chart_data',id:selected}).then(value=>{if(!canceled&&request===chartRequest.current){chartIntent.current=value;setChart(value);setQueryResult(value);}}).catch(exc=>{if(!canceled)setError(exc.message);});return()=>{canceled=true;};},[client,id,selected,kind,state?.scene_revision,draft?.isNew]);
 /** 每个折线视图读取自身绑定，切换选中对象不会把其他图窗的数据替换。 */
 useEffect(()=>{let canceled=false;if(!id||!spec)return;const views=spec.views.filter(value=>value.type==='line_chart'&&value.chart?.source);void Promise.all(views.map(async value=>[value.id,await client.query<Data>(id,{operation:'chart_data',id:value.chart!.source,chart:value.chart})] as const)).then(values=>{if(!canceled)setViewCharts(Object.fromEntries(values));}).catch(exc=>{if(!canceled)setError(exc.message);});return()=>{canceled=true;};},[client,id,state?.scene_revision]);
 /** 对话框开关提升代次，旧列表/上传响应不能重新打开已关闭窗口。 */
 function closeDialog(){fileGeneration.current++;setDialog('');}
 /** UI边界统一捕获并展示真实错误，避免Promise拒绝成为静默失败。 */
 function safe(action:()=>Promise<any>|any){if(!connected){setError(connectionMessage||error||'正在建立真实VTK会话…');return;}try{Promise.resolve(action()).catch(exc=>setError(exc.message||String(exc)));}catch(exc){setError((exc as Error).message||String(exc));}}
 /** 只改当前对象草稿，不因切对象丢失尚未应用的参数。 */
 function editNode(next:Node,fromPlaneDrag=false){
  invalidatePick();if(!fromPlaneDrag)invalidatePlaneDrag();
  // 串行拖动下一帧可能先于React重绘，必须读取上一回执的新原点/法向。
  nodeRef.current=next;
  const parameters:Data=next.parameters||{};const serial=(nodeEdits.current.get(next.id)||0)+1;nodeEdits.current.set(next.id,serial);
  setDrafts(previous=>({...previous,[next.id]:{node:next,isNew:previous[next.id]?.isNew||false,dirty:true,displayByView:previous[next.id]?.displayByView||{}}}));
  if(next.type!=='isosurface'||JSON.stringify(next.parameters?.field)===JSON.stringify(node?.parameters?.field))return;
  const sid=id,request=client.query<Data>(sid,{operation:'field_info',input:next.input||next.id,field:parameters.field});
  fieldRequest.current={key:JSON.stringify([sid,next.id,next.input||next.id,next.parameters?.field]),promise:request};
  const promise=request.then(info=>{if(identityRef.current!==sid||nodeEdits.current.get(next.id)!==serial)return null;const limits=info.range,first=parameters.values?.[0],valid=Array.isArray(limits)&&limits.length===2&&limits.every(Number.isFinite)&&limits[0]<=limits[1];let followed=next;
   if(valid&&!(typeof first==='number'&&Number.isFinite(first)&&first>=limits[0]&&first<=limits[1])&&typeof info.default_value==='number'&&Number.isFinite(info.default_value)){followed={...next,parameters:{...next.parameters,values:[info.default_value,...(parameters.values||[]).slice(1)]}};setDrafts(previous=>{const current=previous[next.id];return current&&nodeEdits.current.get(next.id)===serial?{...previous,[next.id]:{...current,node:followed}}:previous;});}
   return followed;
  }).catch(()=>null);isoFollows.current.set(next.id,{serial,promise});void promise.then(()=>{if(isoFollows.current.get(next.id)?.promise===promise)isoFollows.current.delete(next.id);});
 }
 function editDisplay(changes:Data){invalidatePick();if(!node)return;const previousField=display.field;if(Array.isArray((display.color as Data)?.range))ranges.current.set(rangeIdentity(selected,activeView,previousField),[...(display.color as Data).range]);if('field'in changes){const remembered=ranges.current.get(rangeIdentity(selected,activeView,changes.field));const color={...(display.color||{})};if(remembered)color.range=[...remembered];else if(Array.isArray(color.range)){const automatic=fields.find(field=>field.name===changes.field?.name&&field.association===(changes.field?.association||'point'))?.range;if(automatic)color.range=[...automatic];else delete color.range;}else delete color.range;changes={...changes,color};}if(Array.isArray(changes.color?.range))ranges.current.set(rangeIdentity(selected,activeView,changes.field===undefined?previousField:changes.field),[...changes.color.range]);if(isPlaneFilter&&changes.helpers&&'plane_visible'in changes.helpers){const wantPlane=changes.helpers.plane_visible!==false;setPreviewVisibility(previous=>({...previous,[selected]:wantPlane}));if(!wantPlane)safe(clearPreview);}setDrafts(previous=>({...previous,[selected]:{node:previous[selected]?.node||structuredClone(node),isNew:previous[selected]?.isNew||false,dirty:true,displayByView:{...(previous[selected]?.displayByView||{}),[activeView]:{...previous[selected]?.displayByView[activeView],...changes}}}}));}
 /** 正式提交一次科学操作；新对象身份在创建草稿时固定，重复点选工具不会创建重复草稿。 */
 async function applyDraft(identity=selected,allViews=false){if(root.current?.querySelector('input[aria-invalid="true"]'))throw new Error('请先完成数值输入（负号后需要数字）');invalidatePick();const value=drafts[identity];if(!value)return;const serial=nodeEdits.current.get(identity),follow=isoFollows.current.get(identity),followed=follow&&follow.serial===serial?await follow.promise:null;if(serial!==nodeEdits.current.get(identity))throw new Error('参数已更改，请重新应用当前草稿');const n=followed||value.node;const probe=!n.type;const body:Data={operation:probe?(value.isNew?'probe_create':'probe_update'):(value.isNew?'object_create':'object_update'),id:n.id};if(value.isNew){Object.assign(body,{input:n.input,name:n.name,view:activeView});if(!probe)body.type=n.type;}else if(!probe)body.view=activeView;if(probe){body.position=n.position;body.fields=n.fields||[];}else{body.parameters=appliedParameters(n);if(n.chart)body.chart=n.chart;const pendingDisplay=value.displayByView[activeView];if(pendingDisplay)body.display=pendingDisplay;}await command(body);setPreviewVisibility(previous=>({...previous,[identity]:false}));if(allViews)for(const [v,changes] of Object.entries(value.displayByView)){if(Number(v)!==activeView)await command({operation:'display',id:n.id,view:Number(v),...changes});}setDrafts(previous=>finishDraftView(previous,identity,activeView,allViews));if(probe){setPickEnabled(false);setInteraction('rotate');}await clearPreview();}
 async function cancelDraft(){invalidatePick();setPreviewVisibility(previous=>({...previous,[previewKey]:false}));if(draft?.isNew)setSelected(node?.input||'');setDrafts(previous=>draft?.isNew?clearDraft(previous,selected):finishDraftView(previous[selected]?{...previous,[selected]:{...previous[selected],node:committed||previous[selected].node}}:previous,selected,activeView));await clearPreview();}
 async function begin(type:string){invalidatePick();setSelectedDataAsset(null);if(!spec||!selected)throw new Error('请先选择一个输入对象');const existing=Object.values(drafts).find(d=>d.isNew&&d.node.input===selected&&(d.node.type||'probe')===type);if(existing){setSelected(existing.node.id);return;}const defaults=await run(()=>client.query<Data>(id,{operation:'object_defaults',input:selected,type,view:activeView}),false);if(defaults.available===false)throw new Error(defaults.reason||'当前数据不支持此工具');const identity=crypto.randomUUID();const n:Node={id:identity,name:TOOL_LABELS[type],input:selected,...(type==='probe'?{position:defaults.position,fields:defaults.parameters?.fields||[]}:{type:type as Node['type'],parameters:defaults.parameters||{}})};setDrafts(previous=>({...previous,[identity]:{node:n,isNew:true,dirty:true,displayByView:{}}}));setSelected(identity);setPickEnabled(type==='probe');if(type==='probe')setInteraction('select');else if(pickEnabled)setInteraction('rotate');}
 /** 切换对象只撤临时预览，其他草稿保留。 */
 function select(identity:string){invalidatePick();setPreviewVisibility(previous=>({...previous,[previewKey]:false}));if(pickEnabled){setPickEnabled(false);setInteraction('rotate');}safe(clearPreview);setSelectedDataAsset(null);setSelected(identity);setActiveData(null);if(identity!==selected){chartRequest.current++;chartIntent.current={};setChart({});setQueryResult({});setHistory({});}}
 async function clearPreview(){if(id){await command({operation:'preview_clear'},false);setPreview(null);}}
 /** 隐藏辅助附件时同步落盘 plane_visible/seeds_visible，确保跨视图和重载后不反弹。 */
 async function hidePreview(){setPreviewVisibility(previous=>({...previous,[previewKey]:false}));if(kind==='streamline'&&!draft?.isNew&&layer.input===selected){await command({operation:'display',id:selected,view:activeView,helpers:{seeds_visible:false}});setDrafts(previous=>{const current=previous[selected],pending=current?.displayByView[activeView];return pending?{...previous,[selected]:{...current,displayByView:{...current.displayByView,[activeView]:{...pending,helpers:{...pending.helpers,seeds_visible:false}}}}}:previous;});}else if(isPlaneFilter&&!draft?.isNew&&matchedLayer&&matchedLayer.helpers?.plane_visible!==false){await command({operation:'display',id:selected,view:activeView,helpers:{...matchedLayer.helpers,plane_visible:false}});setDrafts(previous=>{const current=previous[selected],pending=current?.displayByView[activeView];return pending?{...previous,[selected]:{...current,displayByView:{...current.displayByView,[activeView]:{...pending,helpers:{...pending.helpers,plane_visible:false}}}}}:previous;});}await clearPreview();}
 /** 显示或高亮预览；悬停高亮绝不复活已关闭或被后端清掉的辅助平面。 */
 async function showPreview(handle?:string|null){if(root.current?.querySelector('.vis-parameter-fieldset input[aria-invalid="true"]'))throw new Error('请先完成数值输入（负号后需要数字）');if(!node||!canPreview)return;if(handle!==undefined){if(!previewVisible||!preview?.plane_widget?.visible||backendPlaneVisible===false)return;}const sid=id,identity=selected,viewId=activeView,generation=planeDragGeneration.current;if(handle===undefined){setPreviewVisibility(previous=>previous[previewKey]===true?previous:{...previous,[previewKey]:true});if(isPlaneFilter&&!draft?.isNew&&matchedLayer&&(matchedLayer.helpers?.plane_visible===false||draft?.displayByView[activeView]?.helpers?.plane_visible===false)){await command({operation:'display',id:selected,view:activeView,helpers:{...matchedLayer.helpers,plane_visible:true}});setDrafts(previous=>{const current=previous[selected],pending=current?.displayByView[activeView];return pending?{...previous,[selected]:{...current,displayByView:{...current.displayByView,[activeView]:{...pending,helpers:{...pending.helpers,plane_visible:true}}}}}:previous;});}}const value=await command({operation:'preview_update',kind,...(kind==='streamline'?{id:node.id}:{}),input:node.input||node.id,view:activeView,parameters:kind==='probe'?{position:node.position}:{...node.parameters,...(handle===undefined?{}:{handle_hover:handle})}},false);if(sid===identityRef.current&&identity===selectedRef.current&&generation===planeDragGeneration.current)setPreview({...value,owner:`${sid}:${identity}:${viewId}`});}
 /** 动画索引允许暂时不完整，只有正式导出才阻止无效范围。 */
 function editAnimation(changes:Partial<typeof animation>){const next={...animation,...changes};setAnimation(next);setManualTimes(false);try{const times=animationTimes(activeTimeline,next.start,next.stop,next.stride,next.reverse);setExportOptions(previous=>({...previous,times}));setAnimationError('');}catch(error){setAnimationError((error as Error).message);}}
 /** 文件动作前显式处理全部未应用草稿，不能静默保存半成品。 */
 function beforeFile(action:()=>Promise<void>|void){if(dirty.length){pendingAction.current=action;setDialog('drafts');}else safe(action);}
 async function fileAction(type:string){if(['server','upload','artifact','example'].includes(type))requireSourceAccess();const request=++fileGeneration.current;setItems([]);setUploadItems([]);setSelectedItem('');setFileSelection(null);setMember('');setDialog(type);if(type==='json')setJson(JSON.stringify(spec,null,2));try{if(type==='example')void Promise.resolve().then(()=>client.formats()).then(value=>{if(request===fileGeneration.current)setFormats(value.categories);}).catch(()=>{});const response=type==='example'?await client.examples():type==='artifact'?await client.artifacts():type==='open'?await client.assets():null;if(response&&request===fileGeneration.current)setItems(response.items);}catch(error){if(request===fileGeneration.current)throw error;}}
 /** 上传与原位打开语义分别保留：复合文件夹（含 VTM/PVD）整批上传，其余逐份上传并按类型分流打开。 */
 async function openUploadedOutcome(item:UploadOutcomeItem){
  if(!item.asset_id)return;
  if(item.view&&item.view!=='mesh'){
   openDataFile({root_id:item.root_id||'_uploads',path:item.path||item.asset_id,name:item.name,file_name:item.name,display_path:item.oss_key},item.view as DataMode,true);
   return;
  }
  const token=workspace.fencingTokenRef?.current;
  await opened(()=>token!==undefined?client.appendAsset(id,item.asset_id!,undefined,token):client.appendAsset(id,item.asset_id!));
 }
 function cancelUpload(){uploadAbortRef.current?.abort();}
 function isAbortError(error:unknown):boolean{return (error instanceof DOMException&&error.name==='AbortError')||(error as {name?:string})?.name==='AbortError';}
 async function uploadFiles(files:File[],relativePaths?:string[]){
  if(!files.length)return;
  requireSourceAccess();
  const request=fileGeneration.current,sid=id,outcomes:UploadOutcomeItem[]=[];
  setUploadItems([]);
  const isCompositeBatch=files.length>1&&(!!relativePaths?.some(p=>p.includes('/'))||files.some(f=>{const dot=f.name.lastIndexOf('.');return dot>0&&COMPOSITE_UPLOAD_EXTS.has(f.name.slice(dot).toLowerCase());}));
  let openedMesh=false,cancelled=false;

  const openOne=async(uploaded:Data,entry:UploadOutcomeItem):Promise<UploadOutcomeItem>=>{
   const view=uploaded.view||uploaded.artifact?.view||'mesh';
   const next:UploadOutcomeItem={
    ...entry,
    name:uploaded.artifact?.name||entry.name,
    asset_id:uploaded.artifact_id,
    view,
    root_id:uploaded.root_id,
    path:uploaded.path,
    oss_key:uploaded.oss_key,
    blocks:uploaded.blocks,
    percent:100,
    phase:undefined,
    status:'done',
   };
   if(request!==fileGeneration.current||sid!==identityRef.current)return next;
   requireSourceAccess();
   if(view!=='mesh'){
    openDataFile({root_id:uploaded.root_id||'_uploads',path:uploaded.path||uploaded.artifact_id,name:next.name,file_name:next.name,display_path:uploaded.oss_key},view as DataMode,true,true);
    return {...next,status:'opened'};
   }
   const token=workspace.fencingTokenRef?.current;
   await run(()=>token!==undefined?client.appendAsset(sid,uploaded.artifact_id,undefined,token):client.appendAsset(sid,uploaded.artifact_id));
   openedMesh=true;
   return {...next,status:'opened'};
  };

  if(isCompositeBatch){
   const primary=files.find(f=>{const dot=f.name.lastIndexOf('.');return dot>0&&COMPOSITE_UPLOAD_EXTS.has(f.name.slice(dot).toLowerCase());})||files[0];
   const totalBytes=files.reduce((sum,file)=>sum+(file.size||0),0);
   let entry:UploadOutcomeItem={id:'upload-batch',name:primary.name,status:'uploading',percent:0,loaded:0,total:totalBytes,phase:'uploading'};
   setUploadItems([entry]);
   const controller=new AbortController();
   uploadAbortRef.current=controller;
   setCanCancelUpload(true);
   try{
    let response:Awaited<ReturnType<VisClient['upload']>>;
    try{
     response=await client.upload(files,controller.signal,{relativePaths,onProgress:progress=>{
      if(request!==fileGeneration.current)return;
      entry={...entry,percent:progress.percent,loaded:progress.loaded,total:progress.total||totalBytes,phase:progress.phase};
      setUploadItems([entry]);
     }});
    }finally{
     if(uploadAbortRef.current===controller){uploadAbortRef.current=null;setCanCancelUpload(false);}
    }
    const uploadedList=response.items||[];
    if(!uploadedList.length)throw new Error('上传未返回资源身份');
    if(request===fileGeneration.current){entry={...entry,percent:99,phase:'processing'};setUploadItems([entry]);}
    for(const [idx,uploaded]of uploadedList.entries()){
     if(request!==fileGeneration.current||sid!==identityRef.current)return;
     const item=await openOne(uploaded,{id:`upload-batch-${idx}`,name:uploaded.artifact?.name||primary.name,status:'uploading',percent:99,phase:'processing'});
     outcomes.push(item);
     setUploadItems([...outcomes]);
    }
   }catch(error){
    if(isAbortError(error)){
     cancelled=true;
     entry={...entry,status:'cancelled',phase:undefined,error:undefined};
    }else{
     entry={...entry,status:'failed',phase:undefined,error:(error as Error).message};
    }
    outcomes.push(entry);
    setUploadItems([...outcomes]);
   }
  }else{
   for(const [index,file]of files.entries()){
    if(request!==fileGeneration.current||sid!==identityRef.current)break;
    const totalBytes=file.size||0;
    let item:UploadOutcomeItem={id:`upload-${index}`,name:file.name,status:'uploading',percent:0,loaded:0,total:totalBytes,phase:'uploading'};
    setUploadItems([...outcomes,item]);
    const controller=new AbortController();
    uploadAbortRef.current=controller;
    setCanCancelUpload(true);
    try{
     let response:Awaited<ReturnType<VisClient['upload']>>;
     try{
      response=await client.upload([file],controller.signal,{onProgress:progress=>{
       if(request!==fileGeneration.current)return;
       item={...item,percent:progress.percent,loaded:progress.loaded,total:progress.total||totalBytes,phase:progress.phase};
       setUploadItems([...outcomes,item]);
      }});
     }finally{
      if(uploadAbortRef.current===controller){uploadAbortRef.current=null;setCanCancelUpload(false);}
     }
     const uploaded=response.items[0];
     if(!uploaded)throw new Error('上传未返回资源身份');
     if(request===fileGeneration.current){item={...item,percent:99,phase:'processing'};setUploadItems([...outcomes,item]);}
     item=await openOne(uploaded,item);
    }catch(error){
     if(isAbortError(error)){
      cancelled=true;
      item={...item,status:'cancelled',phase:undefined,error:undefined};
      if(request!==fileGeneration.current||sid!==identityRef.current)return;
      outcomes.push(item);
      setUploadItems([...outcomes]);
      break;
     }
     item={...item,status:'failed',phase:undefined,error:(error as Error).message};
    }
    if(request!==fileGeneration.current||sid!==identityRef.current)return;
    outcomes.push(item);
    setUploadItems([...outcomes]);
   }
  }
  if(request!==fileGeneration.current||sid!==identityRef.current)return;
  const succeededCount=outcomes.filter(value=>value.status==='opened').length;
  const totalUnits=isCompositeBatch?Math.max(1,outcomes.length):files.length;
  if(openedMesh){setAsset(undefined);setSavedSpec('');}
  setNotice(cancelled?(succeededCount>0?`已取消后续上传：已完成 ${succeededCount}/${totalUnits}`:'已取消上传'):`上传打开：${succeededCount}/${totalUnits} 成功`);
  if(openedMesh){const next=await refresh();setSelected(next.snapshot.spec.pipeline.at(-1)?.id||'');}
  if(outcomes.length>0&&outcomes.every(value=>value.status==='opened'))closeDialog();
 }
 async function opened(action:()=>Promise<any>){requireSourceAccess();const max=limitsRef.current.maxSessionAssets;if(sourcesCountRef.current+assetsRef.current.length>=max){const message=`单个会话最多只能加载 ${max} 个可视化资产，请先移除部分资产后再添加`;quick(message);throw new Error(message);}const request=fileGeneration.current,sid=id;ownMutationActiveRef.current++;try{const result=await run(action);if(request!==fileGeneration.current||sid!==identityRef.current)return;if(result&&typeof result.workspace_revision==='number'&&result.workspace_revision>0)autoSaveRef.current?.markSaved(result.workspace_revision);setDrafts({});setAsset(undefined);setSavedSpec('');setActiveData(null);closeDialog();setNotice('已打开，原始资源保持原位');const next=await refresh();if(typeof next.scene_revision==='number')ownSceneRevsRef.current.add(next.scene_revision);setSelected(next.snapshot.spec.pipeline.at(-1)?.id||next.snapshot.spec.sources.at(-1)?.id||'');}finally{ownMutationActiveRef.current=Math.max(0,ownMutationActiveRef.current-1);}}
 async function save(newAsset=false){const request=fileGeneration.current,sid=id;if(!spec)throw new Error('场景尚未就绪');await workspace.whenIdle();const latest=await refresh();const saved=await run(()=>client.save(name,latest.snapshot.spec,newAsset?undefined:asset),false);if(request!==fileGeneration.current||sid!==identityRef.current)return;setAsset(saved);setSavedSpec(canonical(latest.snapshot.spec));closeDialog();setNotice(`已保存 ${saved.name} · r${saved.revision}`);}
 async function openSaved(){const request=fileGeneration.current,sid=id;const value=await client.asset(selectedItem);if(request!==fileGeneration.current||sid!==identityRef.current)return;if(!value.spec)throw new Error('保存配置缺少固定spec');await command({operation:'apply',spec:value.spec});if(request!==fileGeneration.current||sid!==identityRef.current)return;setAsset(value);setName(value.name);setSavedSpec(canonical(value.spec));setDrafts({});closeDialog();}
 async function remove(identity=selected){invalidatePick();if(drafts[identity]?.isNew){if(identity===selected)await cancelDraft();return;}const value=await client.query<Data>(id,{operation:'delete_preview',id:identity});setSelected(identity);setItems(value.affected||[]);setDialog('delete');}
 async function visibility(identity:string,probe=false){const sid=id,authority=planeDragAuthority.current,current=spec?.layers.find(x=>x.input===identity&&x.view===activeView),enabled=probe?!(spec?.probes?.find(x=>x.id===identity)?.views?.[String(activeView)] as Data|undefined)?.visible:!current?.visible;await command({operation:probe?'probe_visibility':'display',id:identity,view:activeView,visible:enabled});if(!enabled&&identity===selectedRef.current&&sid===identityRef.current&&authority===planeDragAuthority.current)await hidePreview();}
 /** 即时工具栏不改参数草稿；属性面板则直到Apply才提交。 */
 async function immediate(changes:Data){if(draft?.isNew)throw new Error('请先应用新对象');await command({operation:'display',id:selected,view:activeView,...changes});}
 async function query(operation:'probe'|'temporal'='probe'){if(!node)return;const result=kind==='plot_over_line'?await command({operation:'plot_over_line',input:node.input,...node.parameters}):await run(()=>client.query<Data>(id,{operation,input:node.input,positions:[node.position||[0,0,0]],...(operation==='probe'?{fields:node.fields}:{})}),false);setQueryResult(result);if(operation==='temporal')setHistory(result.chart||{});if(kind==='plot_over_line'){const value=await client.query<Data>(id,{operation:'chart_data',id:node.id});chartIntent.current=value;setChart(value);setQueryResult(value);}await refresh();}
 async function chartUpdate(changes:Data){if(!node)return;const request=++chartRequest.current,identity=node.id,sid=id;const next={...chartIntent.current,...changes};chartIntent.current=next;setChart(next);const settings={x_array:next.x_array,y_arrays:next.y_arrays};await command({operation:'chart_update',id:identity,view:activeView,chart:settings});const value=await client.query<Data>(sid,{operation:'chart_data',id:identity,chart:settings});if(request===chartRequest.current&&identityRef.current===sid){chartIntent.current=value;setChart(value);setQueryResult(value);}}
 async function exportNow(){await workspace.whenIdle();if(!asset)throw new Error('请先保存配置，再导出固定修订');const current=await refresh();if(canonical(current.snapshot.spec)!==savedSpec)throw new Error('画面有未保存改动，请先保存当前配置');const options={...exportOptions};const currentActive=typeof current.snapshot.spec.time?.active_source==='string'?current.snapshot.spec.time.active_source:'';const currentSourceTimes=(current.snapshot.source_times||{}) as Record<string,number[]>;const currentTimes=(currentActive&&currentSourceTimes[currentActive]?.length)?currentSourceTimes[currentActive]:current.snapshot.times;if(['png_sequence','mp4'].includes(options.format)&&!manualTimes)options.times=animationTimes(currentTimes,animation.start,animation.stop,animation.stride,animation.reverse);if(options.view==='all')delete options.view;else options.view=Number(options.view);if(options.format==='csv'){if(!node)throw new Error('请选择Probe或线段提取');Object.assign(options,kind==='plot_over_line'?chart.export_options||{operation:'plot_over_line',source:node.id,x_array:chart.x_array,y_arrays:chart.y_arrays}:{operation:'probe',input:node.input,positions:[node.position||[0,0,0]],fields:node.fields});}const result=await run(()=>client.export(asset,options),false);setJob(result);closeDialog();if(result.status==='succeeded')onExportReady?.(result);}
 async function record(){await workspace.whenIdle();if(recording){recorder.current?.stop();return;}if(!asset)throw new Error('请先保存固定修订再录制');const current=await refresh();if(canonical(current.snapshot.spec)!==savedSpec)throw new Error('画面有未保存改动，请先保存');if(recordingAbort.current)throw new Error('录制正在启动');const fixed={...asset},controller=new AbortController();recordingAbort.current=controller;try{const started=await startRecording(captures.current.get(activeView)||(()=>{throw new Error('真实视口尚未连接');})(),async blob=>{recordingAbort.current=null;recorder.current=null;setRecording(false);const result=await run(()=>client.recording(fixed,blob),false);setJob(result);onExportReady?.(result);setNotice('实际视口录制已保存');},message=>{recordingAbort.current=null;recorder.current=null;setRecording(false);setError(message);},controller.signal);if(controller.signal.aborted){started.cancel();return;}recorder.current=started;setRecording(true);}catch(error){if(recordingAbort.current===controller)recordingAbort.current=null;throw error;}}
 async function pick(value:Data,viewId=activeView){
  if(!node||pickAuthority.current.scope!==pickScope||pickAuthority.current.client!==client)return;
  const sequence=++pickSequence.current,authority=pickAuthority.current;
  const current=()=>sequence===pickSequence.current&&authority===pickAuthority.current;
  try{
   const picked=await client.query<Data>(id,{operation:'scene_pick',view:viewId,x:value.x,y:value.y,normalized:true,...(value.ray?{ray:value.ray}:{}),width:Math.max(1,Math.round(value.width)),height:Math.max(1,Math.round(value.height)),...(kind==='probe'?{input:node.input}:{})});
   if(!current())return;
   if(picked.hit&&kind==='probe')editNode({...node,position:picked.position});else if(picked.id)setSelected(picked.id);
  }catch(error){if(current())throw error;}
 }
 /** 手柄拖动只调用服务端几何变换；最终参数保留为待Apply草稿。 */
 async function dragPlane(handle:string,start:number[][],end:number[][]){
  const current=nodeRef.current;if(!current?.parameters)return;
  const identity=current.id,sid=id,parameters:Data=current.parameters,authority=planeDragAuthority.current,generation=planeDragGeneration.current;
  const isCurrent=()=>generation===planeDragGeneration.current&&authority===planeDragAuthority.current&&identity===selectedRef.current&&sid===identityRef.current;
  let result:Data;
  try{result=await command({operation:'plane_drag',input:current.input,view:activeView,origin:parameters.origin,normal:parameters.normal,handle,start,end},false);}
  catch(error){if(isCurrent())throw error;return;}
  if(!isCurrent()||!result)return;editNode({...current,parameters:{...parameters,origin:result.origin,normal:result.normal}},true);
  const appliedGeneration=planeDragGeneration.current;
  try{await refresh();}catch(error){if(appliedGeneration===planeDragGeneration.current&&authority===planeDragAuthority.current)throw error;}
 }
 /** 取消、失焦或卸载先撤销父回调；正常mouseup在末次回执处理后才释放。 */
 function planeDraggingChange(value:boolean){if(!value)invalidatePlaneDrag();setDragging(value);}

 /** 服务器数据文件以数据视图打开；同一文件再次打开只切过去；超出单会话资产上限时阻止新增并提示。 */
 openDataRef.current=(item,mode,openWindow=true)=>openDataFile(item,mode,openWindow);
 function openDataFile(item:{root_id:string;path:string;name?:string;file_name?:string;display_path?:string;version_id?:string;job_id?:string},mode?:DataMode,openWindow=true,keepDialog=false){const key=`${item.root_id}:${item.path}`;const label=item.name||item.path.split('/').pop()||item.path;const asset:DataAsset={key,name:label,file_name:item.file_name,display_path:item.display_path,version_id:item.version_id,job_id:item.job_id,root_id:item.root_id,path:item.path};const known=assetsRef.current.some(value=>value.key===key);if(!known&&sourcesCountRef.current+assetsRef.current.length>=limitsRef.current.maxSessionAssets){quick(`单个会话最多只能加载 ${limitsRef.current.maxSessionAssets} 个可视化资产，请先移除部分资产后再添加`);return false;}commitAssets(known?assetsRef.current.map(value=>value.key===key?{...value,name:item.name||value.name,file_name:item.file_name||value.file_name,display_path:item.display_path||value.display_path,version_id:item.version_id||value.version_id,job_id:item.job_id||value.job_id}:value):[...assetsRef.current,asset]);if(openWindow){showAsset(asset,mode||defaultDataMode(item.file_name||item.path));if(!selectedRef.current)setSelectedDataAsset(key);}if(!keepDialog)closeDialog();return true;}
 /** 导入后保留「默认开一个窗口」：已在同类窗口里就切过去；当前选中的是合适的空白窗口就放进去；否则按默认视图新开并退出单视图。 */
 function showAsset(asset:DataAsset,mode:DataMode){const windows=windowsRef.current;const existing=windows.find(w=>w.mode===mode&&w.assets.includes(asset.key));if(existing){focusData(existing.key);return;}const active=windows.find(w=>w.key===activeDataRef.current);if(active&&!active.assets.length&&assetFits(asset,active.mode)){commitWindows(windows.map(w=>w.key===active.key?{...w,assets:[asset.key]}:w));focusData(active.key);return;}const key=`data-${++windowSeq.current}`;const nextWindows=[...windows,{key,mode,assets:[asset.key]}];commitWindows(nextWindows);focusData(key);if((spec?.views.length??0)+nextWindows.length>=2&&viewLayout==='single')selectLayout(lastMultiLayout.current);}
 /** 新建空白数据视图，类型新建时定下，资产从左侧小眼睛放进来；若原在单视图则自动分屏立即呈现。 */
 function createWindow(mode:DataMode){const key=`data-${++windowSeq.current}`;const nextWindows=[...windowsRef.current,{key,mode,assets:[]}];commitWindows(nextWindows);focusData(key);if((spec?.views.length??0)+nextWindows.length>=2&&viewLayout==='single')selectLayout(lastMultiLayout.current);}
 /** 新建三维或折线视图：始终切焦点到新窗口并自动退出单视图，防止新窗口被 display:none 隐藏。 */
 async function createSceneView(params:{view_type:'render'|'line_chart';direction?:'horizontal'|'vertical';blank?:boolean;source?:string}){
  const beforeIds=new Set(spec.views.map(v=>v.id));
  const receipt=await command({operation:'view_create',...viewArg,...params});
  const updatedViews:View[]=receipt?.spec?.views||receipt?.snapshot?.spec?.views||state?.snapshot?.spec?.views||[];
  const created=updatedViews.find(v=>!beforeIds.has(v.id))||updatedViews.at(-1);
  if(created)activateView(created.id);
  const nextCount=Math.max(updatedViews.length,spec.views.length+1)+windowsRef.current.length;
  if(nextCount>=2){
   if(params.direction==='vertical')selectLayout('rows');
   else if(params.direction==='horizontal')selectLayout('columns');
   else if(viewLayout==='single')selectLayout(lastMultiLayout.current);
  }
 }
 const assetKind=(asset:DataAsset)=>asset.result?'分析结果':formatLabel(asset.file_name||asset.path);
 /** 小眼睛只作用于当前选中的视图：不合适的类型只提示，不做改动；单资产视图直接替换；折线最多叠加 4 个。 */
 function toggleAsset(asset:DataAsset){const displayName=parseDataAssetMeta(asset).displayName;const windows=windowsRef.current;const target=windows.find(w=>w.key===activeDataRef.current);if(!target){const shown=spec?.views.find(v=>v.id===activeView);if(!shown){quick('当前没有视图，请先在右上角新建视图');return;}quick(`类型不合适：「${displayName}」是${assetKind(asset)}，${shown.type==='line_chart'?'线段折线图':'三维视图'}显示不了`);return;}if(target.assets.includes(asset.key)){commitWindows(windows.map(w=>w.key===target.key?{...w,assets:w.assets.filter(k=>k!==asset.key)}:w));return;}if(!assetFits(asset,target.mode)){quick(`类型不合适：「${displayName}」是${assetKind(asset)}，${MODE_LABEL[target.mode]}视图显示不了`);return;}const max=MODE_MAX[target.mode];if(max===1&&target.assets.length){const old=assetsRef.current.find(a=>a.key===target.assets[0]);commitWindows(windows.map(w=>w.key===target.key?{...w,assets:[asset.key]}:w));quick(`${MODE_LABEL[target.mode]}视图一次只显示一个文件，已把「${old?parseDataAssetMeta(old).displayName:'原文件'}」换成「${displayName}」`,'info');return;}if(target.assets.length>=max){quick(`${MODE_LABEL[target.mode]}最多叠加 ${max} 个，请先隐藏一个`);return;}commitWindows(windows.map(w=>w.key===target.key?{...w,assets:[...w.assets,asset.key]}:w));}
 /** 从资产中移除：同时从所有窗口撤下，窗口本身保留为空白。 */
 function removeAsset(key:string){const asset=assetsRef.current.find(a=>a.key===key);commitAssets(assetsRef.current.filter(a=>a.key!==key));commitWindows(windowsRef.current.map(w=>({...w,assets:w.assets.filter(k=>k!==key)})));if(selectedDataAsset===key)setSelectedDataAsset(null);if(asset)quick(`已从资产中移除「${parseDataAssetMeta(asset).displayName}」，并从所有视图撤下`,'info');}
 /** 案例按类别分流：网格进三维场景，其余在对应数据视图打开，统一登记到左侧可视化资产。 */
 function openExample(identity:string){const item=(items as ExampleItem[]).find(value=>value.id===identity);if(!item)return;if(item.view!=='mesh'&&item.root_id&&item.path){openDataFile({root_id:item.root_id,path:item.path,name:item.name},item.view);setNotice(`已在${{tensor:'张量',table:'表格',chart:'折线',text:'文本',image:'图片',video:'视频'}[item.view]}视图打开案例`);return;}const token=workspace.fencingTokenRef?.current;safe(()=>opened(()=>token!==undefined?client.openExample(id,identity,token):client.openExample(id,identity)));}
 /** 探针/线段结果在数据区开一个表格视图；同一对象只开一个，再点就切过去。 */
 function openResultView(identity:string){const target=[...(spec?.pipeline||[]),...(spec?.probes||[])].find(n=>n.id===identity);if(!target)return;const key=`result:${identity}`,name=target.name||target.id;const asset:DataAsset={key,name:`${name} 表格`,root_id:'',path:`${name} 的提取结果`,result:{node:identity,kind:target.type?'plot_over_line':'probe'}};if(!assetsRef.current.some(a=>a.key===key))commitAssets([...assetsRef.current,asset]);showAsset(asset,'table');}
 /** 关闭窗口不影响资产；没有三维视图时焦点落到剩下的最后一个数据窗口。 */
 function closeWindow(key:string){const remaining=windowsRef.current.filter(w=>w.key!==key);commitWindows(remaining);if(activeDataRef.current===key)focusData(!spec?.views.length&&remaining.length?remaining[remaining.length-1].key:null);}
 /** 选中对象变了就把属性页签切到它最常用的一页；三维来源默认看「来源」属性。 */
 const selectedSource=spec?.sources.find(s=>s.id===selected);
 const inspectedDataAsset=selectedDataAsset?dataAssets.find(a=>a.key===selectedDataAsset)||null:null;
 useEffect(()=>{setPropertyTab(selectedSource?'source':kind==='surface'?'display':'parameters');},[selected,!!selectedSource]);
 /** ⌘F / Ctrl+F 在工作台内聚焦对象搜索。 */
 useEffect(()=>{const element=root.current;if(!element)return;const key=(event:KeyboardEvent)=>{if((event.metaKey||event.ctrlKey)&&event.key.toLowerCase()==='f'&&panels.left){event.preventDefault();treeSearch.current?.focus();}};element.addEventListener('keydown',key);return()=>element.removeEventListener('keydown',key);},[panels.left]);
 const allNodes=[...spec.pipeline,...(spec.probes||[]),...Object.values(drafts).filter(x=>x.isNew).map(x=>x.node)];
 /** 递归渲染管线依赖；来源行保持分组，不提供错误的全选眼睛。 */
 function tree(parent:string,depth=0):React.ReactNode{return allNodes.filter(n=>n.input===parent).map(n=>{if(view?.type==='line_chart'&&n.type!=='plot_over_line')return tree(n.id,depth+1);const isProbe=!n.type;const visible=targetWindow||!targetView?false:isProbe?((n.views as Data|undefined)?.[String(activeView)] as Data|undefined)?.visible:spec!.layers.find(l=>l.input===n.id&&l.view===activeView)?.visible;if(search&&!`${n.name} ${n.id} ${n.type}`.toLowerCase().includes(search.toLowerCase()))return tree(n.id,depth+1);return <div key={n.id} style={{paddingLeft:depth*10}}><div className={`vis-tree-node ${selected===n.id?'selected':''}`}><button aria-label={`${visible?'隐藏':'显示'} ${n.name||n.id}`} data-unfit={targetWindow?true:undefined} disabled={drafts[n.id]?.isNew} onClick={()=>{if(targetWindow){quick(`类型不合适：「${n.name||n.id}」是三维对象，${MODE_LABEL[targetWindow.mode]}视图显示不了`);return;}if(!targetView){quick('当前没有视图，请先在右上角新建视图');return;}safe(()=>visibility(n.id,isProbe));}}>{visible?<Eye size={16} aria-hidden="true"/>:<EyeOff size={16} aria-hidden="true"/>}</button>{(()=>{const Icon=analysisIcon(isProbe?'probe':String(n.type));return <Icon className="vis-tree-icon" size={14} strokeWidth={1.7} aria-hidden="true"/>;})()}<button className="vis-tree-label" onClick={()=>select(n.id)}>{n.name||n.id}{drafts[n.id]?' *':''}</button>{(()=>{const shown=spec!.layers.find(l=>l.input===n.id&&l.view===activeView);return shown?.field?<span className="vis-tree-swatch" title={`着色：${shown.field.name}`} aria-hidden="true"/>:null;})()}{n.type==='plot_over_line'&&!drafts[n.id]?.isNew&&(()=>{const chartView=spec!.views.find(v=>v.type==='line_chart'&&v.chart?.source===n.id);return <button className="vis-tree-badge" title={chartView?'切到它的折线图':'在新窗口画折线图'} aria-label={chartView?`查看 ${n.name||n.id} 折线图`:`为 ${n.name||n.id} 新建折线图`} disabled={!chartView&&spec!.views.length>=4} onClick={()=>chartView?activateView(chartView.id):safe(()=>command({operation:'view_create',view:activeView,view_type:'line_chart',source:n.id}))}><ArrowRight size={11} aria-hidden="true"/>图表</button>;})()}{n.type==='plot_over_line'&&!drafts[n.id]?.isNew&&<button className="vis-tree-badge" title="在表格视图查看取样数值" aria-label={`查看 ${n.name||n.id} 表格`} onClick={()=>{select(n.id);openResultView(n.id);}}><ArrowRight size={11} aria-hidden="true"/>表格</button>}{isProbe&&!drafts[n.id]?.isNew&&<button className="vis-tree-badge" title="在表格视图查看探针数值" aria-label={`查看 ${n.name||n.id} 表格`} onClick={()=>{select(n.id);openResultView(n.id);}}><ArrowRight size={11} aria-hidden="true"/>表格</button>}<button className="vis-tree-delete" aria-label={`删除 ${n.name||n.id}`} title="删除对象及下游依赖" disabled={drafts[n.id]?.isNew} onClick={()=>safe(()=>remove(n.id))}><Trash2 size={14} aria-hidden="true"/></button></div>{tree(n.id,depth+1)}</div>;});}
 const toolDisabled=(k:string)=>!selected||busy||(['glyph','streamline'].includes(k)&&!fields.some(f=>f.components===3))||(['isosurface','contour'].includes(k)&&!fields.length);
 const fileItems:[string,string][]=[['server','打开服务器文件'],['upload','上传文件并打开'],['artifact','打开已上传资源'],['example','选择案例导入']];
 const configItems:[string,string][]=[['open','打开保存配置'],['save','保存配置'],['json','场景JSON'],['export','导出结果']];
 const fileDisabled=(key:string)=>!connected||!sourceAccess&&['server','upload','artifact','example'].includes(key);
 /** 一大两小：当前窗口（三维、折线或数据视图）占上方约 62%，其余窗口在下方平分。只改摆放，不动后端分割树。 */
 /** 全部可切换的视口清单：单视图多窗口时在窗口标题栏切换，避免顶部再铺一层重复的视图 Tab 栏。 */
 const viewArg:{view?:number}=spec.views.some(v=>v.id===activeView)?{view:activeView}:{};
 /** 数据窗口名：一个资产用简短文件名，多个写「等 N 个」，空的写空白类型。 */
 const windowName=(w:DataWindow)=>{const names=w.assets.map(k=>{const found=dataAssets.find(a=>a.key===k);return found?parseDataAssetMeta(found).displayName:'';}).filter(Boolean);return names.length?names.length>1?`${names[0]} 等 ${names.length} 个`:names[0]:`空白${MODE_LABEL[w.mode]}视图`;};
 /** 小眼睛的作用对象：选中的数据窗口优先，否则是当前三维 / 折线视图；都没有就为空。 */
 const targetWindow=dataWindows.find(w=>w.key===activeData),targetView=targetWindow?undefined:spec.views.find(v=>v.id===activeView);
 const targetLabel=targetWindow?windowName(targetWindow):targetView?(targetView.name||`RenderView${targetView.id+1}`):'';
 const windowItems=[...spec.views.map(v=>({key:`view:${v.id}`,label:v.name||`RenderView${v.id+1}`})),...dataWindows.map(d=>({key:`data:${d.key}`,label:windowName(d)}))];
 const switchWindow=(key:string)=>{if(key.startsWith('data:'))focusData(key.slice(5));else activateView(Number(key.slice(5)));};
 const windowKeys=windowItems.map(item=>item.key);
 const focusKey=activeData&&dataWindows.some(d=>d.key===activeData)?`data:${activeData}`:`view:${activeView}`;
 const effectiveLayout=resolveStageLayout(viewLayout,windowKeys.length);
 const stageBoxes=computeStageBoxes(windowKeys,effectiveLayout,focusKey);
 const layoutButtons=layoutButtonInfos(windowKeys.length);
 const toggleMaximize=(key:string)=>{switchWindow(key);if(windowKeys.length<=1)return;if(effectiveLayout==='single')selectLayout(lastMultiLayout.current);else selectLayout('single');};
 /** 渲染就绪栅栏：聚合所有可见三维视口与非三维数据窗口的完成态，供外部精确等待后再截图。 */
 const targetSceneRev=state?.scene_revision??0,targetUiRev=state?.ui_revision??0;
 const reuse=visibilityOnly.current;
 const targetPresRev=reuse?.session===id&&reuse.scene===targetSceneRev&&reuse.presentation===state?.presentation_revision?reuse.geometry:state?.presentation_revision??0;
 const visibleRenderViews=spec.views.filter(v=>v.type!=='line_chart'&&!!stageBoxes[`view:${v.id}`]);
 const anyDataWindowBusy=dataWindows.some(w=>!!busyDataWindows[w.key]);
 useEffect(()=>{if(connected&&hydratedUiRev>=targetUiRev&&!anyDataWindowBusy)setSettledUiRev(targetUiRev);},[connected,hydratedUiRev,targetUiRev,anyDataWindowBusy,dataWindows.length]);
 const allViewsSettled=visibleRenderViews.length===0||visibleRenderViews.every(v=>(settledViews[v.id]?.scene??-1)>=targetSceneRev&&(settledViews[v.id]?.pres??-1)>=targetPresRev);
 const renderedSceneRevision=connected?(visibleRenderViews.length===0?targetSceneRev:Math.min(...visibleRenderViews.map(v=>settledViews[v.id]?.scene??-1))):undefined;
 const renderBusy=!connected||sessionBusy||!allViewsSettled||anyDataWindowBusy||settledUiRev<targetUiRev;
 const boxStyle=(box:number[])=>({left:`${box[0]*100}%`,top:`${box[1]*100}%`,width:`${box[2]*100}%`,height:`${box[3]*100}%`});
 const featureGroups:FeatureGroup[]=[
  {name:'文件',items:[...(onJobImport?[{id:'job-import',label:jobImportCount?`${jobImportLabel}（${jobImportCount} 个可导入）`:jobImportLabel,icon:Download,run:onJobImport,disabled:!connected}]:[]),...[...fileItems,...configItems].map(([key,label])=>({id:key,label,icon:fileItems.some(([k])=>k===key)?FolderOpen:FileText,disabled:fileDisabled(key),run:()=>beforeFile(()=>fileAction(key))})),{id:'录制',label:recording?'停止录制':'录制实际视口',icon:CircleDot,run:()=>safe(record)}]},
  {name:'分析',items:Object.entries(TOOL_LABELS).filter(([k])=>k!=='surface').map(([k,label])=>({id:k,label,icon:analysisIcon(k),disabled:toolDisabled(k),run:()=>safe(()=>begin(k))}))},
  {name:'视图',items:[{label:'左右分割',icon:Columns2,disabled:busy||spec.views.length>=4,run:()=>safe(()=>createSceneView({view_type:'render',direction:'horizontal',blank:true}))},{label:'上下分割',icon:Rows2,disabled:busy||spec.views.length>=4,run:()=>safe(()=>createSceneView({view_type:'render',direction:'vertical',blank:true}))},{label:'新建折线图窗',icon:ChartNoAxesCombined,disabled:busy||spec.views.length>=4,run:()=>safe(()=>createSceneView({view_type:'line_chart'}))},{label:'适窗',icon:Maximize,disabled:!viewArg.view&&viewArg.view!==0,run:()=>safe(()=>command({operation:'camera',view:activeView}))}]},
  {name:'播放',items:[{label:'正放',icon:Play,disabled:!activeTimeline.length||busy,run:()=>safe(()=>command({operation:'playback',action:'play',direction:1},false))},{label:'暂停',icon:Pause,disabled:!activeTimeline.length||busy,run:()=>safe(()=>command({operation:'playback',action:'pause'},false))},{label:'停止',icon:Square,disabled:!activeTimeline.length||busy,run:()=>safe(()=>command({operation:'playback',action:'stop'},false))}]},
 ];
 const lockState=workspace.lock??null;
 const restoreWarnings=workspace.restoreWarnings??[];
 const lockedByOther=isWritable&&Boolean(lockState?.locked&&!lockState.is_owner);
 const isLockOwner=isWritable&&Boolean(lockState?.is_owner);
 const lockHolderName=lockState?.holder_username||lockState?.holder_user_id||'其他成员';
 const savedRevDisplay=Math.max(workspace.workspaceRevision??0,autoSaveStatus.lastSavedRevision,lockState?.is_owner?(lockState.saved_revision||0):0);
 const lockMode:'readonly'|'locked'|'editing'|'browsing'=!isWritable?'readonly':lockedByOther?'locked':isLockOwner?'editing':'browsing';
 async function finishEditing(){
  const res=await workspace.releaseLock();
  if(res&&res.workspace_revision>0)autoSaveRef.current?.markSaved(res.workspace_revision);
  else autoSaveRef.current?.reset(savedRevDisplay);
  setNotice('已保存并释放编辑锁，其他成员现在可以编辑');
 }
 async function confirmTakeover(){
  const res=await workspace.takeoverLock();
  closeDialog();
  if(res?.synced_revision)autoSaveRef.current?.markSaved(res.synced_revision);
  else autoSaveRef.current?.reset(workspace.workspaceRevision);
  setNotice('已同步原编辑者最新改动并接管编辑锁');
 }
 async function loadLatestRevision(){
  const res=await workspace.restoreWorkspace();
  if(res?.workspace_revision)autoSaveRef.current?.markSaved(res.workspace_revision);
  setNotice(`已加载任务工作区最新版本 r${res?.workspace_revision??workspace.workspaceRevision}`);
 }
 const importBadge=jobImportCount?<span className="vis-count-badge">{jobImportCount} 个可导入</span>:null;
 return <div className="vis-workbench" data-embedded={embedded||undefined} data-vis-theme={appliedTheme} ref={root} data-session-id={id} data-session-status={status} data-lock-mode={lockMode} data-workspace-revision={savedRevDisplay} data-scene-revision={state?.scene_revision} data-rendered-scene-revision={renderedSceneRevision!==undefined&&renderedSceneRevision>=0?renderedSceneRevision:undefined} data-ui-revision={state?.ui_revision??0} data-rendered-ui-revision={connected?settledUiRev:undefined} data-render-busy={String(renderBusy)} style={{'--vis-left-w':panels.left?`${leftWidth}px`:undefined,'--vis-right-w':panels.right?`${rightWidth}px`:undefined} as React.CSSProperties}>
 <header className="vis-topbar">
  {!embedded&&<h1 className="vis-title">三维物理场可视化</h1>}
  <nav className="vis-topbar-menus" data-aligned={panels.left&&embedded||undefined} aria-label="菜单"><details className="vis-file-menu" ref={fileMenu}><summary>文件<ChevronDown size={12} aria-hidden="true"/></summary><nav>{onJobImport&&<button disabled={!connected} onClick={()=>{if(fileMenu.current)fileMenu.current.open=false;onJobImport();}}>{jobImportLabel}</button>}{[['server','打开服务器文件'],['upload','上传文件并打开'],['artifact','打开已上传资源'],['example','选择案例导入'],['open','打开保存配置'],['json','场景JSON'],['save','保存配置'],['export','导出结果']].map(([key,label])=><button disabled={!connected||!sourceAccess&&["server","upload","artifact","example"].includes(key)} aria-label={label} key={key} onClick={()=>{if(fileMenu.current)fileMenu.current.open=false;beforeFile(()=>fileAction(key));}}>{label}</button>)}<button onClick={()=>{if(fileMenu.current)fileMenu.current.open=false;safe(record);}}>{recording?'停止录制':'录制实际视口'}</button></nav></details>
   <Menu label="对象" className="vis-object-menu"><button disabled={!node} onClick={()=>{setName(node?.name||'');setDialog('rename');}}><Pencil size={15} aria-hidden="true"/>重命名对象</button><button disabled={!node||draft?.isNew} onClick={()=>safe(()=>command({operation:'object_copy',id:selected}))}><Copy size={15} aria-hidden="true"/>复制对象</button><button disabled={!node||draft?.isNew||!spec.pipeline.some(n=>n.id===selected)&&!(spec.probes||[]).some(n=>n.id===selected)} onClick={()=>safe(()=>visibility(selected,!node?.type))}><Eye size={15} aria-hidden="true"/>显示 / 隐藏</button><button disabled={!node} onClick={()=>safe(()=>remove())}><Trash2 size={15} aria-hidden="true"/>删除对象</button></Menu>
   <button className="vis-menu-shortcut" aria-label="导出结果菜单" title="导出结果" onClick={()=>beforeFile(()=>fileAction('export'))}>导出<Download size={13} aria-hidden="true"/></button></nav>
  <div className="vis-analysis-tools" role="group" aria-label="分析">{Object.entries(TOOL_LABELS).filter(([k])=>k!=='surface'&&toolbar.pins.includes(`分析/${k}`)).map(([k,label])=><AnalysisTool kind={k} label={label} key={k} disabled={toolDisabled(k)} aria-pressed={!!node&&kind===k} onClick={()=>safe(()=>begin(k))}/>)}</div><PinnedTools groups={featureGroups.filter(group=>group.name!=='分析')} pins={toolbar.pins}/><AllFeatures groups={featureGroups} pins={toolbar.pins} onPin={toolbar.toggle} onResetPins={toolbar.reset} customized={toolbar.customized}/>
  <span className="vis-topbar-spacer"/>
  <div className="vis-topbar-views" data-aligned={panels.right&&embedded||undefined}>
   <Menu label="新建视图" icon={Plus} align="end" className="vis-new-view"><button disabled={busy||spec.views.length>=4} title="新建空白三维视图，从左侧点小眼睛显示网格" onClick={()=>safe(()=>createSceneView({view_type:'render',direction:'horizontal',blank:true}))}><Columns2 size={15} aria-hidden="true"/>空白三维视图（左右）</button><button disabled={busy||spec.views.length>=4} title="新建空白三维视图，从左侧点小眼睛显示网格" onClick={()=>safe(()=>createSceneView({view_type:'render',direction:'vertical',blank:true}))}><Rows2 size={15} aria-hidden="true"/>空白三维视图（上下）</button><button disabled={busy||spec.views.length>=4} onClick={()=>safe(()=>createSceneView({view_type:'line_chart'}))}><ChartNoAxesCombined size={15} aria-hidden="true"/>线段折线图</button>{DATA_MODES.map(item=><button key={item.mode} onClick={()=>createWindow(item.mode)} title={item.hint}><item.icon size={15} aria-hidden="true"/>空白{MODE_LABEL[item.mode]}视图</button>)}<button disabled={!node||draft?.isNew||!['probe','plot_over_line'].includes(kind)} title="选中探针或线段提取后可用" onClick={()=>openResultView(selected)}><Table2 size={15} aria-hidden="true"/>结果表格（当前探针 / 线段）</button></Menu>
   <div className="vis-segmented vis-layout-buttons" role="group" aria-label="视图布局">{layoutButtons.map(info=>{const Icon={single:RectangleHorizontal,columns:Columns2,rows:Rows2,focus:LayoutPanelTop}[info.mode];return <button key={info.mode} type="button" className="vis-icon-button" aria-label={info.label} title={info.title} disabled={info.disabled} aria-pressed={!info.disabled&&effectiveLayout===info.mode} onClick={()=>selectLayout(info.mode)}><Icon size={15} strokeWidth={1.7} aria-hidden="true"/></button>;})}</div>
   <label className="vis-switch" title="多个三维视图同步相机"><input type="checkbox" role="switch" aria-label="相机联动" checked={!!spec.link_groups?.length} onChange={e=>{const v=e.target.checked;safe(async()=>{if(isPlaneFilter){setPreviewVisibility(previous=>({...previous,[previewKey]:false}));setPreview(null);}await command({operation:'link_views',views:v?spec.views.map(x=>x.id):[]});});}}/><span aria-hidden="true"/>相机联动</label>
  </div>
  {!embedded&&<><span className="vis-header-status">{connected?(busy?'处理中…':`r${state?.scene_revision}`):'—'}</span><ToolButton icon={RefreshCw} label="刷新状态" onClick={()=>safe(()=>refresh())}/></>}
 </header>
 {connected&&(lockedByOther||workspace.peerSaved||workspace.lockNotice||restoreWarnings.length>0)&&<div className="vis-collab-strip">
  {lockedByOther&&<div className="vis-collab-banner" data-state="locked" role="status"><Lock size={14} aria-hidden="true"/><span>只读浏览 · <strong>{lockHolderName}</strong> 正在编辑（视口旋转与播放不受影响）</span><button type="button" className="vis-collab-action" disabled={busy} onClick={()=>setDialog('takeover')}>接管编辑</button></div>}
  {!lockedByOther&&workspace.peerSaved&&workspace.peerSaved.revision>savedRevDisplay&&<div className="vis-collab-banner" data-state="update" role="status"><RefreshCw size={14} aria-hidden="true"/><span>有新版本 <strong>r{workspace.peerSaved.revision}</strong>{workspace.peerSaved.updatedBy?`（由 ${workspace.peerSaved.updatedBy} 保存）`:''}</span><button type="button" className="vis-collab-action" disabled={busy} onClick={()=>safe(loadLatestRevision)}>加载最新</button><button type="button" className="vis-collab-dismiss" aria-label="忽略新版本提示" onClick={workspace.dismissPeerSaved}>×</button></div>}
  {workspace.lockNotice&&<div className="vis-collab-banner" data-state="info" role="status"><span>{workspace.lockNotice}</span><button type="button" className="vis-collab-dismiss" aria-label="关闭锁状态提示" onClick={workspace.clearLockNotice}>×</button></div>}
  {restoreWarnings.length>0&&<div className="vis-collab-banner" data-state="warn" role="status"><span>恢复提示：{restoreWarnings.join('；')}</span><button type="button" className="vis-collab-dismiss" aria-label="关闭恢复告警" onClick={workspace.clearRestoreWarnings}>×</button></div>}
 </div>}
 {error&&state&&<div role="alert" className="vis-error">{error}{(status==='failed'||status==='lost')&&<button onClick={()=>void workspace.reconnect()}>重新连接</button>}<button aria-label="关闭错误" onClick={()=>setError('')}>×</button></div>}{notice&&<div role="status" className="vis-notice">{notice}<button aria-label="关闭通知" onClick={()=>setNotice('')}>×</button></div>}
 <div className="vis-body">
 <SidePanel side="left" open={panels.left} onToggle={()=>togglePanel('left')} onResize={setLeftWidth} label="资产面板" className="vis-pipeline" defaultWidth={268}>
  <div className="vis-panel-heading"><h2 aria-label="对象管线">可视化资产</h2><button type="button" className="vis-icon-button" aria-label="收起左侧面板" title="收起" onClick={()=>togglePanel('left')}><ChevronsLeft size={15} aria-hidden="true"/></button></div>
  <div className="vis-left-page"><label className="vis-tree-search"><Search size={15} aria-hidden="true"/><input ref={treeSearch} aria-label="搜索对象树" placeholder="搜索" value={search} onChange={e=>setSearch(e.target.value)}/><kbd>⌘F</kbd></label><div className="vis-eye-target" aria-live="polite">{targetLabel?<>当前显示作用于：<b>{targetLabel}</b></>:<>当前没有视图，资产仍保留，新建视图后可显示</>}</div><div className="vis-tree-scroll">{!spec.sources.length&&!dataAssets.length&&<div className="vis-empty-assets"><FolderOpen size={30} strokeWidth={1.3} aria-hidden="true"/><p>工作区为空</p><span>从文件菜单打开结果或导入案例</span></div>}{spec.sources.filter(source=>{if(!search)return true;const q=search.toLowerCase();const meta=parseSourceMeta(source);const selfMatch=`${meta.displayName} ${meta.versionId||''} ${meta.jobId||''} ${meta.relativePath||''} ${meta.fullType}`.toLowerCase().includes(q);const childMatch=allNodes.some(n=>n.input===source.id&&`${n.name} ${n.id} ${n.type}`.toLowerCase().includes(q));return selfMatch||childMatch;}).map(source=>{const meta=parseSourceMeta(source);const isSelected=!inspectedDataAsset&&selected===source.id;return <details className="vis-source" key={source.id} open><summary className={isSelected?'selected':undefined} title={assetTooltip(meta)} onClick={()=>select(source.id)}><Box className="vis-source-icon" size={14} strokeWidth={1.7} aria-hidden="true"/><b className="vis-asset-name">{meta.displayName}</b><span className="vis-asset-type" title={meta.fullType}>{meta.shortType}</span><button className="vis-tree-delete" aria-label={`删除来源 ${meta.displayName}`} title="移除来源及依赖，保留原文件" onClick={event=>{event.preventDefault();event.stopPropagation();safe(()=>remove(source.id));}}><Trash2 size={14} aria-hidden="true"/></button></summary>{tree(source.id)}</details>;})}{dataAssets.filter(d=>{if(!search)return true;const q=search.toLowerCase();const meta=parseDataAssetMeta(d);return `${meta.displayName} ${d.name} ${meta.versionId||''} ${meta.jobId||''} ${d.path} ${assetKind(d)}`.toLowerCase().includes(q);}).map(d=>{const meta=parseDataAssetMeta(d);const mode=d.result?'table':defaultDataMode(d.file_name||d.path);const Icon=mode==='tensor'?Boxes:mode==='chart'?ChartLine:mode==='text'?FileText:mode==='image'?ImageIcon:mode==='video'?Film:Table2;const shown=!!targetWindow?.assets.includes(d.key);const unfit=targetWindow?!assetFits(d,targetWindow.mode):!!targetView;const showing=dataWindows.filter(w=>w.assets.includes(d.key));const isSelected=selectedDataAsset===d.key||(!selectedDataAsset&&shown);const eyeTitle=!targetLabel?'先新建视图':unfit?'当前视图类型不合适':shown?(showing.length>1?`已在 ${showing.length} 个视图中显示 · 点击在当前视图隐藏`:'在当前视图隐藏'):(showing.length>0?`已在 ${showing.length} 个视图中显示 · 点击在当前视图显示`:'在当前视图显示');return <div key={d.key} className={`vis-data-asset ${isSelected?'selected':''}`} data-shown={shown||undefined} data-unfit={unfit||undefined}><button type="button" className="vis-asset-eye" aria-label={`${shown?'隐藏':'显示'} ${meta.displayName}`} aria-pressed={shown} title={eyeTitle} onClick={()=>toggleAsset(d)}>{shown?<Eye size={16} aria-hidden="true"/>:<EyeOff size={16} aria-hidden="true"/>}</button><button type="button" className="vis-data-asset-select" onClick={()=>{setSelectedDataAsset(d.key);if(showing[0])focusData(showing[0].key);}} title={assetTooltip(meta)}><Icon size={14} strokeWidth={1.7} aria-hidden="true"/><b className="vis-asset-name">{meta.displayName}</b></button><span className="vis-asset-type" title={meta.fullType}>{meta.shortType}</span><button type="button" className="vis-tree-delete" aria-label={`移除数据资产 ${meta.displayName}`} title="从资产中移除，并从所有视图撤下" onClick={()=>removeAsset(d.key)}><Trash2 size={14} aria-hidden="true"/></button></div>;})}</div></div>
  {onJobImport&&<button className="vis-job-import" disabled={!connected} onClick={onJobImport}><Download size={15} aria-hidden="true"/>{jobImportLabel}{importBadge}</button>}
 </SidePanel>
 <main className="vis-main">
 <div className="vis-stage" data-layout={effectiveLayout} data-has-data={dataWindows.length>0||undefined} data-has-views={spec.views.length>0||undefined} data-focus={activeData?'data':'views'}>{flash&&<div className="vis-toast" role="status" data-kind={flash.kind}>{flash.text}</div>}{!spec.views.length&&!dataWindows.length&&<div className="vis-stage-empty"><p>没有打开的视图</p><span>左侧资产都还在，新建一个视图后用小眼睛显示</span><div><button type="button" disabled={!connected} onClick={()=>safe(()=>createSceneView({view_type:'render',blank:true}))}><Box size={15} aria-hidden="true"/>三维视图</button>{DATA_MODES.map(item=><button type="button" key={item.mode} onClick={()=>createWindow(item.mode)}><item.icon size={15} aria-hidden="true"/>{MODE_LABEL[item.mode]}</button>)}</div></div>}<div className="vis-view-grid" hidden={!spec.views.length}>{spec.views.map(v=>{const key=`view:${v.id}`,box=stageBoxes[key];const isMax=effectiveLayout==='single'&&windowItems.length>1&&focusKey===key;return <section key={v.id} className={`vis-window ${activeView===v.id&&!activeData?'active':''}`} style={box?boxStyle(box):{display:'none'}} onPointerDown={()=>activateView(v.id)}><header className="vis-window-tab">{v.type==='line_chart'?<ChartLine size={14} aria-hidden="true"/>:<Box size={14} aria-hidden="true"/>}{effectiveLayout==='single'&&windowItems.length>1?<select className="vis-window-switcher" aria-label="切换视图" value={focusKey} onClick={e=>e.stopPropagation()} onChange={e=>switchWindow(e.target.value)}>{windowItems.map(item=><option key={item.key} value={item.key}>{item.label}</option>)}</select>:<button className="vis-window-name" onClick={()=>activateView(v.id)}>{v.name||`RenderView${v.id+1}`}</button>}<span className="vis-window-kind">{v.type==='line_chart'?'折线图':'三维'}</span>{v.type!=='line_chart'&&<select className="vis-renderer-chip" title="当前窗口渲染模式" aria-label={`窗口${v.id}渲染模式`} value={v.renderer||preferredMode} onChange={e=>{const next=e.target.value as ViewMode;if(!state){setPreferredMode(next);return;}safe(async()=>{await command({operation:'view_update',view:v.id,settings:{renderer:next}});});}}><option value="local">本地</option><option value="remote">远程</option></select>}<span className="vis-window-spacer"/><button className="vis-icon-button" aria-label={`最大化窗口${v.id}`} title={isMax?'恢复分屏':'单独查看'} disabled={windowItems.length<=1} aria-pressed={isMax} onClick={event=>{event.stopPropagation();toggleMaximize(key);}}>{isMax?<Minimize2 size={14} aria-hidden="true"/>:<Maximize2 size={14} aria-hidden="true"/>}</button><button className="vis-icon-button" title="关闭视图（资产保留）" aria-label={`关闭窗口${v.id}`} onClick={()=>safe(()=>command({operation:'view_close',view:v.id}))}><X size={14} aria-hidden="true"/></button></header>{activeView===v.id&&v.type!=='line_chart'&&<><div className="vis-float vis-float-camera">{['select','rotate','pan','zoom'].map((value,i)=><ToolButton icon={[MousePointer2,Crosshair,Hand,ZoomIn][i]} label={['选择','旋转','平移','缩放'][i]} key={value} aria-pressed={interaction===value} onClick={()=>{setPickEnabled(false);setInteraction(value);safe(()=>command({operation:'presentation_update',settings:{active_view:activeView,interaction_mode:value}},false));}}/>)}<ToolButton icon={Maximize} label="适窗" onClick={()=>safe(()=>command({operation:'camera',view:activeView}))}/></div><div className="vis-float vis-float-display"><div className="vis-quick-display"><SelectField label="快捷物理量" value={fieldKey(layer.field)} options={[{value:'',label:'纯色'},...fields.map(field=>({value:fieldKey(field),label:field.name}))]} onChange={value=>safe(()=>immediate({field:fieldValue(value)}))}/><SelectField label="快捷显示模式" value={String(layer.style?.mode||'surface')} options={[{value:'surface',label:'表面'},{value:'wireframe',label:'网格线框'},{value:'surface_edges',label:'表面+网格'},{value:'points',label:'点云'}]} onChange={v=>safe(()=>immediate({style:{...layer.style,mode:v}}))}/><Row label="快捷不透明度"><input aria-label="快捷不透明度" type="range" min="0" max="1" step=".01" value={Number(layer.style?.opacity??1)} disabled={!node||draft?.isNew||busy} onChange={e=>safe(()=>immediate({style:{...layer.style,opacity:Number(e.target.value)}}))}/><output className="vis-float-value">{Number(layer.style?.opacity??1).toFixed(2)}</output></Row></div><div className="vis-direction-tools">{[['正','-y'],['后','+y'],['左','-x'],['右','+x'],['顶','+z'],['底','-z'],['轴测','iso']].map(([label,direction])=><ToolButton icon={Box} label={label} caption key={direction} onClick={()=>safe(()=>command({operation:'camera',view:activeView,direction}))}>{label}</ToolButton>)}</div></div><div className="vis-float vis-float-view" aria-label="画面元素"><label className="vis-float-toggle" title="色标"><input aria-label="快捷色标" type="checkbox" checked={layer.color?.legend!==false} onChange={e=>{const value=e.target.checked;safe(()=>immediate({color:{...layer.color,legend:value}}));}}/><Palette size={15} strokeWidth={1.7} aria-hidden="true"/></label><label className="vis-float-toggle" title="坐标轴"><input aria-label="坐标轴" type="checkbox" checked={view?.axes??true} onChange={e=>{const v=e.target.checked;safe(()=>command({operation:'view_update',view:activeView,settings:{axes:v}}));}}/><Axis3d size={15} strokeWidth={1.7} aria-hidden="true"/></label><ToolButton icon={Maximize} label="适合窗口" onClick={()=>safe(()=>command({operation:'camera',view:activeView}))}/><Menu label="" icon={MoreHorizontal} summaryLabel="更多画面设置" align="end" className="vis-float-more"><Row label="当前分割比例"><input aria-label="当前分割比例" type="range" min=".1" max=".9" step=".05" value={Number(splitForView(spec.layout||{},activeView)?.ratio??.5)} onChange={e=>safe(()=>command({operation:'view_layout',layout:withSplitRatio(spec.layout||{},activeView,Number(e.target.value))}))}/></Row><Row label="背景颜色 "><input aria-label="视口背景颜色" type="color" value={rgbHex(view?.background)} onChange={e=>safe(()=>command({operation:'view_update',view:activeView,settings:{background:hexRgb(e.target.value)}}))}/></Row><button onClick={()=>safe(()=>command({operation:'view_update',view:activeView,settings:{background:[.141,.212,.29]}}))}><RotateCcw size={15} aria-hidden="true"/>恢复默认背景</button><Check label="阴影" value={view?.shadows||false} disabled={mode!=='remote'||capabilities.platform==='darwin'} onChange={v=>safe(()=>command({operation:'view_update',view:activeView,settings:{shadows:v}}))}/><button onClick={()=>beforeFile(()=>{setExportOptions(previous=>({...previous,format:'png'}));return fileAction('export');})}><ImageIcon size={15} aria-hidden="true"/>导出截图</button></Menu></div></>}{v.type==='line_chart'?<ChartView data={viewCharts[v.id]||{}} title={v.name||'折线图'}/>:id&&state?<Suspense fallback={<div className="vis-render" aria-busy="true"/>}><RenderViewport key={`${v.id}:${spec.layers.filter(layer=>layer.view===v.id&&layer.visible&&layer.style?.mode==='surface_lic').map(layer=>layer.id).sort().join(',')}`} client={client} sessionId={id} cameraLinks={cameraLinks} view={v} mode={v.renderer||preferredMode} revision={state?.scene_revision??0} presentationRevision={targetPresRev} interactionMode={interaction} probes={buildViewProbes(spec,snapshot,v.id)} onCamera={camera=>safe(()=>command({operation:'camera',view:v.id,camera},false))} onReady={()=>{renderTransitions.current.delete(v.id);safe(()=>refresh());}} onRenderSettled={(rev,pres)=>handleRenderSettled(v.id,rev,pres)} onPick={value=>safe(()=>pick(value,v.id))} onError={message=>safe(()=>renderFailed(v.id,message))} planeWidget={activeView===v.id?preview?.plane_widget:undefined} planeDragOwner={node?.id} onPlaneDrag={dragPlane} onPlaneHover={handle=>safe(()=>showPreview(handle))} onDraggingChange={planeDraggingChange} onCaptureSource={capture=>{if(capture)captures.current.set(v.id,capture);else captures.current.delete(v.id);}}/></Suspense>:<div className="vis-render" data-mode={preferredMode} data-render-status={status}><div className="vis-render-status" role={error||onReconnect?'alert':'status'}><span>{connectionMessage||error||'正在建立真实VTK会话…'}</span>{(onReconnect||status==='failed'||status==='lost')&&<button onClick={()=>{if(onReconnect)onReconnect();else void workspace.reconnect();}}>重新连接</button>}</div></div>}</section>;})}</div>
 {dataWindows.length>0&&<div className="vis-data-dock">{dataWindows.map(d=>{const key=`data:${d.key}`,box=stageBoxes[key];const isMax=effectiveLayout==='single'&&windowItems.length>1&&focusKey===key;const items=d.assets.map(k=>dataAssets.find(a=>a.key===k)).filter((a):a is DataAsset=>!!a),name=windowName(d),max=MODE_MAX[d.mode];const Icon=d.mode==='tensor'?Boxes:d.mode==='chart'?ChartLine:d.mode==='text'?FileText:d.mode==='image'?ImageIcon:d.mode==='video'?Film:Table2;const itemNames=items.map(a=>parseDataAssetMeta(a).displayName);const firstMeta=items.length===1?parseDataAssetMeta(items[0]):null;const briefSource=firstMeta?(firstMeta.versionId&&firstMeta.jobId?`${firstMeta.versionId} · ${firstMeta.jobId}`:items[0].root_id==='_uploads'?'本地上传':firstMeta.relativePath||items[0].path):'';return <section key={d.key} className={`vis-window vis-data-window ${activeData===d.key?'active':''}`} style={box?boxStyle(box):{display:'none'}} onPointerDown={()=>{focusData(d.key);if(items[0])setSelectedDataAsset(items[0].key);}} aria-label={`数据视图 ${itemNames.join('、')||name}`}><header className="vis-window-tab"><Icon size={14} aria-hidden="true"/>{effectiveLayout==='single'&&windowItems.length>1?<select className="vis-window-switcher" aria-label="切换视图" value={focusKey} onClick={e=>e.stopPropagation()} onChange={e=>switchWindow(e.target.value)}>{windowItems.map(item=><option key={item.key} value={item.key}>{item.label}</option>)}</select>:<span className="vis-window-name">{name}</span>}<span className="vis-window-kind" title={max>1?`最多叠加 ${max} 个`:'一次显示一个文件'}>{MODE_LABEL[d.mode]}</span>{firstMeta&&briefSource&&<span className="vis-window-source" title={assetTooltip(firstMeta)}>{briefSource}</span>}<span className="vis-window-spacer"/><button className="vis-icon-button" aria-label={`最大化数据视图 ${name}`} title={isMax?'恢复分屏':'单独查看'} disabled={windowItems.length<=1} aria-pressed={isMax} onClick={event=>{event.stopPropagation();toggleMaximize(key);}}>{isMax?<Minimize2 size={14} aria-hidden="true"/>:<Maximize2 size={14} aria-hidden="true"/>}</button><button className="vis-icon-button" aria-label={`关闭数据视图 ${name}`} title="关闭视图（资产保留）" onClick={()=>closeWindow(d.key)}><X size={14} aria-hidden="true"/></button></header>{!items.length?<div className="vis-window-blank"><b>空白{MODE_LABEL[d.mode]}视图</b><span>在左侧点小眼睛把资产放进来 · {max>1?`最多叠加 ${max} 个`:'一次显示一个文件'}</span></div>:d.mode==='chart'&&items.length>1?<OverlayChart client={client} sources={items.map(item=>({...item,name:parseDataAssetMeta(item).displayName}))} onLoadingChange={loading=>handleDataLoading(d.key,loading)}/>:items[0].result?<ResultSheet label={itemNames[0]} sheet={toSheet((items[0].result.kind==="probe"?snapshot.probes?.[items[0].result.node]:resultData[items[0].result.node]) as Data|undefined)}/>:<DataView client={client} source={{...items[0],name:itemNames[0],mode:d.mode}} onMode={mode=>commitWindows(windowsRef.current.map(value=>value.key===d.key?{...value,mode}:value))} onLoadingChange={loading=>handleDataLoading(d.key,loading)}/>}</section>;})}</div>}</div>
 <section className="vis-timeline" aria-label="时间轴" data-collapsed={!panels.bottom||undefined}><div className="vis-timeline-head" onClick={!panels.bottom?()=>togglePanel('bottom'):undefined}><strong>时间轴</strong>{temporalSources.length>1&&<select className="vis-timeline-source" aria-label="时间轴数据源" title="选择要切换时间步的瞬态数据源" disabled={busy} value={activeTimeSourceId} onClick={event=>event.stopPropagation()} onChange={event=>{const targetId=event.target.value,targetTimes=sourceTimesMap[targetId]||[],targetVal=perSourceTimes[targetId]!==undefined?Number(perSourceTimes[targetId]):(targetTimes[0]??0);setScrub(null);safe(()=>command({operation:'time',source:targetId,value:targetVal}));}}>{temporalSources.map(source=>{const meta=parseSourceMeta(source),count=sourceTimesMap[source.id]?.length??0;return <option key={source.id} value={source.id}>{meta.displayName}（{count} 帧）</option>;})}</select>}<span>{activeTimeline.length?`${activeTimeline.length} 帧`:'静态结果'}</span><span className="vis-topbar-spacer"/><button type="button" className="vis-timeline-toggle" aria-label={panels.bottom?'收起时间轴':'展开时间轴'} aria-expanded={panels.bottom} title={panels.bottom?'收起时间轴':'展开时间轴'} onClick={event=>{event.stopPropagation();togglePanel('bottom');}}>{panels.bottom?<>收起<ChevronDown size={14} aria-hidden="true"/></>:<>展开<ChevronUp size={14} aria-hidden="true"/></>}</button></div><div className="vis-timeline-row" hidden={!panels.bottom}><div className="vis-playback-tools"><ToolButton icon={SkipBack} label="上一帧" disabled={!activeTimeline.length||busy} onClick={()=>safe(()=>command({operation:'playback',action:'step',direction:-1},false))}/><ToolButton icon={Rewind} label="反放" disabled={!activeTimeline.length||busy} onClick={()=>safe(()=>command({operation:'playback',action:'play',direction:-1},false))}/><ToolButton icon={Play} label="正放" disabled={!activeTimeline.length||busy} onClick={()=>safe(()=>command({operation:'playback',action:'play',direction:1},false))}/><ToolButton icon={Pause} label="暂停" disabled={!activeTimeline.length||busy} onClick={()=>safe(()=>command({operation:'playback',action:'pause'},false))}/><ToolButton icon={Square} label="停止" disabled={!activeTimeline.length||busy} onClick={()=>safe(()=>command({operation:'playback',action:'stop'},false))}/><ToolButton icon={SkipForward} label="下一帧" disabled={!activeTimeline.length||busy} onClick={()=>safe(()=>command({operation:'playback',action:'step',direction:1},false))}/></div><div className="vis-time-track">{(()=>{const times=activeTimeline,current=activeTimeValue??Number(times[0]??0),index=times.length?times.reduce((best,t,i)=>Math.abs(t-current)<Math.abs(times[best]-current)?i:best,0):0,shown=scrub??index;const commit=()=>{if(scrub===null)return;const value=times[scrub];setScrub(null);if(value!==undefined&&scrub!==index)safe(()=>command({operation:'time',value,...(activeTimeSourceId?{source:activeTimeSourceId}:{})}));};return <><input type="range" aria-label="时间滑块" min={0} max={Math.max(0,times.length-1)} step={1} value={shown} disabled={!times.length||busy} style={{'--vis-progress':`${times.length>1?shown/(times.length-1)*100:0}%`} as React.CSSProperties} onChange={e=>setScrub(Number(e.target.value))} onPointerUp={commit} onKeyUp={commit} onBlur={commit}/><div className="vis-time-ticks" aria-hidden="true">{times.length>1?[0,.25,.5,.75,1].map(f=><span key={f}>{Math.round(f*(times.length-1))}</span>):<span>静态结果</span>}</div><div className="vis-time-big"><strong>{times.length?`${formatNumber(times[shown])}`:'—'}<small>{times.length?' s':''}</small></strong><span>时间步 {times.length?shown+1:0} / {times.length}</span></div></>;})()}</div><div className="vis-time-readout">{(()=>{const matchedOption=activeTimeValue!==undefined&&activeTimeline.length?activeTimeline.find(t=>Math.abs(t-activeTimeValue)<=Math.max(1e-9,Math.abs(activeTimeValue)*1e-6)):undefined;const selectValue=activeTimeValue===undefined?'':String(matchedOption!==undefined?matchedOption:activeTimeValue);return <select aria-label="时间步" disabled={!activeTimeline.length||busy} value={selectValue} onChange={e=>safe(()=>command({operation:'time',value:Number(e.target.value),...(activeTimeSourceId?{source:activeTimeSourceId}:{})}))}>{activeTimeline.length?activeTimeline.map(t=><option key={t} value={String(t)}>{formatNumber(t)}</option>):<option value="">静态结果</option>}</select>;})()}<span className="vis-physical-time">物理时间：{activeTimeValue!==undefined?formatNumber(activeTimeValue):'—'}</span></div><ToolButton icon={CircleDot} label="动画" caption className="vis-animation-tool" disabled={!activeTimeline.length||busy} onClick={()=>beforeFile(()=>{setExportOptions(previous=>({...previous,format:'mp4'}));return fileAction('export');})}/>{snapshot.missing?.length>0&&(()=>{const missingSet=new Set(snapshot.missing),sourceNames=new Map((spec.sources||[]).map(item=>[item.id,item.name||item.id])),pipelineNames=new Map((spec.pipeline||[]).map(item=>[item.id,item.name||item.id]));const labels=snapshot.missing.filter(item=>!(item.startsWith('base-')&&missingSet.has(item.slice(5)))).map(item=>sourceNames.get(item)||pipelineNames.get(item)||item);const at=activeTimeValue!==undefined?`（t = ${formatNumber(activeTimeValue)}）`:'';return <span role="alert">当前时刻{at}缺帧：{labels.join('、')}</span>;})()}</div></section>
 </main>
 <SidePanel side="right" open={panels.right} onToggle={()=>togglePanel('right')} onResize={setRightWidth} label="属性面板" className="vis-properties" defaultWidth={312} minWidth={260}>
  <div className="vis-panel-heading"><h2>属性</h2><button type="button" className="vis-icon-button" aria-label="收起属性面板" title="收起" onClick={()=>togglePanel('right')}><ChevronsRight size={15} aria-hidden="true"/></button></div><div className="vis-property-content">{inspectedDataAsset?(()=>{const meta=parseDataAssetMeta(inspectedDataAsset);const mode=inspectedDataAsset.result?'table':defaultDataMode(inspectedDataAsset.file_name||inspectedDataAsset.path);const Icon=mode==='tensor'?Boxes:mode==='chart'?ChartLine:mode==='text'?FileText:mode==='image'?ImageIcon:mode==='video'?Film:Table2;return <><div className="vis-object-card"><span className="vis-object-icon"><Icon size={16} strokeWidth={1.7} aria-hidden="true"/></span><p className="vis-current-object"><strong title={meta.displayName}>{meta.displayName}</strong><span className="vis-asset-type">{meta.shortType}</span></p><p className="vis-object-meta"><span>{meta.suffix?`${meta.fullType} (${meta.suffix})`:meta.fullType}</span></p></div><AssetInfoPanel meta={meta}/></>;})():node?(()=>{const rootSource=selectedSource||rootSourceOf(spec,node.id);const sourceMeta=rootSource?parseSourceMeta(rootSource):null;const cardName=selectedSource&&sourceMeta?sourceMeta.displayName:(node.name||node.id);const hasParameters=!!node.input&&kind!=='surface',hasDisplay=!selectedSource&&kind!=='probe',hasSource=!!sourceMeta;const tab=propertyTab==='source'&&hasSource?'source':propertyTab==='parameters'&&hasParameters?'parameters':propertyTab==='display'&&hasDisplay?'display':hasSource&&selectedSource?'source':hasParameters?'parameters':hasDisplay?'display':'source';return <><div className="vis-object-card">{(()=>{const Icon=selectedSource?Box:analysisIcon(kind);return <span className="vis-object-icon"><Icon size={16} strokeWidth={1.7} aria-hidden="true"/></span>;})()}<p className="vis-current-object"><strong title={cardName}>{cardName}</strong>{selectedSource&&sourceMeta&&<span className="vis-asset-type">{sourceMeta.shortType}</span>}{draft&&<span className="vis-draft-badge">未应用</span>}</p>{profile?<p className="vis-object-meta"><span>{profile.points} 点</span><span>{profile.cells} 单元</span><span>{view?.name||`RenderView${activeView+1}`}</span>{profile.points===0&&<span>结果为空</span>}</p>:sourceMeta?<p className="vis-object-meta"><span>{sourceMeta.suffix?`${sourceMeta.fullType} (${sourceMeta.suffix})`:sourceMeta.fullType}</span></p>:null}</div><div className="vis-property-tabs" role="tablist" aria-label="属性分类">{hasParameters&&<button type="button" role="tab" aria-selected={tab==='parameters'} onClick={()=>setPropertyTab('parameters')}>参数</button>}{hasDisplay&&<button type="button" role="tab" aria-selected={tab==='display'} onClick={()=>setPropertyTab('display')}>显示</button>}{hasSource&&<button type="button" role="tab" aria-selected={tab==='source'} onClick={()=>setPropertyTab('source')}>来源</button>}</div><div className="vis-property-page" hidden={tab!=='parameters'}>{node.input&&kind!=='surface'&&<fieldset disabled={dragging} className="vis-parameter-fieldset"><ParameterEditor key={selected} node={node} fields={snapshot.datasets[node.input]?.fields||fields} seedSurfaces={snapshot.seed_surfaces} range={range} rangeError={rangeError} previewVisible={previewVisible} canPreview={canPreview} onChange={editNode} onPreview={()=>safe(showPreview)} onHidePreview={()=>safe(hidePreview)} picking={pickEnabled} onPick={()=>{setPickEnabled(value=>!value);setInteraction(pickEnabled?'rotate':'select');}}/></fieldset>}{kind==='probe'&&<Check label="显示Probe注记" value={(node.views?.[String(activeView)] as Data|undefined)?.label??true} onChange={v=>safe(()=>command({operation:'probe_visibility',id:selected,view:activeView,label:v}))}/>}{['probe','plot_over_line'].includes(kind)&&<section><h3>提取结果</h3><button onClick={()=>safe(()=>query())}>{kind==='probe'?'当前数值':'重新取样'}</button>{kind==='probe'&&<button disabled={!snapshot.times.length} onClick={()=>safe(()=>query('temporal'))}>时间曲线</button>}<button disabled={draft?.isNew} onClick={()=>openResultView(selected)}>表格视图</button><button onClick={()=>beforeFile(()=>{setExportOptions(previous=>({...previous,format:'csv'}));setDialog('export');})}>导出 CSV</button>{chart.x_choices&&kind==='plot_over_line'&&(()=>{const selectedY:string[]=Array.isArray(chart.y_arrays)?chart.y_arrays:[],yChoices=(chart.y_choices||[]) as Data[];const toggleY=(value:string,checked:boolean)=>{const next=checked?(selectedY.includes(value)?selectedY:[...selectedY,value]):selectedY.filter(item=>item!==value);if(!next.length)return;safe(()=>chartUpdate({y_arrays:next}));};return <><SelectField label="X 轴" value={chart.x_array} options={chart.x_choices.map((x:Data)=>({value:x.value,label:x.text}))} onChange={v=>safe(()=>chartUpdate({x_array:v}))}/><div className="vis-y-picker" role="group" aria-label="Y 轴物理量"><div className="vis-y-head"><span>Y 轴物理量</span><small>已选 {selectedY.length} 项</small><span className="vis-topbar-spacer"/><button type="button" className="vis-y-action" disabled={!yChoices.length||selectedY.length===yChoices.length} onClick={()=>safe(()=>chartUpdate({y_arrays:yChoices.map(x=>String(x.value))}))}>全选</button><button type="button" className="vis-y-action" disabled={selectedY.length<=1} onClick={()=>safe(()=>chartUpdate({y_arrays:selectedY.slice(0,1)}))}>仅保留首项</button></div><div className="vis-y-list">{yChoices.map((x:Data)=>{const value=String(x.value),seriesIndex=selectedY.indexOf(value),checked=seriesIndex>=0,onlyOne=checked&&selectedY.length===1;return <label key={value} className="vis-y-option" data-checked={checked||undefined} data-series={checked?seriesIndex%6:undefined}><input type="checkbox" checked={checked} disabled={onlyOne} title={onlyOne?'至少保留一条 Y 轴曲线':undefined} onChange={event=>toggleY(value,event.target.checked)}/><i className="vis-y-swatch" aria-hidden="true"/><span>{x.text}</span></label>;})}</div></div></>;})()}{kind==='probe'&&history.headers&&<ChartView data={history} title="Probe 时间曲线"/>}<ResultTable data={queryResult}/></section>}</div><div className="vis-property-page" hidden={tab!=='display'}>{hasDisplay&&<DisplayEditor layer={display} fields={fields} kind={kind} mode={mode} planeVisible={previewVisible} automaticRange={fields.find(field=>field.name===display.field?.name&&field.association===(display.field?.association||'point'))?.range||undefined} rememberedRange={ranges.current.get(rangeIdentity(selected,activeView,display.field))} onChange={editDisplay}/>}</div>{sourceMeta&&<div className="vis-property-page" hidden={tab!=='source'}><AssetInfoPanel meta={sourceMeta} times={rootSource&&sourceTimesMap[rootSource.id]?sourceTimesMap[rootSource.id]:snapshot.times}/></div>}</>;})():<p className="vis-property-empty">选择对象查看属性。</p>}</div>{!inspectedDataAsset&&node&&!selectedSource&&<div className="vis-apply"><span className="vis-apply-state">{draft?`${Math.max(1,dirty.length)} 项修改未应用`:'没有未应用的修改'}</span><button disabled={!draft||busy} onClick={()=>safe(()=>applyDraft())}>{kind==='surface'?'应用属性':'应用'}</button><button disabled={!draft||busy} onClick={()=>safe(cancelDraft)}>{kind==='surface'?'取消属性':'取消修改'}</button></div>}
 </SidePanel>
 </div>
 <footer className="vis-statusbar" aria-label="状态"><span className="vis-status-dot" data-status={status}/>{connected?(busy?'处理中…':'会话已连接'):status==='failed'||status==='lost'?'会话已断开':'未连接'}<span>渲染：{preferredMode==='remote'?'远程':'本地'}</span><span>场景修订 r{state?.scene_revision??'—'}</span><span>视图 {windowKeys.length}</span>{connected&&<span className="vis-lock-pill" data-lock-mode={lockMode}>{lockMode==='readonly'?'只读复查':lockMode==='locked'?`只读浏览 · ${lockHolderName} 编辑中`:lockMode==='editing'?(autoSaveStatus.state==='saving'?'编辑中 · 正在保存…':autoSaveStatus.dirty?'编辑中 · 待自动保存':savedRevDisplay>0?`编辑中 · 已自动保存 r${savedRevDisplay}`:'编辑中（你持有锁）'):(savedRevDisplay>0?`浏览中 · 已保存 r${savedRevDisplay}`:'浏览中')}</span>}{connected&&isLockOwner&&<button type="button" className="vis-lock-release-btn" disabled={busy} onClick={()=>safe(finishEditing)}><CheckIcon size={12} aria-hidden="true"/>完成编辑</button>}<span className="vis-topbar-spacer"/>{profile&&<span>{profile.points.toLocaleString()} 点 · {profile.cells.toLocaleString()} 单元</span>}</footer>
 {job&&<section className="vis-output" aria-label="输出状态"><strong>{job.format} · {job.status}</strong><ExportProgress progress={job.progress}/>{outputPolling.error&&<span role="alert">{outputPolling.error}</span>}{outputPolling.canRetry&&<button onClick={outputPolling.retry}>重新查询输出状态</button>}{['running','queued'].includes(job.status)&&<button onClick={()=>safe(async()=>setJob(await client.cancelExport(job.visualization_id,job.export_id)))}>取消输出</button>}{job.status==='succeeded'&&job.files.map(file=><a key={file.name} href={client.downloadUrl(job,file.name)} download>{file.name} ({file.size} bytes · SHA256 {file.sha256})</a>)}{job.error&&<span role="alert">{job.error}</span>}</section>}
 {dialog==='upload'&&<UploadModal open theme={appliedTheme} busy={busy} items={uploadItems} onClose={closeDialog} onUpload={(files,relPaths)=>safe(()=>uploadFiles(files,relPaths))} onOpenUploaded={item=>safe(()=>openUploadedOutcome(item))} onCancelUpload={cancelUpload} canCancelUpload={canCancelUpload}/>}
 {dialog&&dialog!=='upload'&&<Dialog title={{server:'打开服务器文件',artifact:'打开已上传资源',example:'选择案例导入',open:'打开保存配置',json:'场景JSON',save:'保存配置',export:'导出结果',rename:'重命名对象',delete:'删除影响确认',drafts:'处理未应用草稿',takeover:'接管任务编辑'}[dialog]||dialog} onClose={closeDialog}>
 {dialog==='takeover'&&<><p>当前由 <strong>{lockHolderName}</strong> 正在编辑该任务。点击确认后，后端会先自动将 {lockHolderName} 的全部未落盘改动保存至 OSS，再将你的工作区同步至最新版本并移交编辑锁。</p><div className="vis-dialog-actions"><button type="button" disabled={busy} onClick={()=>safe(confirmTakeover)}>确认接管编辑</button><button type="button" onClick={closeDialog}>取消</button></div></>}
 {dialog==='server'&&<><ServerFileBrowser client={client} onSelect={item=>{if(renderedFileGeneration===fileGeneration.current&&fileBusy.current!==renderedFileGeneration)setFileSelection(item);}} assetsUrl={fileBrowserAssetsUrl}/><NumberField label="复合网格块编号（留空打开整体）" value={block} min={0} onChange={v=>setBlock(String(v))}/><button disabled={!fileSelection||busy} onClick={()=>{if(fileSelection&&isDataFile(fileSelection.path)){openDataFile(fileSelection);return;}safe(async()=>{const request=fileGeneration.current;fileBusy.current=request;try{const payload={...fileSelection!,...(block===''?{}:{block:Number(block)})};const token=workspace.fencingTokenRef?.current;await opened(()=>token!==undefined?client.openServerFile(id,payload,token):client.openServerFile(id,payload));}finally{if(fileBusy.current===request)fileBusy.current=null;}});}}>{fileSelection&&isDataFile(fileSelection.path)?'打开数据视图':'打开选中文件'}</button></>}
 {dialog==='example'&&<><ExamplePicker items={items as ExampleItem[]} formats={formats} value={selectedItem} onChange={setSelectedItem} onOpen={identity=>{if(!busy)openExample(identity);}}/><button disabled={!selectedItem||busy} onClick={()=>openExample(selectedItem)}>打开</button></>}
 {['artifact','open'].includes(dialog)&&<><SelectField label="选择项目" value={selectedItem} options={[{value:'',label:'请选择'},...items.map(item=>({value:item.visualization_id||item.asset_id||item.id,label:(item.name||item.filename||item.id)+(item.revision?` · r${item.revision}`:'')}))]} onChange={setSelectedItem}/>{dialog==='artifact'&&<Row label="集合成员（可选）"><input aria-label="集合成员（可选）" value={member} onChange={e=>setMember(e.target.value)}/></Row>}<button disabled={!selectedItem||busy} onClick={()=>safe(()=>{if(dialog==='open')return openSaved();const picked=items.find(item=>(item.artifact_id||item.id)===selectedItem);if(picked?.view&&picked.view!=='mesh'){openDataFile({root_id:'_uploads',path:selectedItem,name:picked.name||selectedItem,file_name:picked.name||selectedItem,display_path:picked.oss_key},picked.view as DataMode,true);return;}const token=workspace.fencingTokenRef?.current;return opened(()=>token!==undefined?client.appendAsset(id,selectedItem,member,token):client.appendAsset(id,selectedItem,member));})}>打开</button></>}
 {dialog==='json'&&<><textarea aria-label="场景JSON编辑器" value={json} onChange={e=>setJson(e.target.value)} rows={20}/><button onClick={()=>safe(async()=>{await command({operation:'apply',spec:JSON.parse(json)});closeDialog();})}>应用场景JSON</button></>}
 {dialog==='save'&&<><Row label="配置名称"><input aria-label="配置名称" value={name} onChange={e=>setName(e.target.value)}/></Row><button disabled={busy} onClick={()=>safe(()=>save(false))}>{asset?'保存后续修订':'保存新配置'}</button>{asset&&<button onClick={()=>safe(()=>save(true))}>另存为新配置</button>}</>}
 {dialog==='rename'&&<><Row label="对象名称"><input aria-label="对象名称" value={name} onChange={e=>setName(e.target.value)}/></Row><button onClick={()=>safe(async()=>{if(draft?.isNew)editNode({...node!,name});else await command({operation:'object_rename',id:selected,name});closeDialog();})}>确认重命名</button></>}
 {dialog==='delete'&&<><p>将移除以下对象及依赖。原始资源文件保持不变。</p><ul>{items.map(item=><li key={item.id}>{item.name||item.id}</li>)}</ul><button onClick={()=>safe(async()=>{await command({operation:spec.sources.some(x=>x.id===selected)?'source_remove':'object_delete',id:selected,cascade:true});setSelected('');closeDialog();})}>确认级联删除</button></>}
 {dialog==='drafts'&&<><p>未应用：{dirty.map(d=>d.node.name||d.node.id).join('、')}</p><button onClick={()=>safe(async()=>{for(const value of dirty)await applyDraft(value.node.id,true);closeDialog();await pendingAction.current?.();})}>全部应用并继续</button><button onClick={()=>safe(async()=>{setDrafts({});await clearPreview();closeDialog();await pendingAction.current?.();})}>放弃草稿并继续</button><button onClick={()=>{pendingAction.current=null;closeDialog();}}>返回修改</button></>}
 {dialog==='export'&&<><SelectField label="输出格式" value={exportOptions.format} options={[{value:'png',label:'PNG图片'},{value:'csv',label:'CSV表格'},{value:'png_sequence',label:'时序图片'},{value:'mp4',label:'MP4动画'}]} onChange={v=>setExportOptions(p=>({...p,format:v}))}/><NumberField label="输出宽度" min={capabilities.exports?.width?.min??64} max={capabilities.exports?.width?.max??8192} value={exportOptions.width} onChange={v=>setExportOptions(p=>({...p,width:v}))}/><NumberField label="输出高度" min={capabilities.exports?.height?.min??64} max={capabilities.exports?.height?.max??8192} value={exportOptions.height} onChange={v=>setExportOptions(p=>({...p,height:v}))}/><SelectField label="输出视图" value={exportOptions.view} options={[{value:'all',label:'全部视图'},...spec.views.map(v=>({value:String(v.id),label:v.name||`窗口${v.id}`}))]} onChange={v=>setExportOptions(p=>({...p,view:v}))}/><Check label="透明背景" value={exportOptions.transparent_background} disabled={!['png','png_sequence'].includes(exportOptions.format)} onChange={v=>setExportOptions(p=>({...p,transparent_background:v}))}/>{['png_sequence','mp4'].includes(exportOptions.format)&&<>{animationError&&!manualTimes&&<p role="status">{animationError}</p>}<NumberField label="起始帧索引" min={0} max={Math.max(0,activeTimeline.length-1)} value={animation.start} onChange={v=>editAnimation({start:Number(v)})}/><NumberField label="终止帧索引" min={0} max={Math.max(0,activeTimeline.length-1)} value={animation.stop} onChange={v=>editAnimation({stop:Number(v)})}/><NumberField label="帧步长" min={1} value={animation.stride} onChange={v=>editAnimation({stride:Number(v)})}/><Check label="反向输出" value={animation.reverse} onChange={reverse=>editAnimation({reverse})}/><NumberField label="帧率" min={capabilities.exports?.fps?.min??1} max={capabilities.exports?.fps?.max??120} value={exportOptions.fps} onChange={v=>setExportOptions(p=>({...p,fps:v}))}/><Row label="输出时间（逗号分隔，留空全部）"><input aria-label="输出时间（逗号分隔，留空全部）" value={exportOptions.times?.join(',')||''} onChange={e=>{const value=e.target.value;setManualTimes(true);setExportOptions(p=>({...p,times:value?value.split(',').map(Number):activeTimeline}));}}/></Row></>}<button disabled={busy} onClick={()=>safe(exportNow)}>开始导出</button></>}
 </Dialog>}
 </div>;
}
