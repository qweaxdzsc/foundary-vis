/** 固定官方依赖构建只读组件资源；用户运行wheel不需要Node或Jupyter服务。 */
const fs=require('node:fs');
const path=require('node:path');
const crypto=require('node:crypto');
const esbuild=require('esbuild');
const postcss=require('postcss');
const prefix=require('postcss-prefix-selector');
const dependencies=process.env.AI4E_VIS_BROWSER_DEPENDENCIES||__dirname;
const root=path.resolve(__dirname,'../..');
const output=path.join(root,'src/ai4e_viz/trameUI/client/vendor/jupyterlab');
/** 构建同一锁文件的JS、隔离CSS及所有传递依赖许可证和摘要。 */
async function main() {
  fs.mkdirSync(output,{recursive:true});
  const result=await esbuild.build({entryPoints:[path.join(__dirname,'entry.js')],bundle:true,write:false,metafile:true,minify:true,format:'iife',target:'es2020',nodePaths:[path.join(dependencies,'node_modules')],loader:{'.svg':'text','.png':'dataurl'},define:{'process.env.NODE_ENV':'"production"'},legalComments:'eof'});
  fs.writeFileSync(path.join(output,'file-browser.js'),result.outputFiles[0].contents);
  const cssEntry=['@jupyterlab/theme-light-extension/style/variables.css','@lumino/widgets/style/index.css','@lumino/dragdrop/style/index.css','@jupyterlab/ui-components/style/index.css','@jupyterlab/apputils/style/index.css','@jupyterlab/docregistry/style/index.css','@jupyterlab/filebrowser/style/base.css'].map(name=>`@import "${name}";`).join('\n');
  const css=await esbuild.build({stdin:{contents:cssEntry,loader:'css',resolveDir:dependencies},bundle:true,write:false,minify:true,loader:{'.svg':'dataurl','.png':'dataurl','.woff':'dataurl','.woff2':'dataurl'},plugins:[{name:'jupyter-css-tilde',setup(build){build.onResolve({filter:/^~/},args=>({path:require.resolve(args.path.slice(1),{paths:[path.dirname(args.importer)]})}));}}]});
  const scoped=await postcss([prefix({prefix:'.phys-jupyter',transform:(prefix,selector)=>selector===':root'||selector==='body'||selector==='html'?prefix:`${prefix} ${selector}`})]).process(css.outputFiles[0].text,{from:undefined});
  fs.writeFileSync(path.join(output,'file-browser.css'),scoped.css);
  const lock=JSON.parse(fs.readFileSync(path.join(__dirname,'package-lock.json')));
  const used=new Set(Object.keys(result.metafile.inputs).flatMap(name=>Array.from(name.matchAll(/node_modules\/((?:@[^/]+\/)?[^/]+)/g),match=>match[1])));
  const licenses=[];
  for(const [dir,item] of Object.entries(lock.packages)) {
    if(!dir.startsWith('node_modules/')||!used.has(dir.split('node_modules/').at(-1))||!fs.existsSync(path.join(dependencies,dir)))continue;
    const location=path.join(dependencies,dir);
    const texts=fs.readdirSync(location).filter(name=>/^(LICENSE|COPYING|NOTICE)([.-]|$)/i.test(name)&&fs.statSync(path.join(location,name)).isFile()).map(name=>({name,text:fs.readFileSync(path.join(location,name),'utf8')}));
    if(!texts.length) {
      const name=dir.split('node_modules/').at(-1);
      const fallback=name.startsWith('@jupyterlab/')?'jupyterlab':name.startsWith('@lumino/')?'lumino':['@jupyter/react-components','@jupyter/web-components'].includes(name)?'jupyter-ui-toolkit':name==='@jupyter/ydoc'?'jupyter-ydoc':name.startsWith('@microsoft/')?'microsoft-fast':name==='json-schema-merge-allof'?'json-schema-merge-allof':null;
      if(!fallback)throw new Error('缺少依赖许可证：'+dir);
      texts.push({name:'upstream LICENSE',text:fs.readFileSync(path.join(__dirname,'licenses',fallback+'.txt'),'utf8')});
    }
    licenses.push({package:dir.replace(/^node_modules\//,''),version:item.version,license:item.license,texts});
  }
  fs.writeFileSync(path.join(output,'THIRD_PARTY_LICENSES.json'),JSON.stringify(licenses,null,2)+'\n');
  const sums={};for(const name of ['file-browser.js','file-browser.css','THIRD_PARTY_LICENSES.json'])sums[name]=crypto.createHash('sha256').update(fs.readFileSync(path.join(output,name))).digest('hex');
  fs.writeFileSync(path.join(output,'SHA256SUMS.json'),JSON.stringify(sums,null,2)+'\n');
  console.log(JSON.stringify(sums));
}
main().catch(error=>{console.error(error);process.exitCode=1;});
