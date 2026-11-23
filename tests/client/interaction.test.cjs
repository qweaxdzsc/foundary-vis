/** Trame 多视口指针归属：其他 tracker 不得截获正在进行的拖动。 */
const {readFileSync} = require('node:fs');
const {test, mock} = require('node:test');
const assert = require('node:assert/strict');
const path = require('node:path');
const vm = require('node:vm');


test('only the initiating viewport handles movement and release',()=>{
 const listeners={};
 const window={addEventListener:(name,fn)=>(listeners[name]??=[]).push(fn),removeEventListener:()=>{}};
 const sandbox={window,document:{addEventListener:()=>{}},setTimeout,clearTimeout,ResizeObserver:class{observe(){} disconnect(){}}};
 vm.createContext(sandbox);
 vm.runInContext(readFileSync(path.join(__dirname,'../../src/ai4e_viz/trameUI/client/interaction.js'),'utf8'),sandbox);
 let component;window.PhysInteraction.install({component:(_name,value)=>{component=value;}});
 const make=()=>{
  const viewport={contains:()=>false,addEventListener:()=>{},releasePointerCapture:mock.fn(),style:{}};
  const tracker={$el:{closest:()=>viewport},$emit:mock.fn(),view:null,eventPoint:()=>({x:.2,y:.3})};
  component.mounted.call(tracker);return tracker;
 };
 const first=make(),second=make();
 window.__physPlaneDrag=true;second._dragActive=true;second._dragObject='child';second._dragId='gesture';
 const event={preventDefault:mock.fn(),stopImmediatePropagation:mock.fn()};
 first.onPlaneMove(event);first.onPlaneUp();
 assert.equal(event.preventDefault.mock.calls.length,0);assert.equal(first.$emit.mock.calls.length,0);assert.equal(window.__physPlaneDrag,true);
 second.onPlaneMove(event);second.onPlaneUp();
 assert.ok(second.$emit.mock.calls.some(call=>JSON.stringify(call.arguments)===JSON.stringify(['plane-move',{x:.2,y:.3,identity:'child',token:'gesture'}])));
 assert.ok(second.$emit.mock.calls.some(call=>JSON.stringify(call.arguments)===JSON.stringify(['plane-release',{identity:'child',token:'gesture'}])));
 assert.equal(window.__physPlaneDrag,false);
});

test('plane press does not lock until server confirms',()=>{
 const listeners={};
 const window={addEventListener:(name,fn)=>(listeners[name]??=[]).push(fn),removeEventListener:()=>{}};
 const sandbox={window,document:{addEventListener:()=>{}},setTimeout,clearTimeout,ResizeObserver:class{observe(){} disconnect(){}}};
 vm.createContext(sandbox);
 vm.runInContext(readFileSync(path.join(__dirname,'../../src/ai4e_viz/trameUI/client/interaction.js'),'utf8'),sandbox);
 let component;window.PhysInteraction.install({component:(_name,value)=>{component=value;}});
 const viewport={contains:()=>false,addEventListener:()=>{},setPointerCapture:mock.fn(),releasePointerCapture:mock.fn(),style:{}};
 const tracker={
  $el:{closest:()=>viewport},
  $emit:mock.fn(),
  view:null,
  planeDragging:'',
  planeWidget:{visible:true,object:'slice',view:0,hitGeometry:{}},
  eventPoint:()=>({x:.2,y:.3,width:10,height:10}),
  worldRay:()=>[[0,0,0],[1,0,0]],
 };
 component.mounted.call(tracker);
 window.__physPlaneDrag=false;
 tracker.onPlaneDown({button:0,pointerId:1,preventDefault:mock.fn(),stopImmediatePropagation:mock.fn()});
 assert.equal(window.__physPlaneDrag,false);
  tracker._pendingPress=true;
  tracker.planeDragging='axis_x';
  component.methods.confirmPlaneLock.call(tracker);
  assert.equal(window.__physPlaneDrag,true);
  assert.equal(tracker._dragActive,true);
});

