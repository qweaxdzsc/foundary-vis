/** 远程模式沿用VTK的鼠标语义，工具栏选择不只是按钮状态。 */
import {describe,it,expect} from 'vitest';
import {remoteGesture} from '../src/render/gestures';
describe('远程真实手势映射',()=>{
 const down={action:'down',buttonLeft:1,buttonMiddle:0,buttonRight:0,x:.2,y:.4,view:'4',shiftKey:0,ctrlKey:0};
 it('左键平移发送Shift，缩放发送Control，旋转清两者',()=>{expect(remoteGesture(down,'pan')).toMatchObject({shiftKey:1,ctrlKey:0,view:'4',x:.2});expect(remoteGesture(down,'zoom')).toMatchObject({shiftKey:0,ctrlKey:1});expect(remoteGesture({...down,shiftKey:1},'rotate')).toMatchObject({shiftKey:0,ctrlKey:0});});
 it('选择模式禁止相机按键，其他物理按键保持原协议',()=>{expect(remoteGesture(down,'select')).toMatchObject({action:'up',buttonLeft:0,buttonMiddle:0,buttonRight:0});const middle={...down,buttonLeft:0,buttonMiddle:1};expect(remoteGesture(middle,'pan')).toBe(middle);});
});
