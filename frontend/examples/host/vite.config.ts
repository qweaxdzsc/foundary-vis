/** 示例宿主只做代理到独立候选VIS，生产代理由宿主已有网关实现。 */
import {defineConfig} from 'vite';
export default defineConfig({server:{proxy:{'/api':{target:process.env.VIS_BACKEND_URL||'http://127.0.0.1:8092',ws:true}}}});