test('rotate pan and wheel skip camera sync and plane hover',()=>{
 const listeners={};
 const window={addEventListener:(name,fn)=>(listeners[name]??=[]).push(fn),removeEventListener:()=>{}};
 const sandbox={window,document:{addEventListener:()=>{}},setTimeout,clearTimeout,ResizeObserver:class{observe(){} disconnect(){}}};
 vm.createContext(sandbox);
 vm.runInContext(readFileSync(path.join(__dirname,'../../src/ai4e_viz/trameUI/client/interaction.js'),'utf8'),sandbox);
 let component;window.PhysInteraction.install({component:(_name,value)=>{component=value;}});
 const viewport={contains:()=>true,addEventListener:()=>{},releasePointerCapture:mock.fn(),style:{}};
 const tracker={
  $el:{closest:()=>viewport},
  $emit:mock.fn(),
  $nextTick:(fn)=>fn(),
  view:null,
  planeWidget:{visible:true,object:'slice',view:0,hitGeometry:{}},
  eventPoint:()=>({x:.2,y:.3,width:10,height:10}),
  worldRay:()=>[[0,0,0],[1,0,0]],
  syncAxes:mock.fn(),
  syncCameras:mock.fn(),
 };
 Object.assign(tracker,component.methods);
 tracker.syncAxes=mock.fn();
 tracker.syncCameras=mock.fn();
 component.mounted.call(tracker);
 tracker.markWheel();
 assert.equal(window.__physWheelZoom,true);
 assert.equal(window.__physCameraOrbit,true);
 tracker.onPlaneMove({preventDefault:mock.fn(),stopImmediatePropagation:mock.fn(),target:viewport});
 assert.ok(tracker.$emit.mock.calls.some(call=>JSON.stringify(call.arguments)===JSON.stringify(['wheel-zoom',true])));
 assert.ok(tracker.$emit.mock.calls.some(call=>JSON.stringify(call.arguments)===JSON.stringify(['camera-navigate',true])));
 assert.ok(!tracker.$emit.mock.calls.some(call=>call.arguments[0]==='plane-hover'));
 component.watch.cameras.call(tracker);
 assert.equal(tracker.syncCameras.mock.calls.length,0);
 tracker.$emit.mock.resetCalls();
 window.__physWheelZoom=false;
 window.__physCameraOrbit=false;
 tracker._orbitActive=false;
 tracker._wheelActive=false;
 tracker.onOrbitStart({button:2,preventDefault:mock.fn()});
 assert.equal(window.__physCameraOrbit,true);
 tracker.onPlaneMove({preventDefault:mock.fn(),stopImmediatePropagation:mock.fn(),target:viewport});
 assert.ok(!tracker.$emit.mock.calls.some(call=>call.arguments[0]==='plane-hover'));
 component.watch.cameras.call(tracker);
 assert.equal(tracker.syncCameras.mock.calls.length,0);
});

test('axes follow local camera during orbit not only pointerup',()=>{
 const listeners={};
 const frames=[];
 const raf=(fn)=>{frames.push(fn);return frames.length;};
 const window={
  addEventListener:(name,fn)=>(listeners[name]??=[]).push(fn),
  removeEventListener:()=>{},
  requestAnimationFrame:raf,
  cancelAnimationFrame:()=>{},
 };
 const sandbox={
  window,
  document:{addEventListener:()=>{}},
  setTimeout,
  clearTimeout,
  requestAnimationFrame:raf,
  cancelAnimationFrame:()=>{},
  ResizeObserver:class{observe(){} disconnect(){}},
 };
 vm.createContext(sandbox);
 vm.runInContext(readFileSync(path.join(__dirname,'../../src/ai4e_viz/trameUI/client/interaction.js'),'utf8'),sandbox);
 let component;window.PhysInteraction.install({component:(_name,value)=>{component=value;}});
 const markerCamera={set:mock.fn()};
 const mainCamera={
  position:[4,5,6],
  focal:[1,1,1],
  viewUp:[0,0,1],
  getPosition(){return this.position;},
  getFocalPoint(){return this.focal;},
  getViewUp(){return this.viewUp;},
 };
 const viewport={contains:()=>true,addEventListener:()=>{},releasePointerCapture:mock.fn(),style:{}};
 const tracker={
  $el:{closest:()=>viewport},
  $emit:mock.fn(),
  view:{
   renderWindow:{
    render:mock.fn(),
    getRenderers:()=>[
     {getLayer:()=>0,getViewport:()=>[0,0,1,1],getActiveCamera:()=>mainCamera},
     {getLayer:()=>2,getViewport:()=>[0.02,0.03,0.18,0.22],getActiveCamera:()=>markerCamera},
    ],
   },
   interactor:{
    onStartAnimation:()=>({unsubscribe:()=>{}}),
    onAnimation:(fn)=>({unsubscribe:()=>{},fn}),
    onEndAnimation:()=>({unsubscribe:()=>{}}),
   },
  },
  planeWidget:{visible:false,hitGeometry:{}},
  eventPoint:()=>({x:.2,y:.3,width:10,height:10}),
  worldRay:()=>[[0,0,0],[1,0,0]],
  cameraNavigating:false,
  wheelZooming:false,
 };
 Object.assign(tracker,component.methods);
 component.mounted.call(tracker);
 tracker.onOrbitStart({button:2,preventDefault:mock.fn()});
 assert.ok(markerCamera.set.mock.calls.length > 0);
 markerCamera.set.mock.resetCalls();
 mainCamera.position=[10,11,12];
 tracker.onPlaneMove({preventDefault:mock.fn(),stopImmediatePropagation:mock.fn(),target:viewport});
 assert.deepEqual(JSON.parse(JSON.stringify(Object.fromEntries(["position","focalPoint","viewUp"].map(key=>[key,markerCamera.set.mock.calls.at(-1).arguments[0][key]])))),{
  position:[9,10,11],
  focalPoint:[0,0,0],
  viewUp:[0,0,1],
 });
 frames[0]?.();
 assert.ok(tracker.view.renderWindow.render.mock.calls.length > 0);
});

