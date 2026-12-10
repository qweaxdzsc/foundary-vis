/** 真实网格内容与标题拖柄；拖动期间屏蔽iframe避免指针流中断。 */
import { useEffect, useState, type DragEvent } from 'react'
import { Button, Empty } from 'antd'
import { GripHorizontal, Trash2 } from 'lucide-react'
import { GridLayout, useContainerWidth, type Layout as GridItems } from 'react-grid-layout'
import type { Element } from '../../api/types'
import { elementDefinition } from '../../elements/registry'
import { contents } from '../../reader/contents'
import { ElementView, type ReaderSource } from '../../reader/ElementView'

/** 元素内容只读快照，布局在一次拖放结束后作为一条命令提交。 */
export function Canvas({ elements, source, selected, editable, onSelect, onLayout, onRemove, onSettings, onDrop }: { elements: Element[]; source: ReaderSource; selected: string | null; editable: boolean; onSelect: (id: string) => void; onLayout: (layout: GridItems) => void; onRemove: (id: string) => void; onSettings: (id: string, value: Record<string, unknown>) => void; onDrop: (event: DragEvent, target?: string, region?: 'before' | 'after' | 'middle') => void }) {
  const { width, containerRef, mounted } = useContainerWidth(), [dragging, setDragging] = useState(false)
  const [externalDragging, setExternalDragging] = useState(false)
  useEffect(() => {
    // 外部素材的原生拖放也要穿过iframe；仅网格内部拖动的回调无法覆盖此路径。
    const start = (event: globalThis.DragEvent) => { if (event.dataTransfer?.types.includes('application/x-foundry-report')) setExternalDragging(true) }
    const finish = () => setExternalDragging(false)
    window.addEventListener('dragstart', start); window.addEventListener('dragend', finish); window.addEventListener('drop', finish)
    return () => { window.removeEventListener('dragstart', start); window.removeEventListener('dragend', finish); window.removeEventListener('drop', finish) }
  }, [])
  const layout = elements.map(item => ({ i: item.id, x: item.layout?.x ?? 0, y: item.layout?.y ?? 0, w: item.layout?.w ?? 6, h: item.layout?.h ?? 8, minW: elementDefinition(item.type)?.minW ?? 1, minH: elementDefinition(item.type)?.minH ?? 1 }))
  return <div ref={containerRef} className={'report-canvas' + (dragging || externalDragging ? ' report-dragging' : '')} onDragOver={event => { if (editable) event.preventDefault() }} onDrop={event => { if (editable) { event.preventDefault(); onDrop(event) } }}>
    {!elements.length && <Empty description="从左侧点击或拖入元素，开始整理科学报告"/>}
    {mounted && <GridLayout width={width} layout={layout} gridConfig={{ cols: 12, rowHeight: 24, margin: [12, 12], containerPadding: [0, 0] }} dragConfig={{ enabled: editable, handle: '.report-drag-handle' }} resizeConfig={{ enabled: editable }} onDragStart={() => setDragging(true)} onResizeStart={() => setDragging(true)} onDragStop={items => { setDragging(false); onLayout(items) }} onResizeStop={items => { setDragging(false); onLayout(items) }}>
      {elements.map(element => <article id={element.id} key={element.id} className={'report-element' + (selected === element.id && editable ? ' selected' : '')} onClick={() => onSelect(element.id)} onDragOver={event => { if (editable) { event.preventDefault(); event.stopPropagation() } }} onDrop={event => { if (!editable) return; event.preventDefault(); event.stopPropagation(); const rect = event.currentTarget.getBoundingClientRect(), ratio = (event.clientY - rect.top) / rect.height; onDrop(event, element.id, ratio < .3 ? 'before' : ratio > .7 ? 'after' : 'middle') }}>
        <header className="report-drag-handle">{editable && <GripHorizontal size={14}/>}<strong>{String(element.settings?.title || elementDefinition(element.type)?.name || element.type)}</strong>{editable && <Button size="small" type="text" aria-label="删除元素" icon={<Trash2 size={13}/>} onClick={event => { event.stopPropagation(); onRemove(element.id) }}/>}</header>
        <div className="report-element-body"><ElementView element={element} headings={contents(elements)} source={source} editable={editable} onSettings={value => onSettings(element.id, value)}/></div>
      </article>)}
    </GridLayout>}
  </div>
}
