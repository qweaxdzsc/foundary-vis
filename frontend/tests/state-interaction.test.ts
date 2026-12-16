/** 修订防回退与真实六手柄射线命中的纯函数边界。 */
import {describe,it,expect} from 'vitest';
import type {SessionState} from '../src/api/types';
import {acceptState,clearDraft,visibilityReceipt} from '../src/session/state';
import {worldRay,hitPlaneHandle} from '../src/render/interaction';
import {fieldKey,fieldValue,seedSurfaceKey,seedSurfaceReference} from '../src/workbench/ParameterEditor';
const state=(scene:number,event:number)=>({scene_revision:scene,event_seq:event,presentation_revision:event}) as SessionState;
describe('场景修订',()=>{
 it('拒绝旧场景及同场景迟到事件，接受呈现更新',()=>{const latest=state(3,7);expect(acceptState(latest,state(2,99))).toBe(latest);expect(acceptState(latest,state(3,6))).toBe(latest);expect(acceptState(latest,state(3,8)).event_seq).toBe(8);});
 it('应用只清对应草稿，不丢其他对象',()=>{const values:any={a:{dirty:true},b:{dirty:true}};expect(clearDraft(values,'a')).toEqual({b:{dirty:true}});expect(values.a).toBeDefined();});
});
describe('真实六手柄与坐标',()=>{
 const geometry={axis_x:[-1,-1,0,1,-1,0,0,1,0],rotate_z:[-1,-1,1,1,-1,1,0,1,1],translate:[-100,-100,3,100,-100,3,0,100,3]};
 it('选择射线最近的真实手柄，忽略虚构名与未命中区域',()=>{expect(hitPlaneHandle(geometry,[[0,0,5],[0,0,-5]])).toBe('rotate_z');expect(hitPlaneHandle(geometry,[[50,50,5],[50,50,-5]])).toBeNull();expect(hitPlaneHandle(geometry,[[0,0,5],[0,0,4]])).toBeNull();});
 it('正交相机中心与边缘射线遵循真实视口比例',()=>{const camera={position:[0,0,10],focal_point:[0,0,0],view_up:[0,1,0],parallel_projection:true,parallel_scale:2};const ray=worldRay(camera,.5,.5,2)!;expect(ray[0][0]).toBeCloseTo(0);expect(ray[0][1]).toBeCloseTo(0);expect(worldRay(camera,1,1,2)![0].slice(0,2)).toEqual([4,2]);expect(worldRay({},.5,.5,1)).toBeNull();});
});
describe('原UI字段和命名面身份',()=>{
 it('区分point/cell同名和向量分量',()=>{expect(fieldKey({name:'T',association:'cell'})).toBe('cell|T');expect(fieldValue('point|Velocity',1)).toEqual({association:'point',name:'Velocity',component:1});expect(fieldValue('')).toBeNull();});
 it('命名面保留对象/块/patch真实引用，名称允许冒号',()=>{for(const key of ['object:node-1','patch:wall:upper','block:2:wall:upper'])expect(seedSurfaceKey(seedSurfaceReference(key))).toBe(key);expect(()=>seedSurfaceReference('fake:no')).toThrow();});
});

it('仅连续的显隐回执复用当前几何，场景、会话、相机修订和事件缺口使复用失效',()=>{
 const hide=visibilityReceipt('a',state(3,4),state(3,5));
 expect(visibilityReceipt('a',state(3,5),state(3,6),hide)?.geometry).toBe(4);
 expect(visibilityReceipt('b',state(3,5),state(3,6),hide)?.geometry).toBe(5);
 expect(visibilityReceipt('a',state(3,6),state(3,7),hide)?.geometry).toBe(6);
 expect(visibilityReceipt('a',state(3,5),state(4,6),hide)).toBeUndefined();
 expect(visibilityReceipt('a',state(3,5),state(3,7),hide)).toBeUndefined();
 expect(visibilityReceipt('a',state(3,5),{...state(3,6),event_seq:8},hide)).toBeUndefined();
});
