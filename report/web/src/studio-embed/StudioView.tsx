/** 同源Studio只读展示桥；报告不复制工作流或差异计算代码。 */
import { identity } from '../api/types'
import { useEffect, useRef, useState } from 'react'
import { Alert } from 'antd'

/** 固定输入和协议版本，等待真实渲染回执后才视为就绪。 */
export function StudioView({ view, data, offlinePage }: { view: string; data: unknown; offlinePage?: string }) {
  const frame = useRef<HTMLIFrameElement>(null), [failure, setFailure] = useState(''), [height, setHeight] = useState(240)
  useEffect(() => {
    const element = frame.current!, requestId = identity('message'), origin = location.origin
    let complete = false
    setFailure(''); delete element.dataset.rendered
    /** 只接受当前展示窗口的回执，第三方窗口不能伪造ready。 */
    const listener = (event: MessageEvent) => {
      if (event.source !== element.contentWindow || event.origin !== origin && !offlinePage || event.data?.protocol !== 1) return
      if (event.data.type === 'studio-viewer:ready') element.contentWindow?.postMessage({ protocol: 1, type: 'studio-viewer:render', request_id: requestId, view, data, locale: document.documentElement.lang.startsWith('zh') ? 'zh' : 'en', theme: document.documentElement.dataset.theme === 'dark' ? 'dark' : 'light' }, offlinePage ? '*' : origin)
      if (event.data.request_id !== requestId) return
      if (event.data.type === 'studio-viewer:rendered') { complete = true; setFailure(''); element.dataset.rendered = 'true'; if (view !== 'workflow' && Number.isFinite(event.data.height)) setHeight(Math.max(240, Math.min(100000, event.data.height))) }
      if (event.data.type === 'studio-viewer:error') { complete = true; setFailure('工作流展示失败，请重试或联系管理员') }
    }
    window.addEventListener('message', listener)
    if (offlinePage) element.srcdoc = offlinePage
    else {
      // Studio 的在线入口使用同源带哈希模块，多个视图共用静态资源。独立部署仍走原入口。
      const url = new URL('./api/studio-viewer.html', location.href)
      if (window.parent !== window && location.pathname.startsWith('/vis-backend/')) url.searchParams.set('online', '1')
      element.src = url.href
    }
    const timer = window.setTimeout(() => { if (!complete) setFailure('工作流展示服务暂不可用，固化数据仍然保留') }, 15000)
    return () => { window.removeEventListener('message', listener); window.clearTimeout(timer) }
  }, [view, data, offlinePage])
  // 画布跟随用户调整后的版块大小。表格仍按阅读器回传的内容高度展开。
  const canvas = view === 'workflow'
  return <div className="report-studio-view" data-workflow={canvas || undefined}>{failure && <Alert type="warning" title={failure}/>}<iframe title={view === 'workflow' ? '工作流画布' : '参数与差异'} ref={frame} sandbox={offlinePage ? 'allow-scripts' : 'allow-scripts allow-same-origin'} style={canvas ? undefined : { height }}/></div>
}
