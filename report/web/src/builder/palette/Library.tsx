/** 搭建页左侧栏：上部已加载作业单选列表（262px），下部四类元素面板与已导入磁贴。 */
import { useEffect, useRef, useState, type DragEvent, type KeyboardEvent } from 'react'
import { Button, Dropdown, Input, Segmented, Tooltip } from 'antd'
import {
  Box, ChevronRight, CircleX, Ellipsis, FolderInput, Image as ImageIcon, Import,
  LoaderCircle, Pencil, Search, Trash2,
} from 'lucide-react'
import type { Catalog, ReportApi } from '../../api/client'
import type { Job, SourceRef, Tile } from '../../api/types'
import { elementDefinitions, type ElementDefinition } from '../../elements/registry'
import type { ReactNode } from 'react'
import { elementIcon } from '../../elements/icons'
import { sourceIdentity } from '../state/science'
import { assetGroup, hasThumbnail } from '../state/refresh'
import { AssetRefresh } from '../AssetRefresh'
import { formatShortTime, normalizeJobStatus, shortVersion } from '../../theme/theme'
import { wildcardMatch, type BrowserDomain } from '../browser/MaterialBrowser'

/** 成品磁贴按导出身份匹配；旧磁贴兼容同修订、同格式的已有输出。 */
function matchesCatalogSource(itemSource: SourceRef, tileSource: SourceRef): boolean {
  if (tileSource.kind === 'visualization') {
    // 老报告的 data:序号 和新目录的 data:序号:摘要 在同一修订内指向相同文件。
    if (tileSource.visualization_id === 'workspace' && /^data:\d+$/.test(tileSource.key ?? '') &&
      itemSource.key?.startsWith(tileSource.key + ':')) {
      return itemSource.kind === 'visualization' && itemSource.visualization_id === 'workspace' && itemSource.revision === tileSource.revision
    }
    return (
      itemSource.kind === 'visualization' &&
      itemSource.visualization_id === tileSource.visualization_id &&
      itemSource.revision === tileSource.revision &&
      (itemSource.key ?? 'png') === (tileSource.key ?? 'png') &&
      (!tileSource.export_id || tileSource.export_id === itemSource.export_id)
    )
  }
  return sourceIdentity(itemSource, false) === sourceIdentity(tileSource, false)
}

/** 左侧磁贴图片预览（按当前作业与逻辑来源惰性获取缩略图）。 */
function TileThumb({ api, job, tile, catalogs }: { api: ReportApi; job?: Job; tile: Tile; catalogs: Record<string, Catalog> }) {
  const [src, setSrc] = useState('')
  const groupKey = assetGroup(tile.source) ?? 'artifacts'
  const matched = catalogs[groupKey]?.items.find(item => matchesCatalogSource(item.source, tile.source))

  const thumbnail = matched?.source.step == tile.source.step ? matched?.thumbnail : undefined
  useEffect(() => {
    if (thumbnail) {
      setSrc(thumbnail)
      return
    }
    if (!matched || !job || !hasThumbnail(tile.source, tile.type, matched?.format)) {
      setSrc('')
      return
    }
    const controller = new AbortController()
    void api.preview(job, tile.source, controller.signal).then(
      val => {
        if (!controller.signal.aborted) setSrc((val as { thumbnail?: string }).thumbnail ?? '')
      },
      () => {},
    )
    return () => controller.abort()
  }, [api, job?.key, tile, thumbnail, matched?.id, matched?.format])

  if (src) return <img src={src} alt="" draggable={false} />
  return (
    <div className="pic-fallback">
      {tile.type === 'scene3d' || tile.type === 'visualization' ? <Box size={20} strokeWidth={1.5} /> : <ImageIcon size={20} strokeWidth={1.5} />}
    </div>
  )
}

