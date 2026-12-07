/** 右侧属性面板中的精简「来源」区块：展示版本、作业、路径与瞬态时间范围（静态结果不显示时间项）。 */
import type {AssetProvenance} from './assetMeta';

function formatTimeBound(value:number):string{
 return Number.isInteger(value)?String(value):Number(value.toPrecision(6)).toString();
}

export function AssetInfoPanel({meta,times}:{meta:AssetProvenance;times?:number[]}){
 const rows:{label:string;value:string;mono?:boolean;breakAll?:boolean}[]=[];
 if(meta.versionId)rows.push({label:'版本',value:meta.versionId,mono:true});
 if(meta.jobId)rows.push({label:'作业',value:meta.jobId,mono:true,breakAll:true});
 if(!meta.versionId&&!meta.jobId)rows.push({label:'来源',value:meta.sourceKind});
 if(times&&times.length>1){
  rows.push({label:'时间步',value:`瞬态 · ${times.length} 帧 (${formatTimeBound(times[0])} ~ ${formatTimeBound(times[times.length-1])})`,mono:true});
 }
 if(meta.relativePath)rows.push({label:'路径',value:meta.relativePath,mono:true,breakAll:true});

 return <section className="vis-asset-info" aria-label="资产来源属性">
  <dl className="vis-meta-list">
   {rows.map(row=><div key={row.label} className="vis-meta-row">
    <dt>{row.label}</dt>
    <dd className={`${row.mono?'vis-meta-mono':''} ${row.breakAll?'vis-meta-break':''}`.trim()}>{row.value}</dd>
   </div>)}
  </dl>
 </section>;
}