test('geometry scene reload does not reapply stale cameras',()=>{
 const listeners={};
 const window={addEventListener:(name,fn)=>(listeners[name]??=[]).push(fn),removeEventListener:()=>{}};
 const sandbox={window,document:{addEventListener:()=>{}},setTimeout,clearTimeout,ResizeObserver:class{observe(){} disconnect(){}}};
 vm.createContext(sandbox);
 vm.runInContext(readFileSync(path.join(__dirname,'../../src/ai4e_viz/trameUI/client/interaction.js'),'utf8'),sandbox);
 let component;window.PhysInteraction.install({component:(_name,value)=>{component=value;}});
 const viewport={contains:()=>true,addEventListener:()=>{},releasePointerCapture:mock.fn(),style:{}};
 const tracker={
  $el:{closest:()=>viewport},
  $emit:mock.fn(),
  $nextTick:(fn)=>fn(),
  view:null,
  planeWidget:{visible:true,hitGeometry:{}},
  eventPoint:()=>({x:.2,y:.3,width:10,height:10}),
  worldRay:()=>[[0,0,0],[1,0,0]],
  syncCameras:mock.fn(),
  cameraNavigating:false,
  wheelZooming:false,
 };
 Object.assign(tracker,component.methods);
 tracker.syncCameras=mock.fn();
 component.mounted.call(tracker);
 tracker.ready();
 assert.equal(tracker.syncCameras.mock.calls.length,1);
 tracker.syncCameras.mock.resetCalls();
 tracker.ready();
 assert.equal(tracker.syncCameras.mock.calls.length,0);
 component.watch.cameras.call(tracker);
 assert.equal(tracker.syncCameras.mock.calls.length,1);
});

test('pointer down activates the viewport under the pointer',()=>{
 const listeners={};
 const window={addEventListener:(name,fn)=>(listeners[name]??=[]).push(fn),removeEventListener:()=>{}};
 const sandbox={window,document:{addEventListener:()=>{}},setTimeout,clearTimeout,ResizeObserver:class{observe(){} disconnect(){}}};
 vm.createContext(sandbox);
 vm.runInContext(readFileSync(path.join(__dirname,'../../src/ai4e_viz/trameUI/client/interaction.js'),'utf8'),sandbox);
 let component;window.PhysInteraction.install({component:(_name,value)=>{component=value;}});
 const viewport={contains:()=>true,addEventListener:()=>{},releasePointerCapture:mock.fn(),style:{}};
 const tracker={
  $el:{closest:()=>viewport},
  $emit:mock.fn(),
  view:{
   renderWindow:{
    getRenderers:()=>[
     {getLayer:()=>0,getViewport:()=>[0,0,0.5,1]},
     {getLayer:()=>0,getViewport:()=>[0.5,0,1,1]},
    ],
   },
   interactor:{
    onStartAnimation:()=>({unsubscribe:()=>{}}),
    onAnimation:()=>({unsubscribe:()=>{}}),
    onEndAnimation:()=>({unsubscribe:()=>{}}),
   },
  },
  viewIds:[0,1],
  cameras:[],
  planeWidget:{visible:false,hitGeometry:{}},
  eventPoint:()=>({x:0.7,y:0.4,width:10,height:10}),
  worldRay:()=>[[0,0,0],[1,0,0]],
 };
 Object.assign(tracker,component.methods);
 tracker.eventPoint=()=>({x:0.7,y:0.4,width:10,height:10});
 component.mounted.call(tracker);
 tracker.onOrbitStart({button:2,preventDefault:mock.fn()});
 assert.ok(tracker.$emit.mock.calls.some(call=>JSON.stringify(call.arguments)===JSON.stringify(['view-activate',1])));
});

