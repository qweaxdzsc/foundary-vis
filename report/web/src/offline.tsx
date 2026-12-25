/** 无网络离线阅读入口，所有科学内容和媒体从本地冻结包读取。 */
import { useEffect, useMemo } from 'react'
import { createRoot } from 'react-dom/client'
import { ConfigProvider } from 'antd'
import zhCN from 'antd/locale/zh_CN'
import type { Document } from './api/types'
import type { Snapshot } from './api/client'
import type { ReaderSource } from './reader/ElementView'
import { contents, elementTitle } from './reader/contents'
import { elementDefinition } from './elements/registry'
import { ExpandElement } from './reader/ExpandElement'
import { ElementView } from './reader/ElementView'
import { reefThemeConfig } from './theme/theme'
import './styles.css'

export interface OfflinePackage { name: string; document: Document; snapshots: Record<string, Snapshot>; files: Record<string, string>; studioPage?: string; publication?: { number: number; created_at: string } }
declare global { interface Window { __REPORT_PACKAGE__?: OfflinePackage; __REPORT_READY__?: boolean } }


/** 导出用同一阅读器，禁止任何在线回退以保证内容可重复。 */
function OfflineReader() {
  const data = window.__REPORT_PACKAGE__
  useEffect(() => {
    document.body.classList.add('report-offline-body')
    return () => document.body.classList.remove('report-offline-body')
  }, [])
  const source = useMemo<ReaderSource>(() => ({
    load: async id => {
      const snapshot = data?.snapshots[id]
      if (!snapshot) throw new Error('离线文件缺少快照：' + id)
      return snapshot
    },
    file: (snapshot, name) => data?.files[snapshot + '/' + name] ?? '',
    studioPage: data?.studioPage,
  }), [data])

  if (!data) return <p role="alert">缺少离线报告内容，文件可能已损坏。</p>
  const ordered = (data.document.elements ?? []).slice().sort((a, b) => (a.layout?.y ?? 0) - (b.layout?.y ?? 0) || (a.layout?.x ?? 0) - (b.layout?.x ?? 0))
  const headings = contents(ordered)
  return (
    <ConfigProvider locale={zhCN} theme={reefThemeConfig(false)} tag={{ variant: 'filled' }} button={{ autoInsertSpace: false }}>
      <main className="report-offline">
        <header className="report-offline-heading">
          <h1>{data.name}</h1>
          {data.publication && <p>发布版本 {data.publication.number} · {new Date(data.publication.created_at).toLocaleString()}</p>}
        </header>
        <div className="report-reader-grid">
          {ordered.map(element => {
            const title = elementTitle(element, elementDefinition(element.type)?.name)
            return (
              <article
                id={element.id}
                key={element.id}
                className={'report-reader-element report-type-' + element.type}
                style={{ gridColumn: `${(element.layout?.x ?? 0) + 1} / span ${element.layout?.w ?? 12}`, minHeight: Math.max(36, (element.layout?.h ?? 5) * 28) }}
              >
                <ExpandElement title={title} element={element} source={source} headings={headings} />
                {title && <h4>{title}</h4>}
                <ElementView element={element} headings={headings} source={source} />
              </article>
            )
          })}
        </div>
      </main>
    </ConfigProvider>
  )
}

createRoot(document.getElementById('root')!).render(<OfflineReader />)
