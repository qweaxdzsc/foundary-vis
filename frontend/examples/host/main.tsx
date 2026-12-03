/** 打包产物宿主入口；由运行者显式指定VIS base/context。 */
import {createRoot} from 'react-dom/client';
import {App} from './App';
const params=new URLSearchParams(location.search);const context=params.get('context');if(!context)throw new Error('宿主示例要求明确context查询参数');
createRoot(document.getElementById('root')!).render(<App baseUrl={params.get('base')||''} contextId={context} borrowedSessionId={params.get('borrowed_session')||undefined}/>);
