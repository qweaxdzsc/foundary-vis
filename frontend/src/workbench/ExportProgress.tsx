/** 输出进度按后端完成数/总数对象显示，绝不将对象直接作为React子节点。 */
import type {ExportJob} from '../api/types';
/** 只从统一输出契约读取进度，不维护第二份输出状态。 */
export function ExportProgress({progress}:{progress?:ExportJob['progress']}){
 if(!progress)return null;
 const percent=progress.total>0?Math.round(progress.completed/progress.total*100):null;
 return <span aria-label="输出进度"> {progress.completed} / {progress.total}{percent===null?'':`（${percent}%）`}</span>;
}
