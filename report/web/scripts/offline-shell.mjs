/** 将离线构建资源内嵌成受发布包管理的单文件shell，不含任何用户数据。 */
import { readFile, writeFile, mkdir } from 'node:fs/promises'
import { resolve } from 'node:path'
const root = resolve(import.meta.dirname, '..')
let html = await readFile(resolve(root, 'dist-offline/offline.html'), 'utf8')
const links = [...html.matchAll(/<link[^>]+href="([^"]+)"[^>]*>/g)]
for (const match of links) {
  if (!match[0].includes('stylesheet')) throw new Error('离线页面存在未内嵌资源：' + match[1])
  const css = await readFile(resolve(root, 'dist-offline', match[1]), 'utf8')
  html = html.replace(match[0], () => '<style>' + css.replaceAll('</style', '<\\/style') + '</style>')
}
for (const match of [...html.matchAll(/<script[^>]+src="([^"]+)"[^>]*><\/script>/g)]) {
  const js = await readFile(resolve(root, 'dist-offline', match[1]), 'utf8')
  if (/\b(?:import|export)\s+[^;]*?from\s*["']\.\//.test(js)) throw new Error('离线脚本还有外部模块依赖')
  html = html.replace(match[0], () => '<script type="module">' + js.replaceAll('</script', '<\\/script') + '</script>')
}
if (/\b(?:src|href)="(?:\.\/assets|https?:)/.test(html)) throw new Error('离线shell尚有网络资源')
await mkdir(resolve(root, 'dist'), { recursive: true })
await writeFile(resolve(root, 'dist/offline-shell.html'), html)
