/** 按本次用户授权目录适配 JupyterLab 官方文件浏览器；仅传递根身份和相对路径。 */
(() => {
  /** 将现有分页目录 API 适配为只读 Contents；不枚举子树、不请求文件字节。 */
  function connector(load,initial) {
    const roots=initial.roots.map(root=>({...root}));
    let first=initial;
    const files=new Map();
    /** 检查组件交接的目录，根权限仍由服务端核验。 */
    function check(root,path) {
      if(!roots.some(value=>value.value===root))throw new Error('未授权的文件目录');
      path=path.replace(/^\/+|\/+$/g,'');
      if(path.split('/').some(value=>value==='..'||value==='.')||path.includes('\\'))throw new Error('无效的根内路径');
      return path;
    }
    /** 创建官方 Contents 元数据；未知时间保持未知且UI不显示日期列。 */
    function metadata(name,path,directory) {
      return {name,path,type:directory?'directory':'file',writable:false,created:'',last_modified:'',mimetype:null,format:null,content:null};
    }
    return {
      roots,
      /** 读取当前目录所有页，校验响应身份与连续页码，拒绝跨根/循环分页。 */
      async directory(root,path='') {
        path=check(root,path);
        let page=first&&first.root_id===root&&first.directory===path?first:await load(root,path,0);
        first=null;
        const items=[];let offset=0;
        while(true) {
          if(page.root_id!==root||page.directory!==path||page.offset!==offset||!Array.isArray(page.items))throw new Error('目录响应身份或分页不一致');
          for(const item of page.items) {
            const expected=path?`${path}/${item.name}`:item.name;
            if(item.path!==expected||item.name.includes('/')||item.name.includes('\\'))throw new Error('目录项不在当前授权目录内');
            const value=metadata(item.name,item.path,item.directory);
            items.push(value);files.set(`${root}:${item.path}`,{root_id:root,path:item.path,directory:item.directory});
          }
          if(!page.more)break;
          if(!page.items.length)throw new Error('目录分页没有进展');
          offset+=page.items.length;page=await load(root,path,offset);
        }
        return {...metadata(roots.find(value=>value.value===root).text,path,true),format:'json',content:items};
      },
      /** 只接受实际列举过的文件，不将目录、未知身份或伪造路径当作选择。 */
      selection(path) {const item=files.get(path);return item&&!item.directory?{root_id:item.root_id,path:item.path}:null;},
    };
  }

  window.PhysFileBrowser={connector,
    /** Vue 2只作为挂载点；完整文件列表及交互由官方 JupyterLab widget 负责。 */
    install(Vue) {
      Vue.component('phys-server-files',{
        props:['busy'],
        template:`<div class="phys-server-browser" :class="{'phys-server-browser-busy':busy}" aria-label="授权服务器文件">
          <div class="phys-files-user">用户：{{username || '未提供用户'}} · 仅可访问本次授权目录</div>
          <label v-if="roots.length">允许目录 <select aria-label="允许目录" v-model="root" @change="changeRoot" :disabled="busy"><option v-for="item in roots" :key="item.value" :value="item.value">{{item.text}}</option></select></label>
          <div role="alert" v-if="message">{{message}}</div><div class="phys-jupyter" ref="browser"></div></div>`,
        /** 每次打开表单独立取得当前上下文的授权目录，不保留其他用户路径。 */
        data() {return {roots:[],root:'',username:'',message:'正在读取授权目录…'};},
        async mounted() {
          this._abort=new AbortController();
          try {
            const load=(root_id='',directory='',offset=0)=>window.ai4eWorkspace.serverFiles({root_id,directory,offset},this._abort.signal);
            const first=await load();
            if(this._abort.signal.aborted)return;
            this.roots=first.roots;this.root=first.root_id;this.username=first.username;
            if(!this.roots.length){this.message='本次用户没有获授权的浏览目录。';return;}
            this._adapter=connector(load,first);this.message='';
            await this.$nextTick();this.changeRoot();
          } catch(error) {if(!this._abort.signal.aborted)this.message=error.message;}
        },
        methods:{
          /** 切换仅限服务交付的授权根，销毁旧widget避免保留其他目录选择。 */
          changeRoot() {
            this._manager?.dispose();this.$emit('selection',{});this.message='';
            if(this._abort.signal.aborted)return;
            this._manager=window.PhysJupyterFiles.mount(this.$refs.browser,this._adapter,this.root,
              item=>{if(!this._abort.signal.aborted)this.$emit('selection',item||{});},
              message=>{if(!this._abort.signal.aborted)this.message=message;});
          },
        },
        /** 关闭表单中止目录请求，释放组件事件及观察器。 */
        beforeDestroy() {this._abort.abort();this._manager?.dispose();},
      });
    },
  };
})();
