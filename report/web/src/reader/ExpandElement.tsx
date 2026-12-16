/** 画布、预览和离线阅读共用放大镜，弹窗使用原来的快照与阅读组件。 */
import { useState, type ComponentProps } from 'react'
import { Button, Modal, Space } from 'antd'
import { Maximize2, Minus, Plus } from 'lucide-react'
import { ElementView } from './ElementView'
import { elementDefinition } from '../elements/registry'

/** 独立阅读视口的缩放不会写回网格宽高或改变工作流。 */
export function ExpandElement({ title, ...props }: ComponentProps<typeof ElementView> & { title: string }) {
  const [open, setOpen] = useState(false)
  const [percent, setPercent] = useState(100)
  const label = title || elementDefinition(props.element.type)?.name || '元素'
  return <>
    <Button className="report-expand" type="text" size="small" aria-label={'放大查看 ' + label}
      icon={<Maximize2 size={15} />} onClick={() => { setPercent(100); setOpen(true) }} />
    <Modal open={open} destroyOnHidden centered width="94vw" className="report-focus"
      onCancel={() => setOpen(false)} footer={null} mask={{ closable: false }}
      title={<div className="report-focus-tools"><span>{label}</span><Space.Compact>
        <Button aria-label="缩小" disabled={percent <= 50} onClick={() => setPercent(percent - 25)} icon={<Minus size={16} />} />
        <Button aria-label="还原比例" onClick={() => setPercent(100)}>{percent}%</Button>
        <Button aria-label="放大" disabled={percent >= 300} onClick={() => setPercent(percent + 25)} icon={<Plus size={16} />} />
      </Space.Compact></div>}>
      <div className="report-focus-scroll">
        <div style={{ zoom: percent / 100, width: `${percent}%`, height: `${percent}%` }} className="report-focus-body">
          <ElementView {...props} />
        </div>
      </div>
    </Modal>
  </>
}
