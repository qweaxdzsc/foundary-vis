/** 顺序执行独立真实跨端场景，保留每组失败；不让单组失败掩盖其他组未验状态。 */
const fs=require('node:fs'),path=require('node:path'),crypto=require('node:crypto');
const {spawnSync}=require('node:child_process');
const root=path.resolve(__dirname,'../..'),evidence=process.env.AI4E_VIS_EVIDENCE;
if(!evidence||!process.env.AI4E_VIS_TEST_URL||!process.env.AI4E_VIS_FIXTURES)throw Error('必须指定授权候选、夹具与证据目录');
fs.mkdirSync(evidence,{recursive:true});
/** 固定本次加载的源码摘要，不沿用其他版本截图和结果。 */
function fingerprints(){const result={};for(const base of ['frontend/src','frontend/public','frontend/dist','frontend/dist-site','frontend/examples/host','server/src','contracts','tests/browser','deploy']){const walk=folder=>{for(const item of fs.readdirSync(path.join(root,folder),{withFileTypes:true})){if(['__pycache__'].includes(item.name))continue;const relative=path.join(folder,item.name);if(item.isDirectory())walk(relative);else result[relative]=crypto.createHash('sha256').update(fs.readFileSync(path.join(root,relative))).digest('hex');}};walk(base);}return result;}
const before=fingerprints(),results=[];
const groups=[['m1','react-workbench.cjs'],['science','react-science.cjs'],['files-exports','react-files-exports.cjs'],['interaction','react-interaction.cjs'],['details','react-details.cjs'],['lifecycle','react-lifecycle.cjs']];
// 正式逐项验收显式包含新补边界；单独候选诊断仍可只跑核心六组。
if(process.env.AI4E_VIS_FULL_ACCEPTANCE==='1')groups.push(['layout','react-layout.cjs'],['boundaries','react-boundaries.cjs'],['color-parity','react-color-parity.cjs'],['completeness','react-completeness.cjs']);
for(const [group,file]of groups){const location=path.join(evidence,group);fs.mkdirSync(location,{recursive:true});const result=spawnSync(process.execPath,[path.join(__dirname,file)],{cwd:root,env:{...process.env,AI4E_VIS_EVIDENCE:location},encoding:'utf8',timeout:720000,maxBuffer:8*1024*1024});fs.writeFileSync(path.join(location,'execution.log'),(result.stdout||'')+(result.stderr||''));process.stdout.write(result.stdout||'');process.stderr.write(result.stderr||'');results.push({group,status:result.status===0?'passed':'failed',exit_code:result.status,error:result.error?.message,report:path.join(group,'report.json')});}
const after=fingerprints(),same=JSON.stringify(before)===JSON.stringify(after);fs.writeFileSync(path.join(evidence,'suite.json'),JSON.stringify({target:process.env.AI4E_VIS_TEST_URL,time:new Date().toISOString(),source_unchanged:same,source_hashes:before,results,note:'每组report只证明其实际操作/断言；不代替87项逐条完整验收或正式入口验收。'},null,2));if(!same||results.some(x=>x.status!=='passed'))process.exitCode=1;
