/** 基于 Ant Design 标准组件的文件上传弹窗（Modal + Upload.Dragger + 文件夹上传 + VTM 缺失依赖校验）。 */
import {useEffect,useMemo,useRef,useState} from 'react';
import {Alert,Button,ConfigProvider,Flex,Modal,Typography,Upload,type UploadFile} from 'antd';
import {FolderUp,Inbox} from 'lucide-react';
import type {Data} from '../api/types';
import type {VisTheme} from './theme';
import {visAntdTheme} from './themeAntd';

const COMPOSITE_EXTS=new Set(['.pvd','.vtm','.pvtu','.pvtp','.pvti','.pvtr','.pvts','.gltf']);

export interface UploadOutcomeItem {
 id:string;
 name:string;
 status:'uploading'|'opened'|'done'|'failed'|'cancelled';
 percent?:number;
 loaded?:number;
 total?:number;
 phase?:'uploading'|'processing';
 error?:string;
 asset_id?:string;
 view?:string;
 root_id?:string;
 path?:string;
 oss_key?:string;
 blocks?:number;
}

export interface UploadModalProps {
 open:boolean;
 theme:VisTheme;
 busy?:boolean;
 items:UploadOutcomeItem[];
 getContainer?:()=>HTMLElement;
 onClose:()=>void;
 onUpload:(files:File[],relativePaths?:string[])=>void;
 onOpenUploaded:(item:UploadOutcomeItem)=>void;
 onCancelUpload?:()=>void;
 canCancelUpload?:boolean;
}

function formatBytes(bytes:number):string{
 if(!Number.isFinite(bytes)||bytes<0)return '0 B';
 if(bytes<1024)return `${Math.round(bytes)} B`;
 if(bytes<1024*1024)return `${(bytes/1024).toFixed(1)} KB`;
 if(bytes<1024*1024*1024)return `${(bytes/(1024*1024)).toFixed(1)} MB`;
 return `${(bytes/(1024*1024*1024)).toFixed(2)} GB`;
}

function formatUploadItemName(item:UploadOutcomeItem):string{
 if(item.status==='failed')return `${item.name} · 上传失败${item.error?` · ${item.error}`:''}`;
 if(item.status==='cancelled')return `${item.name} · 已取消上传`;
 if(item.status==='opened')return `${item.name}${item.blocks?`（${item.blocks} 块）`:''} · 已打开`;
 return item.name;
}

function formatUploadProgressText(item:UploadOutcomeItem):string{
 if(item.phase==='processing')return '服务端校验并打开中…';
 const pct=Math.max(0,Math.min(99,Math.round(item.percent??0)));
 if(item.total&&item.total>0){
  const shownLoaded=Math.min(item.loaded??0,item.total);
  return `上传中 ${pct}%（${formatBytes(shownLoaded)} / ${formatBytes(item.total)}）`;
 }
 return `上传中 ${pct}%`;
}

function suffixOf(name:string):string{
 const base=(name||'').split('/').pop()?.toLowerCase()||'';
 const dot=base.lastIndexOf('.');
 return dot>0?base.slice(dot):'';
}

function relativeOf(file:File):string{
 const rel=(file as File & {webkitRelativePath?:string}).webkitRelativePath;
 return rel&&rel.trim()?rel.replace(/\\/g,'/'):file.name;
}

function normalizePosix(baseDir:string,member:string):string{
 const raw=(baseDir?`${baseDir}/${member}`:member).replace(/\\/g,'/');
 const parts:string[]=[];
 for(const seg of raw.split('/')){
  if(!seg||seg==='.')continue;
  if(seg==='..')parts.pop();
  else parts.push(seg);
 }
 return parts.join('/');
}