test('handoff does not emit remote camera gestures',()=>{
 const listeners={};
 const window={addEventListener:(name,fn)=>(listeners[name]??=[]).push(fn),removeEventListener:()=>{}};
 const sandbox={window,document:{addEventListener:()=>{}},setTimeout,clearTimeout,ResizeObserver:class{observe(){} disconnect(){}}};
 vm.createContext(sandbox);
 vm.runInContext(readFileSync(path.join(__dirname,'../../src/ai4e_viz/trameUI/client/interaction.js'),'utf8'),sandbox);
 let component;window.PhysInteraction.install({component:(_name,value)=>{component=value;}});
 const viewport={contains:()=>true,addEventListener:()=>{},releasePointerCapture:mock.fn(),style:{}};
 const tracker={
  $el:{closest:()=>viewport},
  $emit:mock.fn(),
  view:null,
  planeWidget:{visible:false,hitGeometry:{}},
  eventPoint:()=>({x:.2,y:.3,width:10,height:10}),
  worldRay:()=>[[0,0,0],[1,0,0]],
  remoteHandoff:true,
  useRemoteView:true,
  remoteReady:false,
 };
 Object.assign(tracker,component.methods);
 component.mounted.call(tracker);
 tracker.onOrbitStart({button:2,preventDefault:mock.fn()});
 tracker.onWheel();
 assert.ok(!tracker.$emit.mock.calls.some(call=>JSON.stringify(call.arguments)===JSON.stringify(['camera-navigate',true])));
 assert.ok(!tracker.$emit.mock.calls.some(call=>JSON.stringify(call.arguments)===JSON.stringify(['wheel-zoom',true])));
 assert.notEqual(window.__physCameraOrbit,true);
 assert.notEqual(window.__physWheelZoom,true);
});

test('syncAxes copies main camera orientation onto decoration layer',()=>{
 const listeners={};
 const window={addEventListener:(name,fn)=>(listeners[name]??=[]).push(fn),removeEventListener:()=>{}};
 const sandbox={window,document:{addEventListener:()=>{}},setTimeout,clearTimeout,ResizeObserver:class{observe(){} disconnect(){}}};
 vm.createContext(sandbox);
 vm.runInContext(readFileSync(path.join(__dirname,'../../src/ai4e_viz/trameUI/client/interaction.js'),'utf8'),sandbox);
 let component;window.PhysInteraction.install({component:(_name,value)=>{component=value;}});
 const markerCamera={set:mock.fn()};
 const tracker={
  view:{
   renderWindow:{
    getRenderers:()=>[
     {getLayer:()=>0,getViewport:()=>[0,0,1,1],getActiveCamera:()=>({
      getPosition:()=>[4,5,6],
      getFocalPoint:()=>[1,1,1],
      getViewUp:()=>[0,0,1],
     })},
     {getLayer:()=>2,getViewport:()=>[0.02,0.03,0.18,0.22],getActiveCamera:()=>markerCamera},
    ],
   },
  },
 };
 component.methods.syncAxes.call(tracker);
 assert.deepEqual(JSON.parse(JSON.stringify(markerCamera.set.mock.calls.at(-1).arguments[0])),{
  position:[3,4,5],
  focalPoint:[0,0,0],
  viewUp:[0,0,1],
  parallelProjection:true,
  parallelScale:1.4,
 });
});
