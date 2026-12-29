/** 从生成契约派生前端呈现类型，不复制后端业务模型。 */
import type { components } from './generated'

export type Job = components['schemas']['Job']
export type SourceRef = components['schemas']['SourceRef']
export type Tile = components['schemas']['Tile']
export type Element = components['schemas']['Element']
export type Document = components['schemas']['Document']
export type ReportRecord = components['schemas']['ReportRecord']
export type ReportPage = components['schemas']['ReportPage']
export type Layout = components['schemas']['Layout']

/** 将后端可省略的默认字段标准化，便于不可变编辑。 */
export function normalizeDocument(value: Document): Required<Document> {
  return { schema: 1, jobs: value.jobs ?? [], current_job: value.current_job ?? null, tiles: value.tiles ?? [], elements: value.elements ?? [] }
}

/** 新建报告只在内存里有初始文档，首次修改后才创建服务器记录。 */
export function emptyDocument(): Required<Document> { return normalizeDocument({ schema: 1 }) }

/** 浏览器产生请求和元素身份，不包含用户或来源路径。 */
export function identity(prefix = 'req'): string { return `${prefix}_${Array.from(crypto.getRandomValues(new Uint8Array(16)), byte => byte.toString(16).padStart(2, '0')).join('')}` }
