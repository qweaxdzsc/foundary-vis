/** 资产名称与来源元信息提取：左侧只显示简短文件名与类型，完整版本/作业/路径归右侧属性展示。 */
import type {Data,Spec} from '../api/types';
import {defaultDataMode,formatLabel,type DataAsset} from './DataView';

export interface AssetProvenance {
 /** 左侧列表、窗口标题与提示条使用的简短显示名（不含 版本 / 作业 前缀）。 */
 displayName:string;
 /** 原始文件名。 */
 fileName:string;
 /** 文件扩展名（小写，如 .txt / .vti）。 */
 suffix:string;
 /** 左侧紧凑类型标签（2 字短名，保证单行紧凑对齐）。 */
 shortType:string;
 /** 完整类型名（来自 formats.json 或分析结果）。 */
 fullType:string;
 /** 所属版本（如有）。 */
 versionId?:string;
 /** 所属作业（如有）。 */
 jobId?:string;
 /** 计算节点名（从 Compute 输出路径推导，如有）。 */
 nodeName?:string;
 /** 尝试编号（从 Compute 输出路径推导，如有）。 */
 attempt?:string;
 /** 来源分类文案。 */
 sourceKind:string;
 /** 完整相对路径（如有）。 */
 relativePath?:string;
}

const JOB_NAME_PATTERN=/^([^/]+?)\s+\/\s+([^/]+?)\s+\/\s+(.+)$/;
const COMPUTE_PATH_PATTERN=/(?:^|\/)outputs\/([^/]+)\/attempts\/([^/]+)\//;

function baseName(value:string):string{
 const clean=value.replace(/\/+$/,'');
 const slash=clean.lastIndexOf('/');
 return slash>=0?clean.slice(slash+1):clean;
}

function suffixOf(name:string):string{
 const base=baseName(name).toLowerCase();
 const dot=base.lastIndexOf('.');
 return dot>0?base.slice(dot):'';
}

function parseComputePath(relativePath?:string):{nodeName?:string;attempt?:string}{
 if(!relativePath)return {};
 const match=COMPUTE_PATH_PATTERN.exec(relativePath);
 return match?{nodeName:match[1],attempt:match[2]}:{};
}

/** 从「v1 / job-1 / file.ext」兼容命名中拆出版本、作业与文件名；普通名称原样保留。 */
function splitJobDisplayName(rawName:string):{versionId?:string;jobId?:string;shortName:string}{
 const match=JOB_NAME_PATTERN.exec(rawName.trim());
 if(!match)return {shortName:rawName.trim()};
 return {versionId:match[1].trim(),jobId:match[2].trim(),shortName:match[3].trim()};
}

/** 左侧紧凑 2 字类型标签。 */
export function shortDataType(asset:DataAsset):string{
 if(asset.result)return '结果';
 const mode=defaultDataMode(asset.file_name||asset.path);
 return {tensor:'张量',table:'表格',chart:'折线',text:'文本',image:'图片',video:'视频'}[mode];
}

/** 提取数据资产的简短名称与完整来源元数据。 */
export function parseDataAssetMeta(asset:DataAsset):AssetProvenance{
 const split=splitJobDisplayName(asset.name||'');
 const versionId=asset.version_id||split.versionId;
 const jobId=asset.job_id||split.jobId;
 const fileName=asset.file_name||(asset.result?asset.name:baseName(asset.path||split.shortName));
 const displayName=asset.file_name||split.shortName||fileName||asset.key;
 const relativePath=asset.result?undefined:(asset.display_path||asset.path);
 const formatHint=asset.file_name||asset.path;
 const {nodeName,attempt}=parseComputePath(relativePath);
 const sourceKind=asset.result?'分析结果':asset.root_id==='_examples'?'内置案例':asset.root_id==='_uploads'?'本地上传':versionId||jobId?'作业结果':'服务器文件';
 return {
  displayName,
  fileName,
  suffix:asset.result?'':suffixOf(fileName||asset.path),
  shortType:shortDataType(asset),
  fullType:asset.result?'分析结果':formatLabel(formatHint),
  versionId,
  jobId,
  nodeName,
  attempt,
  sourceKind,
  relativePath,
 };
}

/** 提取三维网格来源（spec.sources 项）的简短名称与完整来源元数据。 */
export function parseSourceMeta(source:Data):AssetProvenance{
 const origin=(source?.origin&&typeof source.origin==='object'?source.origin:{}) as Record<string,string|undefined>;
 const rawName=String(source?.name||source?.id||'');
 const split=splitJobDisplayName(rawName);
 const versionId=origin.version_id||split.versionId;
 const jobId=origin.job_id||split.jobId;
 const fileName=origin.file_name||split.shortName||rawName;
 const displayName=origin.file_name||split.shortName||rawName;
 const relativePath=origin.relative_path;
 const {nodeName,attempt}=parseComputePath(relativePath);
 const assetId=String(source?.ref?.asset_id||'');
 const sourceKind=origin.kind==='job'||versionId||jobId?'作业结果':origin.kind==='upload'||assetId.startsWith('mesh-')?'本地上传':assetId.startsWith('file-')?'服务器 / 案例':'工作区来源';
 const suffix=suffixOf(fileName||relativePath||'')||(origin.format?origin.format.toLowerCase():'');
 const fullType=suffix?formatLabel(`file${suffix}`):'三维网格';
 const shortType=fullType==='点云'?'点云':fullType==='三维模型'?'模型':'三维';
 return {
  displayName,
  fileName,
  suffix,
  shortType,
  fullType,
  versionId,
  jobId,
  nodeName,
  attempt,
  sourceKind,
  relativePath,
 };
}

/** 沿管线输入链找到任意三维对象的根来源对象。 */
export function rootSourceOf(spec:Spec|undefined,identity:string):Data|undefined{
 if(!spec||!identity)return undefined;
 const sources=new Map(spec.sources.map(s=>[s.id,s]));
 if(sources.has(identity))return sources.get(identity);
 const nodes=new Map<string,Data>([...spec.pipeline,...(spec.probes||[])].map(n=>[n.id,n]));
 let current:string|undefined=identity;
 const visited=new Set<string>();
 while(current&&!visited.has(current)){
  visited.add(current);
  if(sources.has(current))return sources.get(current);
  current=nodes.get(current)?.input;
 }
 return undefined;
}

/** 悬停提示文案：在左侧单行截断时提供完整名称、类型、版本和作业上下文。 */
export function assetTooltip(meta:AssetProvenance):string{
 const parts=[meta.displayName,meta.fullType];
 if(meta.versionId)parts.push(`版本 ${meta.versionId}`);
 if(meta.jobId)parts.push(`作业 ${meta.jobId}`);
 if(meta.relativePath)parts.push(meta.relativePath);
 return parts.join(' · ');
}