export function Library({
  api,
  jobs,
  current,
  editable,
  scope,
  setScope,
  tiles,
  catalogs,
  onSelectJob,
  onOpenLoader,
  onDropJob,
  onRenameJob,
  onBrowse,
  onAddElement,
  onAddTile,
  onDropTile,
  onRefreshTile,
  refreshingTiles,
  onStartDrag,
  onEndDrag,
  analysis,
}: {
  analysis: (search:string)=>ReactNode
  api: ReportApi
  jobs: Job[]
  current?: Job
  editable: boolean
  scope: 'job' | 'compare' | 'analysis' | 'common'
  setScope: (scope: 'job' | 'compare' | 'analysis' | 'common') => void
  tiles: Tile[]
  catalogs: Record<string, Catalog>
  onSelectJob: (key: string) => void
  onOpenLoader: () => void
  onDropJob: (key: string) => void
  onRenameJob: (job: Job) => void
  onBrowse: (domain: BrowserDomain) => void
  onAddElement: (type: string) => void
  onAddTile: (tile: Tile) => void
  onDropTile: (tileId: string) => void
  onRefreshTile: (tile: Tile) => void
  refreshingTiles: ReadonlySet<string>
  onStartDrag: (payload: { type?: string; tile?: Tile }, event: DragEvent) => void
  onEndDrag: () => void
}) {
  const [search, setSearch] = useState('')
  const [shut, setShut] = useState<string[]>([])
  const jobListRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    jobListRef.current?.querySelector('[aria-checked="true"]')?.scrollIntoView({ block: 'nearest' })
  }, [current?.key])

  const handleJobKey = (event: KeyboardEvent<HTMLDivElement>) => {
    const delta = event.key === 'ArrowDown' ? 1 : event.key === 'ArrowUp' ? -1 : 0
    if (!delta || !jobs.length) return
    event.preventDefault()
    const idx = jobs.findIndex(j => j.key === current?.key)
    const next = jobs[Math.max(0, Math.min(jobs.length - 1, idx + delta))]
    if (next) {
      onSelectJob(next.key)
      ;(jobListRef.current?.querySelector(`[data-job="${next.key}"]`) as HTMLElement | null)?.focus()
    }
  }

  const flipGroup = (group: string) => {
    setShut(prev => (prev.includes(group) ? prev.filter(g => g !== group) : [...prev, group]))
  }

  const staticDefs = elementDefinitions().filter(
    def =>
      def.type !== 'echarts' && def.scope === scope &&
      (def.scope !== 'job' || def.source === 'overview') &&
      (!search.trim() || wildcardMatch(search, def.name)),
  )

  const groups = [...new Set(staticDefs.map(def => def.group))]

  const blockedReason = (def: ElementDefinition): string => {
    if (!editable) return '当前报告为只读'
    if (def.scope === 'common') return ''
    if (def.scope === 'compare') return jobs.length < def.jobMin ? `请先加载至少 ${def.jobMin} 个作业` : ''
    return !current ? '请先加载作业' : ''
  }

  const tileDomain = (tile: Tile): BrowserDomain =>
    tile.source.kind === 'metric' || tile.source.kind === 'monitor-image' ? 'mon' : 'vis'

  const tileBlockedReason = (tile: Tile): string => {
    if (!editable) return '当前报告为只读'
    if (!current) return '请先加载作业'
    if (tile.jobs?.length && !tile.jobs.includes(current.key)) return '这个作业没有此素材'
    const sources = tile.sources?.length ? tile.sources : [tile.source]
    const group = assetGroup(tile.source) ?? 'artifacts'
    const cat = catalogs[group]
    if (!cat) return '' // 目录尚在加载时保持乐观可用或等待，避免闪烁置灰
    if (cat.state === 'unavailable' || cat.state === 'disabled') return cat.reason || '此来源暂不可用'
    const ok = sources.every(src => cat.items.some(item => matchesCatalogSource(item.source, src)))
    return ok ? '' : '这个作业没有此素材'
  }

  const renderGroupHead = (group: string, extra?: React.ReactNode) => (
    <div className="ghw">
      <button type="button" className="gh" aria-expanded={!shut.includes(group)} onClick={() => flipGroup(group)}>
        <ChevronRight size={14} />
        {group}
      </button>
      {extra}
    </div>
  )

  const monTiles = tiles
    .filter(t => tileDomain(t) === 'mon' && (!search.trim() || wildcardMatch(search, t.label || '')))
    .sort((a, b) => Number(b.type === 'metric-curve') - Number(a.type === 'metric-curve'))
  const visTiles = tiles.filter(t => tileDomain(t) === 'vis' && (!search.trim() || wildcardMatch(search, t.label || '')))

  const renderTile = (tile: Tile) => {
    const why = tileBlockedReason(tile)
    const Icon = elementIcon(tile.type)
    const isPic = tile.type === 'image' || tile.type === 'visualization' || tile.type === 'scene3d'
    const label = tile.label || tile.type
    const refreshDisabled = !current ? '请先加载作业' : tile.jobs?.length && !tile.jobs.includes(current.key)
      ? '请切换到此素材所属作业' : undefined
    const metric = tile.source.kind === 'metric' && catalogs.metrics?.items.find(item => matchesCatalogSource(item.source, tile.source))
    const detail = metric && metric.last_value != null ? label + ' · ' + metric.last_value + (metric.unit || '')
      : tile.source.revision ? label + ' · 修订 ' + tile.source.revision : label
    return (
      <div className={'asset-tile' + (isPic ? ' picture' : '')} key={tile.id}>
        <Dropdown trigger={['contextMenu']} disabled={!editable}
          menu={{ items: [{ key: 'remove', label: '从左侧移除', icon: <Trash2 size={14} /> }], onClick: () => onDropTile(tile.id) }}>
          <Tooltip title={why || detail} placement="right">
            <button type="button" data-tile={tile.id} className={`asset${isPic ? ' pic' : ' wide'}`}
              aria-disabled={Boolean(why) || undefined} draggable={!why}
              onClick={() => !why && onAddTile(tile)}
              onDragStart={event => !why && onStartDrag({ tile }, event)} onDragEnd={onEndDrag}>
              {isPic ? <TileThumb key={current?.key} api={api} job={current} tile={tile} catalogs={catalogs} /> : <Icon size={17} strokeWidth={1.75} />}
              <span>{label}</span>
            </button>
          </Tooltip>
        </Dropdown>
        {editable && <>
          <AssetRefresh tile label={label} loading={refreshingTiles.has(tile.id)} disabled={refreshDisabled}
            onClick={() => onRefreshTile(tile)} />
          <button type="button" className="tile-remove" aria-label={'移除 ' + label} title="从左侧移除"
            onClick={() => onDropTile(tile.id)}>×</button>
        </>}
      </div>
    )
  }

  return (
    <aside className="lib" aria-label="内容">
      <section className="jobs" aria-label="作业">
        <h3>
          作业<em>{jobs.length || ''}</em>
          <Button size="small" disabled={!editable} icon={<FolderInput size={14} />} onClick={onOpenLoader}>
            加载作业
          </Button>
        </h3>
        {jobs.length ? (
          <div className="joblist" role="radiogroup" aria-label="当前作业" ref={jobListRef} onKeyDown={handleJobKey}>
            {jobs.map(job => {
              const active = job.key === current?.key
              const st = normalizeJobStatus(job.status)
              return (
                <div
                  key={job.key}
                  role="radio"
                  aria-checked={active}
                  tabIndex={active ? 0 : -1}
                  data-job={job.key}
                  className="jobrow"
                  title={job.run_id || job.version_id}
                  onClick={() => onSelectJob(job.key)}
                >
                  <i className="dot" style={{ background: job.color || '#2a78d6' }} />
                  <b>{shortVersion(job)}</b>
                  <span className={job.display_name ? '' : 'rid'}>{job.display_name || job.run_id}</span>
                  {st.kind === 'fail' ? (
                    <CircleX size={14} className="bad" aria-label="失败" />
                  ) : st.kind === 'run' ? (
                    <LoaderCircle size={14} className="run" aria-label="运行中" />
                  ) : null}
                  <time>{formatShortTime(job.created_at)}</time>
                  {editable && (
                    <Dropdown
                      trigger={['click']}
                      menu={{
                        items: [
                          { key: 'rename', label: '设置显示名', icon: <Pencil size={14} /> },
                          { key: 'remove', label: '从列表移除', icon: <Trash2 size={14} /> },
                        ],
                        onClick: ({ key, domEvent }) => {
                          domEvent.stopPropagation()
                          if (key === 'remove') onDropJob(job.key)
                          else onRenameJob(job)
                        },
                      }}
                    >
                      <Button
                        type="text"
                        size="small"
                        aria-label={`${job.display_name || job.run_id} 更多操作`}
                        icon={<Ellipsis size={15} />}
                        onClick={event => event.stopPropagation()}
                      />
                    </Dropdown>
                  )}
                </div>
              )
            })}
          </div>
        ) : (
          <button type="button" className="poolempty" disabled={!editable} onClick={onOpenLoader}>
            还没有作业，点击加载
          </button>
        )}
      </section>

      <section className="els">
        <Segmented<'job' | 'compare' | 'analysis' | 'common'>
          block
          aria-label="元素类别"
          value={scope}
          onChange={setScope}
          options={[
            { value: 'job', label: '单个作业' },
            { value: 'compare', label: '多作业对比' },
            { value: 'analysis', label: '数据分析' },
            { value: 'common', label: '文字与版面' },
          ]}
        />
        <Input
          allowClear
          prefix={<Search size={14} />}
          placeholder="搜索元素"
          aria-label="搜索元素"
          value={search}
          onChange={event => setSearch(event.target.value)}
        />
        <div className="groups">
          {scope === 'analysis' && analysis(search)}
          {groups.map(group => (
            <section key={group}>
              {renderGroupHead(group)}
              {!shut.includes(group) && (
                <div className="tiles">
                  {staticDefs
                    .filter(def => def.group === group)
                    .map(def => {
                      const why = blockedReason(def)
                      const Icon = elementIcon(def.type)
                      return (
                        <Tooltip key={def.type} title={why} placement="right">
                          <button
                            type="button"
                            data-asset={def.type}
                            className="asset"
                            aria-disabled={Boolean(why) || undefined}
                            draggable={!why}
                            onClick={() => !why && onAddElement(def.type)}
                            onDragStart={event => !why && onStartDrag({ type: def.type }, event)}
                            onDragEnd={onEndDrag}
                          >
                            <Icon size={17} strokeWidth={1.75} />
                            <span>{def.name}</span>
                          </button>
                        </Tooltip>
                      )
                    })}
                </div>
              )}
            </section>
          ))}

          {scope === 'job' && (
            <>
              <section key="mon">
                {renderGroupHead(
                  '过程监控',
                  <Button
                    type="text"
                    size="small"
                    disabled={!current || !editable}
                    icon={<Import size={14} />}
                    aria-label="导入过程监控"
                    onClick={() => onBrowse('mon')}
                  >
                    导入
                  </Button>,
                )}
                {!shut.includes('过程监控') &&
                  (monTiles.length ? (
                    <div className="tiles">{monTiles.map(renderTile)}</div>
                  ) : !search.trim() ? (
                    <button type="button" className="poolempty" disabled={!current || !editable} onClick={() => onBrowse('mon')}>
                      {current ? '从 MLflow 选择指标和图像' : '请先加载作业'}
                    </button>
                  ) : null)}
              </section>

              <section key="vis">
                {renderGroupHead(
                  '可视化资产',
                  <Button
                    type="text"
                    size="small"
                    disabled={!current || !editable}
                    icon={<Import size={14} />}
                    aria-label="导入可视化资产"
                    onClick={() => onBrowse('vis')}
                  >
                    导入
                  </Button>,
                )}
                {!shut.includes('可视化资产') &&
                  (visTiles.length ? (
                    <div className="tiles">{visTiles.map(renderTile)}</div>
                  ) : !search.trim() ? (
                    <button type="button" className="poolempty" disabled={!current || !editable} onClick={() => onBrowse('vis')}>
                      {current ? '从工作区和作业产物中选择' : '请先加载作业'}
                    </button>
                  ) : null)}
              </section>
            </>
          )}
        </div>
      </section>
    </aside>
  )
}
