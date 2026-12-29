/** 不同窗口、物理时间与范围表单保持独立，不用科学数据推导假结果。 */
import {describe,it,expect} from 'vitest';
import {splitForView,withSplitRatio,animationTimes,rangeIdentity} from '../src/workbench/presentation';
describe('多窗口布局与表单',()=>{
 it('只更新活动窗口最近父分割',()=>{const layout={direction:'vertical',ratio:.5,children:[{direction:'horizontal',ratio:.4,children:[{view:0},{view:1}]},{direction:'horizontal',ratio:.6,children:[{view:2},{view:3}]}]};const next=withSplitRatio(layout,1,.7);expect(next.ratio).toBe(.5);expect(next.children[0].ratio).toBe(.7);expect(next.children[1].ratio).toBe(.6);expect(splitForView(next,3)?.ratio).toBe(.6);expect(layout.children[0].ratio).toBe(.4);});
 it('帧索引提交真实非均匀时间，反向保留首尾',()=>{expect(animationTimes([0,.1,3.7,8,10],0,4,2,true)).toEqual([10,3.7,0]);expect(()=>animationTimes([0,1],0,3,1)).toThrow();expect(()=>animationTimes([0,1],0,1,0)).toThrow();});
 it('同名point/cell、分量与对象的颜色范围记忆互不覆盖',()=>{const keys=[rangeIdentity('a',0,{name:'V',association:'point',component:0}),rangeIdentity('a',0,{name:'V',association:'point',component:1}),rangeIdentity('a',0,{name:'V',association:'cell',component:0}),rangeIdentity('b',0,{name:'V',association:'point',component:0}),rangeIdentity('a',1,{name:'V',association:'point',component:0})];expect(new Set(keys).size).toBe(5);});
});