/** 轻量校验孤立 .vtm/.pvd/.pvtu/.gltf 是否缺少引用的关联子块或外部资源，缺文件时先给出清单引导传文件夹。 */
async function findMissingCompositeRefs(files:File[]):Promise<string[]>{
 const composites=files.filter(f=>COMPOSITE_EXTS.has(suffixOf(f.name)));
 if(!composites.length)return [];
 const available=new Set<string>();
 for(const f of files){
  const rel=relativeOf(f);
  available.add(rel);
  available.add(f.name);
 }
 const missing:string[]=[];
 for(const file of composites){
  if(typeof file.text!=='function')continue;
  let text='';
  try{text=await file.text();}catch{continue;}
  const rel=relativeOf(file);
  const slash=rel.lastIndexOf('/');
  const baseDir=slash>=0?rel.slice(0,slash):'';
  const refs:string[]=[];
  if(suffixOf(file.name)==='.gltf'){
   try{
    const doc=JSON.parse(text) as {buffers?:{uri?:string}[];images?:{uri?:string}[]};
    for(const list of [doc?.buffers,doc?.images]){
     if(!Array.isArray(list))continue;
     for(const item of list){
      const uri=typeof item?.uri==='string'?item.uri.trim():'';
      if(uri&&!/^(?:data:|https?:)/i.test(uri))refs.push(decodeURIComponent(uri));
     }
    }
   }catch{continue;}
  }else{
   if(!text.includes('<'))continue;
   for(const match of text.matchAll(/\b(?:file|Source)\s*=\s*["']([^"']+)["']/g)){
    const member=match[1]?.trim();
    if(member)refs.push(member);
   }
  }
  for(const member of refs){
   const expected=normalizePosix(baseDir,member);
   const memberBase=member.split('/').pop()||member;
   if(!available.has(expected)&&!available.has(member)&&!available.has(memberBase)){
    if(!missing.includes(member))missing.push(member);
   }
  }
 }
 return missing;
}

