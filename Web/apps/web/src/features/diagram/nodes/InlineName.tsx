import { renameNode } from '@uml/diagram-core'
import { useRef, useState } from 'react'
import { messages } from '@/messages'
import { cn } from '@/shared/lib/utils'
import { runAction } from '../actions'
import { useDiagramContext } from '../canvas/diagram-context'
import { useEditorStore } from '../editor-store'
import { isBlank, namingHint, type NameRole } from '../naming-hints'

export type InlineNameProps = { nodeKey: string; value: string; role: NameRole; className?: string }

/** A node name that turns into an input on double-click (Enter/blur commits, Esc cancels). */
export function InlineName({ nodeKey, value, role, className }: InlineNameProps) {
  const editing = useEditorStore((state) => state.editingKey === nodeKey)
  if (!editing) {
    return (
      <span data-testid="node-name" className={className}>
        {value}
      </span>
    )
  }
  return <NameEditor nodeKey={nodeKey} value={value} role={role} />
}

function NameEditor({ nodeKey, value, role }: Omit<InlineNameProps, 'className'>) {
  const { doc, diagramId } = useDiagramContext()
  const stopEditing = useEditorStore((state) => state.stopEditing)
  const [draft, setDraft] = useState(value)
  const [blankError, setBlankError] = useState(false)
  const done = useRef(false)

  const finish = () => {
    done.current = true
    stopEditing()
  }

  const commit = (leaving: boolean) => {
    if (done.current) return
    if (isBlank(draft)) {
      // Only an empty name is refused: Enter keeps the editor open, leaving the field restores the old name.
      if (leaving) finish()
      else setBlankError(true)
      return
    }
    if (draft.trim() !== value) runAction(() => renameNode(doc, diagramId, nodeKey, draft))
    finish()
  }

  const hint = blankError ? messages.inline.blank : namingHint(role, draft)
  return (
    <span className="nodrag nopan flex flex-col items-stretch gap-0.5">
      <input
        autoFocus
        aria-label="name"
        aria-invalid={blankError}
        value={draft}
        onChange={(event) => {
          setDraft(event.target.value)
          setBlankError(false)
        }}
        onKeyDown={(event) => {
          if (event.key === 'Enter') {
            event.preventDefault()
            commit(false)
          } else if (event.key === 'Escape') {
            event.preventDefault()
            finish()
          }
        }}
        onBlur={() => commit(true)}
        className={cn(
          'w-full min-w-24 rounded-sm border bg-background text-foreground px-1 py-0.5 text-center text-xs outline-none focus:ring-2 focus:ring-ring',
          blankError && 'border-destructive',
        )}
      />
      {hint && (
        <span role="status" className={cn('text-[10px] leading-3', blankError ? 'text-destructive' : 'text-amber-600')}>
          {hint}
        </span>
      )}
    </span>
  )
}
