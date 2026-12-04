/** 客户端只持服务器快照、草稿和显示状态；已提交科学事实由服务器拥有。 */
import type {Data,Node,SessionState,Snapshot} from '../api/types';
export interface Draft {node:Node;isNew:boolean;dirty:boolean;displayByView:Record<number,Data>}
/** 拒绝旧事件/请求覆盖新状态；同修订快照仍可携带新的呈现与播放状态。 */
export function acceptState(previous:SessionState|null,next:SessionState):SessionState{
 if(previous&&(next.scene_revision??0)<(previous.scene_revision??0))return previous;
 if(previous&&next.scene_revision===previous.scene_revision&&(next.event_seq??0)<(previous.event_seq??0))return previous;
 return next;
}
/** 包装兼容旧来源接口的原始快照，随后通过权威状态查询取得修订。 */
export function snapshotOf(value:Data):Snapshot{return (value.snapshot||value) as Snapshot;}
/** 只清当前成功提交的草稿，不丢其他对象待修改参数。 */
export function clearDraft(drafts:Record<string,Draft>,id:string){const next={...drafts};delete next[id];return next;}
/** 对象/视图组合键用于记忆显示草稿与自定义颜色范围。 */
export function displayKey(id:string,view:number){return `${view}:${id}`;}

/** 仅完成当前窗口显示草稿，其他窗口仍保留；全部应用入口才显式清理整份草稿。 */
export function finishDraftView(drafts:Record<string,Draft>,id:string,view:number,allViews=false){const current=drafts[id];if(!current)return drafts;const remaining={...current.displayByView};delete remaining[view];if(allViews||!Object.keys(remaining).length)return clearDraft(drafts,id);return {...drafts,[id]:{...current,isNew:false,dirty:true,displayByView:remaining}};}
