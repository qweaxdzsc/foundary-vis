/** 库构建排除宿主共享依赖，不产生第二份React。 */
import {defineConfig} from 'vite';
import react from '@vitejs/plugin-react';
import dts from 'vite-plugin-dts';
export default defineConfig({plugins:[react(),dts({include:['src'],insertTypesEntry:true})],build:{outDir:'dist',lib:{entry:'src/index.ts',formats:['es'],fileName:'vis',cssFileName:'style'},rollupOptions:{external:['react','react-dom','react/jsx-runtime','antd','lucide-react']}}});
