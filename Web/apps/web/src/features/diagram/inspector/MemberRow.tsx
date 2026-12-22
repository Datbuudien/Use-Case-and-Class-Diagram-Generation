import { VISIBILITIES, VISIBILITY_SYMBOL, type Visibility } from '@uml/diagram-core'
import { ArrowDown, ArrowUp, ChevronRight, Trash2 } from 'lucide-react'
import { useId, useState, type ReactNode } from 'react'
import { messages } from '@/messages'
import { IconButton } from '@/shared/ui/icon-button'
import { useDiagramContext } from '../canvas/diagram-context'
import { SelectField } from './fields'

const VISIBILITY_OPTIONS = VISIBILITIES.map((value) => ({ value, label: `${VISIBILITY_SYMBOL[value]} ${value}` }))

/** Visibility as UML writes it: only the sign, with the word in the list and in the tooltip. */
export function VisibilityField({ value, onChange }: { value: Visibility; onChange: (value: Visibility) => void }) {
  return (
    <SelectField
      label="visibility"
      hideLabel
      value={value}
      options={VISIBILITY_OPTIONS}
      shown={<span className="font-mono font-semibold">{VISIBILITY_SYMBOL[value]}</span>}
      onChange={(next) => onChange(next as Visibility)}
    />
  )
}

export type MemberActionsProps = {
  index: number
  count: number
  onMove: (offset: -1 | 1) => void
  onDelete: () => void
}

/** Order and removal of one entry of a list; removing is the red one, at the end. */
export function MemberActions({ index, count, onMove, onDelete }: MemberActionsProps) {
  const { canEdit } = useDiagramContext()
  return (
    <div className="flex shrink-0 items-center">
      <IconButton
        size="icon-xs"
        label={messages.inspector.moveUp}
        disabled={!canEdit || index === 0}
        onClick={() => onMove(-1)}
      >
        <ArrowUp />
      </IconButton>
      <IconButton
        size="icon-xs"
        label={messages.inspector.moveDown}
        disabled={!canEdit || index === count - 1}
        onClick={() => onMove(1)}
      >
        <ArrowDown />
      </IconButton>
      <IconButton
        size="icon-xs"
        label={messages.inspector.remove}
        disabled={!canEdit}
        className="text-destructive hover:bg-destructive/10 hover:text-destructive"
        onClick={onDelete}
      >
        <Trash2 />
      </IconButton>
    </div>
  )
}

export type MemberRowProps = MemberActionsProps & {
  testId: string
  /** The fields everybody needs, always shown. */
  main: ReactNode
  /** What the folded options hold, in a few words: the flags that are set, the parameters. */
  summary: string
  /** The rest of the fields, shown on request. */
  options: ReactNode
}

/** An attribute or a method: one line to read and edit, the less common fields folded under it. */
export function MemberRow({ testId, main, summary, options, ...actions }: MemberRowProps) {
  const [open, setOpen] = useState(false)
  const optionsId = useId()
  return (
    <div data-testid={testId} className="flex flex-col gap-1 rounded-md border p-1.5">
      <div className="grid grid-cols-[2.5rem_minmax(0,1fr)_minmax(0,1fr)] items-start gap-1">{main}</div>
      <div className="flex items-center gap-1">
        {/* Outside the disabled fieldset rules on purpose: a viewer may read what is folded. */}
        <button
          type="button"
          aria-expanded={open}
          aria-controls={optionsId}
          className="text-muted-foreground hover:text-foreground focus-visible:ring-ring flex h-6 min-w-0 flex-1 items-center gap-1 rounded-sm text-left text-[11px] outline-none focus-visible:ring-2"
          onClick={() => setOpen(!open)}
        >
          <ChevronRight aria-hidden className={open ? 'size-3 shrink-0 rotate-90' : 'size-3 shrink-0'} />
          <span className="truncate" title={summary || undefined}>
            {summary || messages.inspector.options}
          </span>
        </button>
        <MemberActions {...actions} />
      </div>
      <div id={optionsId} hidden={!open} className="flex flex-col gap-2 border-t pt-2 [&[hidden]]:hidden">
        {options}
      </div>
    </div>
  )
}
