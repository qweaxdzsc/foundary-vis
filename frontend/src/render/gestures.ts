/** 将工作台手势意图映射至既有VTK鼠标协议，不引入第二份科学相机算法。 */
export type GestureMode='select'|'rotate'|'pan'|'zoom';
/** 远程VTK的左键+Shift为平移、左键+Control为缩放；其它物理按键保留。 */
export function remoteGesture<T extends Record<string,unknown>>(event:T,mode:string):T{if(!event.buttonLeft)return event;if(mode==='select')return {...event,buttonLeft:0,buttonMiddle:0,buttonRight:0,action:'up'};if(mode==='pan')return {...event,shiftKey:1,ctrlKey:0};if(mode==='zoom')return {...event,shiftKey:0,ctrlKey:1};return {...event,shiftKey:0,ctrlKey:0};}
