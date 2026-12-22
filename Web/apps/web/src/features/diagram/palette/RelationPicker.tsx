import type { DiagramType } from '@uml/diagram-core'
import { useRef, type KeyboardEvent } from 'react'
import { messages } from '@/messages'
import { cn } from '@/shared/lib/utils'
import type { RelationTool } from '../editor-store'
import { RELATION_TOOLS } from './palette-items'
import { relationToolName } from './relation-tool'
import { RelationGlyph } from './UmlGlyph'

export type RelationPickerProps = {
  diagram: DiagramType
  value: RelationTool
  onChange: (tool: RelationTool) => void
  disabled: boolean
}

/**
 * The relation the next connection will make, as a list drawn in UML notation with the chosen one marked. A pointer
 * leaves the keyboard focus where it was, so the shortcuts of the canvas keep working after a tool is picked; with
 * the keyboard, the arrow keys move the choice.
 */
export function RelationPicker({ diagram, value, onChange, disabled }: RelationPickerProps) {
  const list = useRef<HTMLUListElement>(null)
  const tools: readonly RelationTool[] = ['auto', ...RELATION_TOOLS[diagram]]

  const onKeyDown = (event: KeyboardEvent) => {
    const at = tools.indexOf(value)
    const next = {
      ArrowDown: at + 1,
      ArrowRight: at + 1,
      ArrowUp: at - 1,
      ArrowLeft: at - 1,
      Home: 0,
      End: tools.length - 1,
    }[event.key]
    const tool = next === undefined ? undefined : tools[next]
    if (disabled || tool === undefined) return
    event.preventDefault()
    onChange(tool)
    list.current?.querySelector<HTMLElement>(`[data-tool="${tool}"]`)?.focus()
  }

  return (
    <ul
      ref={list}
      id="relation-tool"
      role="listbox"
      aria-label={messages.palette.toolTitle}
      aria-disabled={disabled || undefined}
      className="flex flex-col gap-px"
      onKeyDown={onKeyDown}
    >
      {tools.map((tool) => {
        const selected = tool === value
        return (
          <li
            key={tool}
            role="option"
            aria-selected={selected}
            aria-disabled={disabled || undefined}
            data-tool={tool}
            tabIndex={selected && !disabled ? 0 : -1}
            title={tool === 'auto' ? messages.palette.toolAutoHint : messages.palette.connectHint}
            onMouseDown={(event) => event.preventDefault()}
            onClick={() => !disabled && onChange(tool)}
            className={cn(
              'focus-visible:ring-ring flex h-7 cursor-pointer items-center gap-2.5 rounded-md px-2 text-xs outline-none focus-visible:ring-2',
              selected
                ? 'bg-accent text-accent-foreground font-medium'
                : 'text-foreground/80 hover:bg-muted hover:text-foreground',
              disabled && 'pointer-events-none opacity-50',
            )}
          >
            <RelationGlyph diagram={diagram} type={tool} />
            <span className="truncate">{relationToolName(tool)}</span>
          </li>
        )
      })}
    </ul>
  )
}
