/** 独立站点与Studio嵌入页构建；开发时只转发隔离VIS服务的HTTP和WS。 */
import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';
export default defineConfig({plugins:[react()],base:'./',build:{outDir:'dist-site',rollupOptions:{input:{index:'index.html',frame:'frame.html'}}},server:{proxy:{'/api':{target:process.env.VIS_BACKEND_URL||'http://127.0.0.1:8092',ws:true,changeOrigin:true}}}});
