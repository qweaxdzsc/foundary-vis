/** 统一舞台窗口布局引擎：三维视图、折线图窗与数据视图共用一套确定性坐标，消除分轨割裂与布局按钮失效。 */

export type StageLayoutMode = 'single' | 'columns' | 'rows' | 'focus';
export type StageBox = [number, number, number, number];

export interface LayoutButtonInfo {
 mode:StageLayoutMode;
 label:string;
 disabled:boolean;
 title:string;
}

const MODE_LABELS:Record<StageLayoutMode,string>={
 single:'单视图',
 columns:'左右排列',
 rows:'上下排列',
 focus:'一大两小',
};

/** 方案 A：窗口数不足时禁用对应布局按钮并给出明确引导，不静默失效也不误建多余 VTK 视图。 */
export function layoutButtonInfos(windowCount:number):LayoutButtonInfo[]{
 const modes:StageLayoutMode[]=['single','columns','rows','focus'];
 return modes.map(mode=>{
  const label=MODE_LABELS[mode];
  if(windowCount<=0){
   return {mode,label,disabled:true,title:`${label}（请先新建视图）`};
  }
  if((mode==='columns'||mode==='rows')&&windowCount<2){
   return {mode,label,disabled:true,title:`${label}（至少需要 2 个窗口）`};
  }
  if(mode==='focus'&&windowCount<3){
   return {mode,label,disabled:true,title:`${label}（至少需要 3 个窗口）`};
  }
  return {mode,label,disabled:false,title:label};
 });
}

/** 窗口数低于当前布局门槛时自动平滑降级，避免界面出现空白或失配布局。 */
export function resolveStageLayout(requested:StageLayoutMode,windowCount:number):StageLayoutMode{
 if(windowCount<=1)return 'single';
 if(windowCount===2&&requested==='focus')return 'columns';
 return requested;
}

/** 计算全部打开窗口在统一舞台中的归一化矩形 [x, y, w, h]；单视图隐藏的窗口返回 null。 */
export function computeStageBoxes(
 windowKeys:readonly string[],
 requestedLayout:StageLayoutMode,
 focusKey:string,
):Record<string,StageBox|null>{
 const n=windowKeys.length;
 if(n===0)return {};
 const layout=resolveStageLayout(requestedLayout,n);
 const active=windowKeys.includes(focusKey)?focusKey:windowKeys[0];
 const result:Record<string,StageBox|null>={};

 if(layout==='single'){
  for(const key of windowKeys)result[key]=key===active?[0,0,1,1]:null;
  return result;
 }

 if(layout==='focus'){
  const rest=windowKeys.filter(k=>k!==active);
  result[active]=[0,0,1,rest.length?0.62:1];
  for(let i=0;i<rest.length;i++){
   result[rest[i]]=[i/rest.length,0.62,1/rest.length,0.38];
  }
  return result;
 }

 if(layout==='columns'){
  if(n<=3){
   for(let i=0;i<n;i++)result[windowKeys[i]]=[i/n,0,1/n,1];
   return result;
  }
  // 4 个及以上窗口：横向优先 2 行网格（每行平铺），比极窄 4 竖条更易读
  const topCount=Math.ceil(n/2);
  const bottomCount=n-topCount;
  for(let i=0;i<topCount;i++)result[windowKeys[i]]=[i/topCount,0,1/topCount,0.5];
  for(let i=0;i<bottomCount;i++)result[windowKeys[topCount+i]]=[i/bottomCount,0.5,1/bottomCount,0.5];
  return result;
 }

 // rows（上下排列）
 if(n<=3){
  for(let i=0;i<n;i++)result[windowKeys[i]]=[0,i/n,1,1/n];
  return result;
 }
 // 4 个及以上窗口：纵向优先 2 列网格（左列从上到下，右列从上到下）
 const leftCount=Math.ceil(n/2);
 const rightCount=n-leftCount;
 for(let i=0;i<leftCount;i++)result[windowKeys[i]]=[0,i/leftCount,0.5,1/leftCount];
 for(let i=0;i<rightCount;i++)result[windowKeys[leftCount+i]]=[0.5,i/rightCount,0.5,1/rightCount];
 return result;
}
