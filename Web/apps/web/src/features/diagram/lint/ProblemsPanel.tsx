import { Check, ChevronDown, ChevronUp, Lightbulb, Trash2 } from 'lucide-react'
import { useState } from 'react'
import { messages } from '@/messages'
import { cn } from '@/shared/lib/utils'
import { Button } from '@/shared/ui/button'
import { useDiagramContext } from '../canvas/diagram-context'
import { useFocusElements } from '../canvas/use-focus-elements'
import { deleteSelection } from '../element-actions'
import { fixHintFor } from './fix-hints'
import { useLintReport } from './lint-context'
import type { Problem } from './problem-map'

const COLUMNS = 'grid grid-cols-[9rem_16rem_minmax(0,1fr)] gap-3 text-left'
const ENTRY = 'flex min-w-0 flex-1 flex-col gap-0.5'

function ProblemText({ problem }: { problem: Problem }) {
  const { code, path, message } = problem.error
  const hint = fixHintFor(problem.error)
  return (
    <>
      <span className={COLUMNS}>
        <span className="truncate font-mono font-semibold text-destructive">{code}</span>
        <span className="truncate font-mono text-muted-foreground" title={path}>
          {path}
        </span>
        <span className="break-words">{message}</span>
      </span>
      {hint && (
        <span className="flex items-start gap-1 text-[11px] text-muted-foreground">
          <Lightbulb aria-hidden className="mt-px size-3 shrink-0" />
          <span className="break-words">
            <span className="sr-only">{messages.lint.hintLabel}: </span>
            {hint}
          </span>
        </span>
      )}
    </>
  )
}

function ProblemRow({ problem, onFocus }: { problem: Problem; onFocus: (problem: Problem) => void }) {
  const { doc, diagramId, canEdit } = useDiagramContext()
  const dangling = problem.danglingEdgeKey
  return (
    <li data-testid="problem-row" data-code={problem.error.code} className="flex items-center gap-2 border-t px-3 py-1">
      {problem.targets.length > 0 ? (
        <button
          type="button"
          title={messages.lint.focus}
          className={cn(ENTRY, 'rounded-sm hover:bg-accent focus-visible:bg-accent focus-visible:outline-none')}
          onClick={() => onFocus(problem)}
        >
          <ProblemText problem={problem} />
        </button>
      ) : (
        <div className={ENTRY} title={dangling ? messages.lint.danglingHint : undefined}>
          <ProblemText problem={problem} />
        </div>
      )}
      {dangling && (
        <Button
          type="button"
          size="xs"
          variant="outline"
          className="text-destructive"
          disabled={!canEdit}
          onClick={() => deleteSelection(doc, diagramId, [dangling])}
        >
          <Trash2 /> {messages.lint.deleteDangling}
        </Button>
      )}
    </li>
  )
}

/** Bottom panel listing the lint errors of the open diagram as {code, path, message}, each with a way to fix it. */
export function ProblemsPanel() {
  const { problems } = useLintReport()
  const focusElements = useFocusElements()
  const [open, setOpen] = useState(true)

  if (problems.length === 0) {
    return (
      <section
        aria-label={messages.lint.title}
        data-testid="problems-panel"
        data-count={0}
        title={messages.lint.empty}
        className="bg-card/90 text-muted-foreground pointer-events-auto absolute right-3 bottom-3 z-[5] flex items-center gap-1 rounded-full border px-2 py-1 text-[11px] shadow-xs"
      >
        <Check aria-hidden className="size-3.5 text-emerald-600 dark:text-emerald-400" />
        <h2 className="sr-only">{messages.lint.summary(0)}</h2>
        <span className="sr-only">{messages.lint.empty}</span>
      </section>
    )
  }

  return (
    <section
      aria-label={messages.lint.title}
      data-testid="problems-panel"
      data-count={problems.length}
      className="bg-card flex max-h-52 shrink-0 flex-col border-t text-xs"
    >
      <div className="flex items-center justify-between gap-3 px-3 py-1.5">
        <h2 className="text-destructive font-semibold">{messages.lint.summary(problems.length)}</h2>
        <Button
          type="button"
          size="icon-xs"
          variant="ghost"
          aria-expanded={open}
          aria-label={open ? messages.lint.collapse : messages.lint.expand}
          onClick={() => setOpen(!open)}
        >
          {open ? <ChevronDown /> : <ChevronUp />}
        </Button>
      </div>
      {open && (
        <ul className="overflow-y-auto border-t">
          <li aria-hidden="true" className={cn(COLUMNS, 'px-3 py-1 text-[11px] text-muted-foreground')}>
            <span>{messages.lint.columns.code}</span>
            <span>{messages.lint.columns.path}</span>
            <span>{messages.lint.columns.message}</span>
          </li>
          {problems.map((problem) => (
            <ProblemRow key={problem.id} problem={problem} onFocus={(row) => focusElements(row.targets)} />
          ))}
        </ul>
      )}
    </section>
  )
}
