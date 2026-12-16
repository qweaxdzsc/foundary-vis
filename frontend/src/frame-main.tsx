/** 嵌入页入口：只放工作台与宿主消息通道，不显示独立启动页。 */
import {createRoot} from 'react-dom/client';
import {visBaseUrl} from './api/baseUrl';
import {prepareBrowserCrypto} from './browserCrypto';
import {FrameApp} from './frame/FrameApp';
import './style.css';
import './frame.css';
// 嵌入页与宿主握手时并行下载渲染器，实际建连仍须经过服务端授权。
void import('./render/RenderViewport').catch(()=>{});
prepareBrowserCrypto();
createRoot(document.getElementById('root')!).render(<FrameApp baseUrl={visBaseUrl(location.href)} assetsUrl={new URL('vendor/jupyterlab/',location.href).href}/>);