export function UploadModal({open,theme,busy=false,items,getContainer,onClose,onUpload,onOpenUploaded,onCancelUpload,canCancelUpload=false}:UploadModalProps){
 const [missingRefs,setMissingRefs]=useState<string[]>([]);
 const batchQueue=useRef<File[]>([]);
 const batchTimer=useRef<ReturnType<typeof setTimeout>|undefined>(undefined);
 const dirInput=useRef<HTMLInputElement>(null);
 const draggerWrap=useRef<HTMLDivElement|null>(null);
 const syncFileInputLabel=(el:HTMLDivElement|null)=>{
  const input=el?.querySelector('input[type="file"]');
  if(input&&input.getAttribute('aria-label')!=='上传文件')input.setAttribute('aria-label','上传文件');
 };
 const draggerRef=(el:HTMLDivElement|null)=>{
  draggerWrap.current=el;
  syncFileInputLabel(el);
 };

 useEffect(()=>{
  if(!open){
   setMissingRefs([]);
   batchQueue.current=[];
   clearTimeout(batchTimer.current);
   batchTimer.current=undefined;
   return;
  }
  syncFileInputLabel(draggerWrap.current);
 },[open,missingRefs,items]);

 const antdTheme=useMemo(()=>visAntdTheme(theme),[theme]);

 const dispatchBatch=async(files:File[])=>{
  if(!files.length)return;
  setMissingRefs([]);
  const missing=await findMissingCompositeRefs(files);
  if(missing.length){
   setMissingRefs(missing);
   return;
  }
  const relPaths=files.map(relativeOf);
  const hasDir=relPaths.some(p=>p.includes('/'));
  onUpload(files,hasDir?relPaths:undefined);
 };

 /** AntD Upload 在真实浏览器里按 async 循环逐个 await beforeUpload；按 fileList 数量与定时器合一发送。 */
 const flushBatch=()=>{
  clearTimeout(batchTimer.current);
  batchTimer.current=undefined;
  const next=batchQueue.current;
  batchQueue.current=[];
  if(next.length)void dispatchBatch(next);
 };
 const enqueueFile=(file:File,fileList?:File[])=>{
  batchQueue.current.push(file);
  const expected=fileList&&fileList.length>0?fileList.length:1;
  if(batchQueue.current.length>=expected){
   clearTimeout(batchTimer.current);
   batchTimer.current=undefined;
   void Promise.resolve().then(flushBatch);
  }else{
   clearTimeout(batchTimer.current);
   batchTimer.current=setTimeout(flushBatch,30);
  }
  return Upload.LIST_IGNORE;
 };

 const fileList:UploadFile[]=items.map(item=>({
  uid:item.id||item.asset_id||item.name,
  name:formatUploadItemName(item),
  status:item.status==='failed'?'error':item.status==='uploading'?'uploading':'done',
  percent:item.percent,
  response:item.error,
 }));

 const hasUploading=items.some(item=>item.status==='uploading');

 return <ConfigProvider theme={antdTheme}>
  <Modal
   open={open}
   destroyOnHidden
   width={520}
   title="上传文件并打开"
   getContainer={getContainer??false}
   mask={{closable:!busy&&!hasUploading}}
   keyboard={!busy&&!hasUploading}
   closable={!busy&&!hasUploading}
   onCancel={onClose}
   footer={<Flex justify="flex-end" gap={8}>
    {hasUploading&&onCancelUpload&&<Button danger disabled={!canCancelUpload} onClick={onCancelUpload}>取消上传</Button>}
    <Button disabled={busy||hasUploading} onClick={onClose}>关闭</Button>
   </Flex>}
  >
   <Flex vertical gap={12}>
    <div ref={draggerRef}>
     <Upload.Dragger
      multiple
      disabled={busy||hasUploading}
      showUploadList={false}
      beforeUpload={(file,list)=>enqueueFile(file as unknown as File,list as unknown as File[])}
     >
      <p className="ant-upload-drag-icon" style={{marginBottom:6,display:'flex',justifyContent:'center',color:antdTheme.token?.colorPrimary}}>
       <Inbox size={32} strokeWidth={1.5} aria-hidden="true"/>
      </p>
      <p className="ant-upload-text" style={{fontSize:14,marginBottom:4}}>点击或拖拽文件到此区域上传</p>
      <p className="ant-upload-hint" style={{fontSize:12}}>支持三维网格/模型/点云（.vtu/.step/.iges/.glb/.stl/.ply/.pcd/.las）、张量、表格、文本、图片与视频</p>
     </Upload.Dragger>
    </div>

    <Flex align="center" justify="space-between" gap={8}>
     <Typography.Text type="secondary" style={{fontSize:12}}>含关联文件的 .vtm / .pvd / .gltf 可直接上传整个文件夹</Typography.Text>
     <input
      ref={dirInput}
      type="file"
      aria-label="上传文件夹"
      multiple
      // @ts-expect-error webkitdirectory 为标准浏览器目录选择属性
      webkitdirectory=""
      style={{display:'none'}}
      onChange={e=>{
       const picked=Array.from(e.target.files||[]);
       e.target.value='';
       void dispatchBatch(picked);
      }}
     />
     <Button size="small" disabled={busy||hasUploading} icon={<FolderUp size={13} aria-hidden="true"/>} onClick={()=>dirInput.current?.click()}>上传文件夹</Button>
    </Flex>

    {missingRefs.length>0&&<Alert
     type="warning"
     showIcon
     title={`缺少 ${missingRefs.length} 个关联子块文件，请改用「上传文件夹」一并上传`}
     description={<Typography.Text code style={{fontSize:11.5}}>{missingRefs.slice(0,6).join('、')}{missingRefs.length>6?' 等':''}</Typography.Text>}
    />}

    {fileList.length>0&&<Upload
     fileList={fileList}
     showUploadList={{showRemoveIcon:false,showDownloadIcon:false}}
     itemRender={(originNode,file)=>{
      const raw=items.find(it=>(it.id||it.asset_id||it.name)===file.uid);
      if(raw&&raw.status==='uploading'){
       return <Flex align="center" justify="space-between" gap={8}>
        <div style={{flex:1,minWidth:0}}>{originNode}</div>
        <Typography.Text type="secondary" style={{fontSize:12,flexShrink:0,fontVariantNumeric:'tabular-nums'}}>{formatUploadProgressText(raw)}</Typography.Text>
       </Flex>;
      }
      if(raw&&raw.status==='done'&&raw.asset_id){
       return <Flex align="center" justify="space-between" gap={8}>
        <div style={{flex:1,minWidth:0}}>{originNode}</div>
        <Button size="small" type="link" onClick={()=>onOpenUploaded(raw)}>打开</Button>
       </Flex>;
      }
      return originNode;
     }}
    />}
   </Flex>
  </Modal>
 </ConfigProvider>;
}

/** 供测试和兼容路径使用的类型导出。 */
export type UploadOutcomeRaw=Data;
