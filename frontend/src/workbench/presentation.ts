/** 布局与表单的纯UI操作，不拥有科学数据或后端默认值。 */
import type {Data} from '../api/types';
/** 调整活动叶最近的父分割，避免四窗口时误改整个根布局。 */
export function splitForView(layout:Data,view:number):Data|null{if(!layout.children)return null;if(layout.children.some((child:Data)=>child.view===view))return layout;for(const child of layout.children){const found=splitForView(child,view);if(found)return found;}return null;}
/** 复制更新指定父节点，只将合法布局声明交给后端复核。 */
export function withSplitRatio(layout:Data,view:number,ratio:number):Data{if(!layout.children)return layout;if(layout.children.some((child:Data)=>child.view===view))return {...layout,ratio};return {...layout,children:layout.children.map((child:Data)=>withSplitRatio(child,view,ratio))};}
/** 索引只在表单中存在，提交给输出服务的是非均匀的真实物理时间。 */
export function animationTimes(times:number[],start:number,stop:number,stride:number,reverse=false):number[]{if(!Number.isInteger(start)||!Number.isInteger(stop)||!Number.isInteger(stride)||stride<1||start<0||stop<start||stop>=times.length)throw new Error('动画帧范围或步长无效');const selected=times.filter((_,i)=>i>=start&&i<=stop&&(i-start)%stride===0);return reverse?selected.reverse():selected;}
/** 对象、视图、字段组合键区分自定义范围表单记忆，不扫描网格。 */
export function rangeIdentity(object:string,view:number,field?:{association?:string;name?:string;component?:unknown}|null){return `${view}:${object}:${field?.association||'point'}:${field?.name||''}:${field?.component??'magnitude'}`;}
