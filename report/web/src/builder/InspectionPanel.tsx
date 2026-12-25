/** 全文检查使用已保存修订。在报告页内查看分段、裁剪和问题位置。 */
import { useEffect, useState } from 'react'
import { Alert, Button, Modal, Select, Space, Spin } from 'antd'
import type { ReportApi } from '../api/client'
import { identity, type Element } from '../api/types'
import { elementDefinition } from '../elements/registry'

interface Box {
  id: string
  segment: number
  width: number
  height: number
}
interface Inspection {
  revision: number
  issues_truncated?: boolean
  boxes: Box[]
  issues: { code: string; id?: string; ids?: string[] }[]
  capture: { segment: number; segments: number; element_id?: string; viewport_width: number }
  image: string
}
type Response = {
  error?: { message: string }
  result: { isError: boolean; content: { text?: string; data?: string }[] }
}
const messages: Record<string, string> = {
  overlap: '画布重叠',
  overflow: '内容可能被裁切',
  missing_snapshot: '快照不完整',
  render_pending: '组件未就绪',
  render_failed: '加载失败',
  empty_element: '无可见区域',
  invalid_chart: '图表配置错误',
  series_count: '数据系列数量不匹配',
}

/** 切换区域时取消旧请求，服务端同时校验修订，禁止错版定位。 */
export function InspectionPanel({
  api,
  id,
  revision,
  elements,
  onClose,
  onLocate,
}: {
  api: ReportApi
  id: string
  revision: number
  elements: Element[]
  onClose: () => void
  onLocate: (id: string) => void
}) {
  const [view, setView] = useState<{ segment: number; width: number; element_id?: string }>({
    segment: 1,
    width: 1200,
  })
  const [data, setData] = useState<Inspection>()
  const [error, setError] = useState('')
  const [failedId, setFailedId] = useState('')
  const [finished, setFinished] = useState<typeof view>()
  const loading = finished !== view
  const [scale, setScale] = useState(1)
  useEffect(() => {
    const controller = new AbortController()
    setFailedId('')
    setError('')
    setScale(1)
    void api
      .request<Response>(
        'reports/' + encodeURIComponent(id) + '/mcp',
        'POST',
        {
          jsonrpc: '2.0',
          id: identity(),
          method: 'tools/call',
          params: { name: 'report.inspect', arguments: { render: true, expected_revision: revision, ...view } },
        },
        controller.signal,
      )
      .then(({ error, result }) => {
        if (controller.signal.aborted) return
        if (error) throw Error(error.message)
        const model = JSON.parse(result.content[0].text ?? '{}')
        if (result.isError) {
          setFailedId(model.details?.element_id ?? '')
          throw Error(model.message)
        }
        const image = result.content.find((item) => item.data)?.data
        if (!image || !model.capture || model.revision !== revision)
          throw Error('未取得当前修订的检查图，请重新载入报告')
        setData({ ...model, image })
      })
      .catch((err) => {
        if (!controller.signal.aborted) setError(err.message)
      })
      .finally(() => {
        if (!controller.signal.aborted) setFinished(view)
      })
    return () => controller.abort()
  }, [api, id, revision, view])
  const labels = new Map(
    elements.map((el, i) => [
      el.id,
      i + 1 + '. ' + String(el.settings?.title || elementDefinition(el.type)?.name || el.type),
    ]),
  )
  const issues = new Map<string, string[]>()
  for (const issue of data?.issues ?? [])
    for (const key of issue.ids ?? (issue.id ? [issue.id] : [])) {
      issues.set(key, [...(issues.get(key) ?? []), messages[issue.code] ?? issue.code])
    }
  const segment = view.segment
  const chosen = view.element_id
  return (
    <Modal open title={`报告检查 · 修订 ` + revision} width={1060} onCancel={onClose} footer={null}>
      <div className="review-controls">
        <Space wrap>
          <Select
            aria-label="检查宽度"
            value={view.width}
            disabled={loading}
            onChange={(width) => setView({ ...view, width, segment: 1 })}
            options={[
              { label: '桌面 · 1200 px', value: 1200 },
              { label: '窄屏 · 768 px', value: 768 },
            ]}
          />
          <Button
            disabled={loading || !chosen}
            onClick={() =>
              setView({ width: view.width, segment: data?.boxes.find((b) => b.id === chosen)?.segment ?? 1 })
            }
          >
            返回全篇
          </Button>
          <Button disabled={loading || segment <= 1} onClick={() => setView({ ...view, segment: segment - 1 })}>
            上一段
          </Button>
          <span>
            {segment} / {data?.capture.segments ?? '–'}
          </span>
          <Button
            disabled={loading || !data || segment >= data.capture.segments}
            onClick={() => setView({ ...view, segment: segment + 1 })}
          >
            下一段
          </Button>
          <Button disabled={loading || scale <= 1} onClick={() => setScale(scale - 0.5)}>
            缩小
          </Button>
          <Button disabled={loading || scale >= 3} onClick={() => setScale(scale + 0.5)}>
            放大
          </Button>
          <Button disabled={loading} onClick={() => setView({ ...view })}>
            重新检查
          </Button>
        </Space>
      </div>
      {!loading && error && (
        <Alert
          type="error"
          title={error}
          action={failedId && <Button onClick={() => onLocate(failedId)}>定位到画布</Button>}
        />
      )}
      <div className="review-body" aria-busy={loading}>
        <div className="review-preview" key={view.width + ':' + chosen + ':' + segment}>
          {loading ? (
            <Spin size="large" />
          ) : (
            data &&
            !error && (
              <img
                alt={chosen ? '元素局部预览' : '报告分段预览'}
                style={{ width: scale * 100 + '%' }}
                src={'data:image/jpeg;base64,' + data.image}
              />
            )
          )}
        </div>
        <div className="review-items">
          <strong>
            {!loading && data && !error
              ? `全篇 ` + data.boxes.length + ` 个元素 · ` + issues.size + ` 项需核对`
              : error
                ? '检查未完成'
                : '正在核对保存版本'}
          </strong>
          {data?.issues_truncated && <p>结构问题超过 100 条，请先处理当前问题再复检。</p>}
          {!error &&
            data?.boxes
              .slice()
              .sort((a, b) => Number(issues.has(b.id)) - Number(issues.has(a.id)))
              .map((box) => (
                <div key={box.id} className={chosen === box.id ? 'review-selected' : ''}>
                  <button
                    className="review-name"
                    disabled={loading}
                    onClick={() => setView({ ...view, element_id: box.id, segment: 1 })}
                  >
                    {labels.get(box.id)}
                  </button>
                  {issues.has(box.id) && <div className="review-warning">{issues.get(box.id)!.join(' · ')}</div>}
                  <div>
                    第 {box.segment} 段 · {box.width} × {box.height}
                    <Button type="link" disabled={loading} size="small" onClick={() => onLocate(box.id)}>
                      定位到画布
                    </Button>
                  </div>
                </div>
              ))}
        </div>
      </div>
      <small>已保存报告的离线阅读效果。全篇检查组件状态和布局，分段按 900 像素显示，与打印分页不同。</small>
    </Modal>
  )
}
