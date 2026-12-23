import type { DiagramSnapshot } from '@uml/diagram-core'
import { ChevronDown, ChevronUp, CircleAlert, CircleCheck, Trash2 } from 'lucide-react'
import { useId } from 'react'
import { messages } from '@/messages'
import { Button } from '@/shared/ui/button'
import { useDiagramContext } from '../canvas/diagram-context'
import { useFocusElements } from '../canvas/use-focus-elements'
import { useEditorStore } from '../editor-store'
import { deleteSelection } from '../element-actions'
import { fixHintFor } from './fix-hints'
import { useLintReport } from './lint-context'
import type { Problem } from './problem-map'

/** What the problem is about, in the words on the canvas: an element by its name, a relation by its two ends. */
function subjectOf(problem: Problem, snapshot: DiagramSnapshot): string | null {
  const target = problem.targets[0]
  if (!target) return null
  const nameOf = (key: string) => snapshot.nodes.find((node) => node.key === key)?.name ?? '?'
  if (target.kind === 'node') return nameOf(target.key)
  const edge = snapshot.edges.find((candidate) => candidate.key === target.key)
  return edge ? `${nameOf(edge.from)} → ${nameOf(edge.to)}` : null
}

/** The element, what to do about it, and below in small what the rule itself reports. */
function ProblemText({ problem }: { problem: Problem }) {
  const { snapshot } = useDiagramContext()
  const { code, path, message } = problem.error
  const hint = fixHintFor(problem.error)
  const subject = subjectOf(problem, snapshot)
  return (
    <>
      <span className="block text-xs break-words">
        {subject && <span className="font-semibold">{subject}: </span>}
        {hint ?? message}
      </span>
      <span className="text-muted-foreground block truncate font-mono text-[11px]" title={`${path} — ${message}`}>
        {code} · {path}
        {hint && ` · ${message}`}
      </span>
    </>
  )
}

function ProblemRow({ problem, onFocus }: { problem: Problem; onFocus: (problem: Problem) => void }) {
  const { doc, diagramId, canEdit } = useDiagramContext()
  const dangling = problem.danglingEdgeKey
  return (
    <li
      data-testid="problem-row"
      data-code={problem.error.code}
      className="flex items-start gap-2 border-b px-2 last:border-b-0"
    >
      <CircleAlert aria-hidden className="text-destructive mt-2 ml-1 size-3.5 shrink-0" />
      {problem.targets.length > 0 ? (
        <button
          type="button"
          title={messages.lint.focus}
          className="hover:bg-muted focus-visible:ring-ring min-w-0 flex-1 rounded-md px-1.5 py-1.5 text-left outline-none focus-visible:ring-2"
          onClick={() => onFocus(problem)}
        >
          <ProblemText problem={problem} />
        </button>
      ) : (
        <div className="min-w-0 flex-1 px-1.5 py-1.5" title={dangling ? messages.lint.danglingHint : undefined}>
          <ProblemText problem={problem} />
        </div>
      )}
      {dangling && (
        <Button
          type="button"
          size="xs"
          variant="destructive"
          className="mt-2"
          disabled={!canEdit}
          onClick={() => deleteSelection(doc, diagramId, [dangling])}
        >
          <Trash2 /> {messages.lint.deleteDangling}
        </Button>
      )}
    </li>
  )
}

/**
 * The lint errors of the open diagram: their number at the left of the status bar and, when there are any, a list
 * between the canvas and that bar. A click on an entry selects the element and brings it into view. Both parts sit in
 * the grid of the editor, so the list takes room from the canvas instead of covering the diagram.
 */
export function ProblemsPanel() {
  const { problems } = useLintReport()
  const focusElements = useFocusElements()
  const open = useEditorStore((state) => state.problemsOpen)
  const setOpen = useEditorStore((state) => state.setProblemsOpen)
  const listId = useId()
  const count = problems.length

  return (
    <section
      aria-label={messages.lint.title}
      data-testid="problems-panel"
      data-count={count}
      title={count === 0 ? messages.lint.empty : undefined}
      className="contents"
    >
      {count > 0 && open && (
        <ul id={listId} className="bg-surface col-start-2 row-start-3 max-h-44 min-w-0 overflow-y-auto border-t">
          {problems.map((problem) => (
            <ProblemRow key={problem.id} problem={problem} onFocus={(row) => focusElements(row.targets)} />
          ))}
        </ul>
      )}
      <div className="col-span-2 col-start-1 row-start-4 flex items-center self-center justify-self-start pl-2 text-xs">
        {count === 0 ? (
          <p className="text-muted-foreground flex items-center gap-1.5 px-1.5">
            <CircleCheck aria-hidden className="text-success size-3.5" />
            <span className="max-sm:sr-only">{messages.lint.summary(0)}</span>
          </p>
        ) : (
          <Button
            type="button"
            size="sm"
            variant="ghost"
            className="text-destructive hover:text-destructive aria-expanded:text-destructive px-1.5 text-xs"
            aria-expanded={open}
            aria-controls={open ? listId : undefined}
            title={open ? messages.lint.collapse : messages.lint.expand}
            data-testid="problems-toggle"
            onClick={() => setOpen(!open)}
          >
            <CircleAlert /> <span className="max-sm:sr-only">{messages.lint.summary(count)}</span>
            <span aria-hidden className="sm:hidden">
              {count}
            </span>
            {open ? <ChevronDown /> : <ChevronUp />}
          </Button>
        )}
      </div>
    </section>
  )
}
