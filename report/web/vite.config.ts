/** 报告的独立多入口构建，资源地址兼容Studio代理前缀。 */
import { defineConfig } from 'vitest/config'
import react from '@vitejs/plugin-react'
import { resolve } from 'node:path'
import { elementManifest } from './plugins/elementManifest'

export default defineConfig({
  base: './', plugins: [react(), elementManifest()],
  build: {
    outDir: 'dist',
    rollupOptions: { input: { frame: resolve(import.meta.dirname, 'frame.html'), offline: resolve(import.meta.dirname, 'offline.html') } },
  },
  test: { environment: 'jsdom', include: ['tests/**/*.test.{ts,tsx}'] },
})
