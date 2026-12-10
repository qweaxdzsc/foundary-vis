/** 离线阅读器独立打包为一个脚本，禁止运行时从网络加载分块。 */
import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import { resolve } from 'node:path'
export default defineConfig({ base: './', plugins: [react()], build: { outDir: 'dist-offline', cssCodeSplit: false, rollupOptions: { input: resolve(import.meta.dirname, 'offline.html'), output: { inlineDynamicImports: true } } } })
