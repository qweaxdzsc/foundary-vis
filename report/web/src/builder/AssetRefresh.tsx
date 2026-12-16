/** 素材与画布公用独立的刷新按钮，避免把点击解释为拖入或选择操作。 */
import { Button, Tooltip } from 'antd'
import { RefreshCw } from 'lucide-react'

/** 刷新期间保留原内容，按钮显示进度并阻止重复提交。 */
export function AssetRefresh({ label, tile, loading, disabled, onClick }: {
  label: string; tile?: boolean; loading: boolean; disabled?: string; onClick: () => void
}) {
  const action = tile ? '刷新左侧素材' : '刷新画布数据'
  return (
    <Tooltip title={disabled || (tile ? '刷新此素材，不改动画布' : '刷新此元素的数据')}>
      <Button type="text" size="small" className="asset-refresh" icon={<RefreshCw size={14} />}
        aria-label={action + ' ' + label} aria-busy={loading} loading={loading} disabled={!!disabled || loading}
        onMouseDown={event => event.stopPropagation()} onClick={event => { event.stopPropagation(); onClick() }} />
    </Tooltip>
  )
}
