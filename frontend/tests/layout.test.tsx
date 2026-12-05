// @vitest-environment jsdom
/** 工作台外壳：面板收起状态持久化、全部功能过滤与执行。只测界面状态，不涉及会话。 */
import {act} from 'react';
import {createRoot,type Root} from 'react-dom/client';
import {afterEach,beforeEach,describe,expect,it,vi} from 'vitest';
import {AllFeatures,PanelToggles,usePanels} from '../src/workbench/layout';

let root:Root,node:HTMLDivElement;
beforeEach(()=>{(globalThis as any).IS_REACT_ACT_ENVIRONMENT=true;localStorage.clear();node=document.createElement('div');document.body.append(node);root=createRoot(node);});
afterEach(()=>{act(()=>root.unmount());node.remove();});
const button=(name:string)=>node.querySelector(`button[aria-label="${name}"]`) as HTMLButtonElement;

function Panels(){const {panels,toggle}=usePanels();return <><PanelToggles panels={panels} onToggle={toggle}/><output>{JSON.stringify(panels)}</output></>;}
describe('面板收起',()=>{
 it('默认全展开，切换后写入本地并在重新挂载后保持',()=>{
  act(()=>root.render(<Panels/>));
  expect(button('左侧面板').getAttribute('aria-pressed')).toBe('true');
  act(()=>button('左侧面板').click());
  act(()=>button('时间轴面板').click());
  expect(JSON.parse(node.querySelector('output')!.textContent!)).toEqual({left:false,right:true,bottom:false});
  act(()=>root.unmount());root=createRoot(node);
  act(()=>root.render(<Panels/>));
  expect(button('左侧面板').getAttribute('aria-pressed')).toBe('false');
  expect(button('属性面板').getAttribute('aria-pressed')).toBe('true');
 });
 it('本地记录损坏或不可用时回到全展开',()=>{
  localStorage.setItem('vis.workbench.panels','{bad');
  act(()=>root.render(<Panels/>));
  expect(JSON.parse(node.querySelector('output')!.textContent!)).toEqual({left:true,right:true,bottom:true});
 });
});

describe('全部功能',()=>{
 it('打开后才渲染条目，可按名称过滤，点击执行并收起',()=>{
  const run=vi.fn();
  act(()=>root.render(<AllFeatures groups={[{name:'文件',items:[{label:'保存配置',run}]},{name:'分析',items:[{label:'切面',run:vi.fn()},{label:'禁用项',run:vi.fn(),disabled:true}]}]}/>));
  expect(node.textContent).not.toContain('保存配置');
  act(()=>(node.querySelector('.vis-all-features-trigger') as HTMLButtonElement).click());
  const search=node.querySelector('input[aria-label="搜索功能"]') as HTMLInputElement;
  act(()=>{Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value')!.set!.call(search,'保存');search.dispatchEvent(new Event('input',{bubbles:true}));});
  expect(node.textContent).toContain('保存配置');
  expect(node.textContent).not.toContain('切面');
  act(()=>[...node.querySelectorAll('button')].find(item=>item.textContent==='保存配置')!.click());
  expect(run).toHaveBeenCalledTimes(1);
  expect(node.querySelector('[role=dialog]')).toBeNull();
 });
});
