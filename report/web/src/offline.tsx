/** 无网络离线阅读入口，所有科学内容和媒体从本地冻结包读取。 */
import { useMemo } from 'react'
import { createRoot } from 'react-dom/client'
import { ConfigProvider } from 'antd'
import zhCN from 'antd/locale/zh_CN'
import type { Document } from './api/types'
import type { Snapshot } from './api/client'
import type { ReaderSource } from './reader/ElementView'
import { contents } from './reader/contents'
import { ElementView } from './reader/ElementView'
import './styles.css'

export interface OfflinePackage { name: string; document: Document; snapshots: Record<string, Snapshot>; files: Record<string, string>; studioPage?: string; publication?: { number: number; created_at: string } }
declare global { interface Window { __REPORT_PACKAGE__?: OfflinePackage; __REPORT_READY__?: boolean } }

/** 导出用同一阅读器，禁止任何在线回退以保证内容可重复。 */
function OfflineReader() {
  const data = window.__REPORT_PACKAGE__
  const source = useMemo<ReaderSource>(() => ({ load: async id => { const snapshot = data?.snapshots[id]; if (!snapshot) throw new Error('离线文件缺少快照：' + id); return snapshot }, file: (snapshot, name) => data?.files[snapshot + '/' + name] ?? '', studioPage: data?.studioPage }), [data])
  if (!data) return <p role="alert">缺少离线报告内容，文件可能已损坏。</p>
  return <ConfigProvider locale={zhCN}><main className="report-offline"><header className="report-offline-heading"><h1>{data.name}</h1>{data.publication && <p>发布版本 {data.publication.number} · {new Date(data.publication.created_at).toLocaleString()}</p>}</header><div className="report-reader-grid">{(data.document.elements ?? []).slice().sort((a, b) => a.layout!.y! - b.layout!.y! || a.layout!.x! - b.layout!.x!).map(element => <article id={element.id} key={element.id} className={'report-reader-element report-type-' + element.type} style={{ gridColumn: `${(element.layout?.x ?? 0) + 1} / span ${element.layout?.w ?? 12}`, minHeight: Math.max(36, (element.layout?.h ?? 5) * 24) }}><h3>{String(element.settings?.title ?? '')}</h3><ElementView element={element} headings={contents(data.document.elements ?? [])} source={source}/></article>)}</div></main></ConfigProvider>
}

createRoot(document.getElementById('root')!).render(<OfflineReader/>)
