/** 独立站点使用公开包工作台；宿主只传连接上下文。 */
import {createRoot} from 'react-dom/client';
import {createVisClient} from './api/client';
import {visBaseUrl} from './api/baseUrl';
import {Launcher} from './workbench/Launcher';
import {prepareBrowserCrypto} from './browserCrypto';
import './style.css';
import './standalone.css';
prepareBrowserCrypto();
const params=new URLSearchParams(location.search);
const client=createVisClient({baseUrl:params.get('base')||import.meta.env.VITE_VIS_BASE_URL||visBaseUrl(location.href),contextId:params.get('context')||undefined});
createRoot(document.getElementById('root')!).render(<Launcher client={client}/>);
