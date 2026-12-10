/** 从后端OpenAPI生成前端类型；检查模式不写入源码。 */
import openapiTS, { astToString } from 'openapi-typescript'
import { readFile, writeFile, mkdir } from 'node:fs/promises'
import { resolve } from 'node:path'

const reportRoot = resolve(import.meta.dirname, '../..')
const input = JSON.parse(await readFile(resolve(reportRoot, 'contracts/openapi.json'), 'utf8'))
const content = '/** 后端契约生成文件，请勿手工编辑。 */\n' + astToString(await openapiTS(input))
const output = resolve(reportRoot, 'web/src/api/generated.ts')
if (process.argv.includes('--check')) {
  if (await readFile(output, 'utf8').catch(() => '') !== content) {
    throw new Error('报告前端契约需重新生成')
  }
} else {
  await mkdir(resolve(reportRoot, 'web/src/api'), { recursive: true })
  await writeFile(output, content)
}
