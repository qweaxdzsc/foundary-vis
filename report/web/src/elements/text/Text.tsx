/** 基于Tiptap免费扩展编辑正文，同一组件负责只读显示。 */
import { useEffect } from 'react'
import { EditorContent, useEditor } from '@tiptap/react'
import StarterKit from '@tiptap/starter-kit'
import { Button, Space } from 'antd'

/** 富文本只允许扩展声明的节点和标记，不直接插入原始HTML。 */
export function Text({ content, editable, onChange }: { content: unknown; editable: boolean; onChange?: (content: unknown) => void }) {
  const editor = useEditor({
    extensions: [StarterKit], editable,
    content: typeof content === 'object' && content !== null ? content as Record<string, unknown> : '<p></p>',
    onUpdate: ({ editor }) => onChange?.(editor.getJSON()),
  })
  // Tiptap默认在切换可编辑性时发送update；这里只更新界面，不能新增撤销或触发自动保存。
  useEffect(() => { editor?.setEditable(editable, false) }, [editor, editable])
  useEffect(() => { if (editor && JSON.stringify(editor.getJSON()) !== JSON.stringify(content) && content && typeof content === 'object') editor.commands.setContent(content as Record<string, unknown>, { emitUpdate: false }) }, [editor, content])
  return <div className="report-rich-text">{editable && <Space className="report-text-tools" size={2}><Button type="text" size="small" onClick={() => editor?.chain().focus().toggleBold().run()}><b>B</b></Button><Button type="text" size="small" onClick={() => editor?.chain().focus().toggleItalic().run()}><i>I</i></Button><Button type="text" size="small" onClick={() => editor?.chain().focus().toggleHeading({ level: 2 }).run()}>标题</Button><Button type="text" size="small" onClick={() => editor?.chain().focus().toggleBulletList().run()}>列表</Button></Space>}<EditorContent editor={editor}/></div>
}
