/** 独立报告入口，宿主只提供导航上下文，权限仍向服务器核验。 */
import { useEffect, useMemo, useState } from 'react'
import { createRoot } from 'react-dom/client'
import { Alert, ConfigProvider, Empty, Spin, theme } from 'antd'
import zhCN from 'antd/locale/zh_CN'
import { ReportApi } from './api/client'
import { connectHost, directContext, type ReportContext } from './host/protocol'
import { ReportCenter } from './center/ReportCenter'
import { Builder } from './builder/Builder'
import './styles.css'
import 'react-grid-layout/css/styles.css'

/** 任务切换重新装配客户端，不把上一任务的数据带进下一任务。 */
function TaskApp({ context }: { context: ReportContext }) {
  const api = useMemo(() => new ReportApi(context.projectId, context.taskId), [context.projectId, context.taskId])
  const [page, setPage] = useState<string | null>(context.reportId ?? null), [capabilities, setCapabilities] = useState<{ edit: boolean } | null>(null), [error, setError] = useState('')
  useEffect(() => { const controller = new AbortController(); void api.context(controller.signal).then(value => setCapabilities(value.capabilities), error => { if (!controller.signal.aborted) setError(error.message) }); return () => controller.abort() }, [api])
  if (error) return <Alert type="error" title={error}/>
  if (!capabilities) return <Spin fullscreen description="核验任务权限"/>
  return <>{page ? <Builder key={page} api={api} initialId={page} breadcrumb={`${context.projectName} / ${context.taskName}`} onBack={() => { setPage(null); const url = new URL(location.href); url.searchParams.delete('report'); history.replaceState(null, '', url) }} onIdentity={id => { const url = new URL(location.href); url.searchParams.set('report', id); history.replaceState(null, '', url) }}/> : <ReportCenter api={api} canEdit={capabilities.edit} onOpen={setPage}/>}</>
}

/** 宿主握手和开发URL二者都不能传递用户凭据。 */
function App() {
  const [context, setContext] = useState<ReportContext | null>(directContext)
  useEffect(() => { const link = connectHost(setContext); return () => link.dispose() }, [])
  return <ConfigProvider locale={zhCN} theme={{ algorithm: context?.theme === 'dark' ? theme.darkAlgorithm : theme.defaultAlgorithm, token: { colorPrimary: '#1677ff', borderRadius: 6, fontFamily: 'Inter, "Noto Sans SC", -apple-system, sans-serif', fontSize: 13 } }}>{context ? <TaskApp key={context.projectId + '/' + context.taskId} context={context}/> : <div className="report-waiting"><Empty description="等待Studio提供项目与任务上下文"/></div>}</ConfigProvider>
}

createRoot(document.getElementById('root')!).render(<App/>)
