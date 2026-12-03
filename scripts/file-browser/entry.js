/** 将官方 JupyterLab 文件浏览 widget 作为只读选择器嵌入 Trame；不创建 Jupyter 会话或内核。 */
import {FileBrowser, FilterFileBrowserModel} from '@jupyterlab/filebrowser';
import {ContentsManager, ServerConnection} from '@jupyterlab/services';
import {DocumentRegistry} from '@jupyterlab/docregistry';
import {ToolbarButton} from '@jupyterlab/apputils';
import {refreshIcon, homeIcon} from '@jupyterlab/ui-components';
import {Widget} from '@lumino/widgets';
import {Signal} from '@lumino/signaling';

/** 建立官方只读驱动：内容仅来自现有授权目录接口，所有写入和下载入口明确拒绝。 */
class ReadOnlyDrive {
  constructor(name, adapter) {
    this.name=name;this.adapter=adapter;this.isDisposed=false;
    this.fileChanged=new Signal(this);this.serverSettings=ServerConnection.makeSettings();
  }
  /** 获得目录元数据，永远不走 Jupyter 默认服务器。 */
  get(path) {return this.adapter.directory(this.name,path);}
  /** 权限在后端仍再次验证；驱动也不提供任何文件变更能力。 */
  async reject() {throw new Error('服务器文件浏览器只允许读取目录和选择文件');}
  getDownloadUrl() {return this.reject();}
  newUntitled() {return this.reject();}
  delete() {return this.reject();}
  rename() {return this.reject();}
  save() {return this.reject();}
  copy() {return this.reject();}
  createCheckpoint() {return this.reject();}
  listCheckpoints() {return this.reject();}
  restoreCheckpoint() {return this.reject();}
  deleteCheckpoint() {return this.reject();}
  /** 组件退出释放信号。 */
  dispose() {this.isDisposed=true;Signal.clearData(this);}
}

/** 挂载真实官方 widget；外层只提供授权根选择和已选文件确认。 */
function mount(node,adapter,root,onSelect,onError) {
  const contents=new ContentsManager({defaultDrive:new ReadOnlyDrive('',adapter)});
  for(const grant of adapter.roots)contents.addDrive(new ReadOnlyDrive(grant.value,adapter));
  const registry=new DocumentRegistry();
  const manager={services:{contents,sessions:{runningChanged:null,running:()=>[][Symbol.iterator]()},kernelspecs:{specs:null},ready:Promise.resolve()},registry};
  manager.services.sessions.runningChanged=new Signal(manager.services.sessions);
  manager.activateRequested=new Signal(manager);
  // 该组件只选择文件，没有文档编辑器；键盘等潜在写操作也进入明确拒绝分支。
  for(const action of ['copy','rename','deleteFile','newUntitled'])manager[action]=()=>Promise.reject(new Error('只读文件选择器'));
  manager.openOrReveal=path=>onSelect(adapter.selection(path));
  manager.findWidget=()=>undefined;
  manager.open=manager.openOrReveal;
  const model=new FilterFileBrowserModel({manager,driveName:root,auto:false,allowFileUploads:false});
  const browser=new FileBrowser({id:'vis-authorized-files',model,restore:false,handleOpenFile:path=>onSelect(adapter.selection(path))});
  browser.showLastModifiedColumn=false;browser.showFileFilter=true;browser.allowFileUploads=false;
  // 默认全盘浏览不能由组件再隐藏点目录；后端仍决定是否可读取每一项。
  browser.showHiddenFiles=true;
  browser.listing.setAllowDragDropUpload(false);
  let navigating=0, navigationError=null;
  browser.selectionChanged.connect(()=>{
    if(navigating)return;
    const selected=Array.from(browser.selectedItems());
    onSelect(selected.length===1&&selected[0].type!=='directory'?adapter.selection(selected[0].path):null);
  });
  model.pathChanged.connect(()=>onSelect(null));
  model.connectionFailure.connect((sender,error)=>{navigationError=error;onError(error.message);});
  browser.toolbar.addItem('root',new ToolbarButton({icon:homeIcon,tooltip:'回到授权目录',onClick:()=>model.cd('/')}));
  browser.toolbar.addItem('refresh',new ToolbarButton({icon:refreshIcon,tooltip:'刷新目录',onClick:()=>model.refresh()}));
  // 只读选择器不允许重命名、删除、剪切或拖动；不是仅靠隐藏工具按钮限制。
  const preventWrite=event=>{
    // 编辑地址或筛选文字时，粘贴/剪切/Delete只修改文字，不能当成文件写操作拦截。
    const editing=event.composedPath().some(target=>target instanceof Element&&target.matches('input,textarea,[contenteditable="true"]'));
    if(editing)return;
    if(event.type==='keydown'&&(event.key==='F2'||event.key==='Delete'||(event.ctrlKey||event.metaKey)&&['x','v','d'].includes(event.key.toLowerCase()))) {
      event.preventDefault();event.stopImmediatePropagation();
    }
    if(['dragstart','drop','contextmenu'].includes(event.type)){event.preventDefault();event.stopImmediatePropagation();}
  };
  for(const name of ['keydown','dragstart','drop','contextmenu'])browser.node.addEventListener(name,preventWrite,true);
  Widget.attach(browser,node);
  const resize=new ResizeObserver(()=>browser.fit());resize.observe(node);
  const ready=model.restore('vis-authorized-files').then(()=>model.cd('/'));
  browser.fit();
  return {async navigate(directory,selection){
    navigating++;
    try {
      await ready;if(browser.isDisposed)return null;
      navigationError=null;await model.cd('/'+directory);
      if(navigationError)throw navigationError;
      if(browser.isDisposed)return null;
      if(selection){await browser.listing.selectItemByName(selection.split('/').at(-1));return adapter.selection(`${root}:${selection}`);}
      return null;
    } finally {navigating--;}
  },dispose(){
    resize.disconnect();
    // Vue可能先移除祖先DOM；面包屑内部另有独立附着的路径导航widget。
    // 在隐藏节点中恢复DOM连接，让官方dispose递归完成原生分离协议，不访问其私有对象。
    const parking=browser.isAttached&&!browser.node.isConnected?document.createElement('div'):null;
    if(parking){parking.hidden=true;document.body.appendChild(parking);parking.appendChild(browser.node);}
    try {browser.dispose();} finally {parking?.remove();model.dispose();contents.dispose();registry.dispose();}
  }};
}
window.PhysJupyterFiles={mount,version:'4.6.6'};
