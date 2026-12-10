/** 扩展示例：复制进src/elements并登记后，编辑、阅读及离线导出使用同一组件。 */
import { Select } from 'antd'
import type { ElementDefinition, ExtensionSettingsProps, ExtensionViewProps } from './registry'
import { Text } from './text/Text'

/** 扩展只消费自己的设置，不在显示函数读取任务资产或网络。 */
function NoteView({ element, editable, onSettings }: ExtensionViewProps) {
  const settings = element.settings ?? {}
  return <aside style={{ padding: 12, borderLeft: `3px solid ${settings.tone === 'warning' ? '#d89614' : '#1677ff'}` }}><Text content={settings.content} editable={editable} onChange={content => onSettings?.({ ...settings, content })}/></aside>
}
/** 扩展设置通过统一编辑命令进入撤销和自动保存。 */
function NoteSettings({ element, onChange }: ExtensionSettingsProps) {
  const settings = element.settings ?? {}
  return <label>提示样式<Select aria-label="提示样式" value={String(settings.tone ?? 'info')} options={[{ value: 'info', label: '说明' }, { value: 'warning', label: '注意' }]} onChange={tone => onChange({ ...settings, tone })}/></label>
}
export const noteDefinition: ElementDefinition = { type: 'note', name: '实验备注', scope: 'common', group: '文字与版面', w: 12, h: 5, minW: 3, minH: 3, jobMin: 0, jobMax: 0, local: true, exportKind: 'text', initialSettings: { tone: 'info', content: { type: 'doc', content: [{ type: 'paragraph', content: [{ type: 'text', text: '填写实验备注' }] }] } }, View: NoteView, Settings: NoteSettings }
