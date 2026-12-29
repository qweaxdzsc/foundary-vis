/** 富文本界面挂载和只读切换不应修改报告内容或打断批量命令历史。 */
import { act } from 'react'
import { createRoot } from 'react-dom/client'
import { expect, it, vi } from 'vitest'
import { Text } from '../src/elements/text/Text'

Object.assign(globalThis, { IS_REACT_ACT_ENVIRONMENT: true })

it('mounting and toggling editability do not emit document changes', async () => {
  const target = document.createElement('div'), root = createRoot(target), changed = vi.fn()
  document.body.append(target)
  const content = { type: 'doc', content: [{ type: 'paragraph', content: [{ type: 'text', text: '已有科学结论' }] }] }
  try {
    await act(async () => { root.render(<Text content={content} editable onChange={changed}/>) })
    expect(target.textContent).toContain('已有科学结论')
    await act(async () => { root.render(<Text content={content} editable={false} onChange={changed}/>) })
    await act(async () => { root.render(<Text content={content} editable onChange={changed}/>) })
    expect(changed).not.toHaveBeenCalled()
  } finally { await act(async () => root.unmount()); target.remove() }
})
