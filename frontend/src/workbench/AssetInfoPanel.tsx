/** 右侧属性面板中的「资产来源」详情卡：集中展示文件名、类型、版本、作业、节点、路径及打开视图。 */
import type {AssetProvenance} from './assetMeta';

export interface AssetInfoViewLink {
 key:string;
 label:string;
 active?:boolean;
 onFocus:()=>void;
}

export function AssetInfoPanel({
 meta,
 extraRows=[],
 views,
}:{
 meta:AssetProvenance;
 extraRows?:{label:string;value:string;mono?:boolean}[];
 views?:AssetInfoViewLink[];
}){
 const rows:{label:string;value:string;mono?:boolean;breakAll?:boolean}[]=[
  {label:'文件名',value:meta.fileName,mono:true,breakAll:true},
  {label:'资产类型',value:meta.suffix?`${meta.fullType} (${meta.suffix})`:meta.fullType},
  {label:'来源方式',value:meta.sourceKind},
 ];
 if(meta.versionId)rows.push({label:'所属版本',value:meta.versionId,mono:true});
 if(meta.jobId)rows.push({label:'所属作业',value:meta.jobId,mono:true,breakAll:true});
 if(meta.nodeName)rows.push({label:'计算节点',value:meta.attempt?`${meta.nodeName} (尝试 ${meta.attempt})`:meta.nodeName,mono:true});
 for(const row of extraRows)rows.push(row);
 if(meta.relativePath)rows.push({label:'来源路径',value:meta.relativePath,mono:true,breakAll:true});

 return <section className="vis-asset-info" aria-label="资产来源属性">
  <h3>资产来源</h3>
  <dl className="vis-meta-list">
   {rows.map(row=><div key={row.label} className="vis-meta-row">
    <dt>{row.label}</dt>
    <dd className={`${row.mono?'vis-meta-mono':''} ${row.breakAll?'vis-meta-break':''}`.trim()}>{row.value}</dd>
   </div>)}
   {views!==undefined&&<div className="vis-meta-row">
    <dt>显示视图</dt>
    <dd>{views.length
     ?<span className="vis-meta-views">{views.map(item=><button key={item.key} type="button" className={`vis-meta-view-chip ${item.active?'active':''}`} onClick={item.onFocus}>{item.label}</button>)}</span>
     :<span className="vis-meta-muted">未在视图中显示</span>}
    </dd>
   </div>}
  </dl>
 </section>;
}
