/** 独立报告入口，宿主只提供导航上下文，权限仍向服务器核验。 */
import { lazy, Suspense, useEffect, useMemo, useRef, useState } from 'react'
import { createRoot } from 'react-dom/client'
import { Alert, App as AntApp, ConfigProvider, Empty, Spin } from 'antd'
import zhCN from 'antd/locale/zh_CN'
import { ReportApi } from './api/client'
import { connectHost, directContext, sendHost, type ReportContext } from './host/protocol'
import { ReportCenter } from './center/ReportCenter'

import { reefThemeConfig } from './theme/theme'
import '@fontsource-variable/inter/wght.css'
import '@fontsource-variable/noto-sans-sc/index.css'
import './styles.css'
import 'react-grid-layout/css/styles.css'

// 列表无需加载编辑器、富文本与图表依赖。后台预取失败仍可在打开时重试。
const loadBuilder = () => import('./builder/Builder')
const Builder = lazy(() => loadBuilder().then(module => ({ default: module.Builder })))

/** 任务切换重新装配客户端，不把上一任务的数据带进下一任务。 */
function TaskApp({ context }: { context: ReportContext }) {
  const api = useMemo(() => new ReportApi(context.projectId, context.taskId), [context.projectId, context.taskId])
  const [page, setPage] = useState<string | null>(context.reportId ?? null)
  const [scope, setScope] = useState<Awaited<ReturnType<ReportApi['context']>> | null>(null)
  const [error, setError] = useState('')
  const prepared = useRef(context.preparing)
  const [refresh, setRefresh] = useState(0)
  useEffect(() => {
    if (!context.preparing && prepared.current) {
      prepared.current = false
      setError('')
      setRefresh(n => n + 1)
    }
  }, [context.preparing])

  useEffect(() => {
    const controller = new AbortController()
    void api.context(controller.signal).then(
      value => { if (!controller.signal.aborted) setScope(value) },
      err => { if (!controller.signal.aborted) setError(err.message) },
    )
    return () => controller.abort()
  }, [api, refresh])

  useEffect(() => {
    if (page || !scope || context.preparing) return
    const timer = window.setTimeout(() => void loadBuilder().catch(() => {}), 500)
    return () => window.clearTimeout(timer)
  }, [page, scope, context.preparing])

  const navigationTarget = useRef(context.reportId ?? null)
  useEffect(() => {
    const target = context.reportId ?? null
    if (target !== navigationTarget.current) {
      navigationTarget.current = target
      setPage(target)
    }
  }, [context.reportId])

  /** 本地页面状态先更新，再让宿主同步可刷新地址；保存身份不重建画布。 */
  const open = (target: string | null) => {
    navigationTarget.current = target
    setPage(target)
    sendHost('report:open', { report_id: target })
    const url = new URL(location.href)
    if (target) url.searchParams.set('report', target)
    else url.searchParams.delete('report')
    history.replaceState(null, '', url)
  }

  if (error) return <div style={{ padding: 24 }}><Alert type="error" title={error} /></div>
  if (page === 'new' && !scope) return <Spin fullscreen description="核验任务权限" />
  return (
    <Suspense fallback={<Spin fullscreen />}>
      {page ? (
        <Builder
          key={page}
          api={api}
          initialId={page}
          projectName={context.projectName}
          taskName={context.taskName}
          comparisonHandoff={context.comparison}
          onDirty={dirty => sendHost('report:dirty', { dirty })}
          onBack={() => open(null)}
          onIdentity={id => {
            navigationTarget.current = id
            sendHost('report:open', { report_id: id })
            const url = new URL(location.href)
            url.searchParams.set('report', id)
            history.replaceState(null, '', url)
          }}
        />
      ) : (
        <ReportCenter
          api={api}
          scope={scope}
          preparing={context.preparing}
          projectName={context.projectName}
          taskName={context.taskName}
          onOpen={open}
        />
      )}
    </Suspense>
  )
}

/** 宿主握手和开发URL二者都不能传递用户凭据。 */
function App() {
  const [context, setContext] = useState<ReportContext | null>(directContext)
  useEffect(() => { const link = connectHost(setContext); return () => link.dispose() }, [])
  const isDark = context?.theme === 'dark'
  useEffect(() => {
    document.documentElement.dataset.theme = isDark ? 'dark' : 'light'
  }, [isDark])

  return (
    <ConfigProvider
      locale={zhCN}
      theme={reefThemeConfig(isDark)}
      modal={{ centered: true }}
      tag={{ variant: 'filled' }}
      alert={{ variant: 'filled' }}
      button={{ autoInsertSpace: false }}
    >
      <AntApp>
        {context ? (
          <TaskApp key={context.projectId + '/' + context.taskId} context={context} />
        ) : (
          <div className="report-waiting">
            <Empty description="等待Studio提供项目与任务上下文" />
          </div>
        )}
      </AntApp>
    </ConfigProvider>
  )
}

createRoot(document.getElementById('root')!).render(<App />)
