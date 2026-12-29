/** 构建时发布实际登记清单，后端只信随阅读器一起交付的元素能力。 */
import type { Plugin } from 'vite'
import { elementDefinitions } from '../src/elements/registry'

/** 不序列化React组件；前后端凭同一构建清单判断本地和静态导出能力。 */
export function elementManifest(): Plugin {
  return { name: 'report-element-manifest', generateBundle() { this.emitFile({ type: 'asset', fileName: 'element-types.json', source: JSON.stringify({ schema: 1, elements: elementDefinitions().map(({ type, local, exportKind }) => ({ type, local, exportKind })) }) }) } }
}
