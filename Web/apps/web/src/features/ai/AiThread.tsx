import { useQuery } from '@tanstack/react-query'
import {
  ArrowUpRight,
  BookOpen,
  GraduationCap,
  Utensils,
  Plus,
  Minus,
  Check,
  ChevronDown,
  ChevronRight,
  CircleAlert,
  CircleCheck,
  Pencil,
  RotateCcw,
  Sparkles,
  X,
  type LucideIcon,
} from 'lucide-react'
import { useEffect, useId, useRef, useState, type ReactNode } from 'react'
import { cn } from 'cn'
import type { AiBatch, Change } from '@/features/collab'
import { accountName } from '@/features/projects'
import { messages } from '@/messages'
import { queryKeys } from '@/shared/api/query-keys'
import { formatTime } from '@/shared/lib/format-date'
import { Button } from '@/shared/ui/button'
import { Spinner } from '@/shared/ui/spinner'
import { getJobPrompt, type DiagramKind, type EditStep, type Proposal } from './api'
import { changeRows } from './change-messages'
import { CARD, CHOICE, choiceTone } from './choice-style'
import { FEW_SHOT_EXAMPLES, type FewShotExample } from './few-shot'
import { JobDetailsLoader } from './JobDetails'
import type { Note, ThreadItem, Turn } from './thread'
import type { AiRun } from './use-ai-job'

const chat = messages.ai.chat

/** Entries of one answer shown before "show more": a generation easily changes forty elements. */
export const VISIBLE_CHANGES = 8

const OP_SIGN: Record<Change['op'], string> = {
  added: "before:content-['+'] before:text-success",
  updated: "before:content-['~'] before:text-primary",
  deleted: "before:content-['−'] before:text-destructive",
}

export type AiThreadProps = {
  items: ThreadItem[]
  currentUserId: string | null
  /** Members' emails by account id, to say who made a change; an unknown account shows the start of its id. */
  memberEmails?: ReadonlyMap<string, string>
  /** The newest batch of the document: the only one that can be undone. */
  newestBatchId: string | null
  /** An editor with no job running. */
  canUndo: boolean
  undoing: boolean
  onUndo: (batch: AiBatch) => void
  /** Puts a request that did not go through back into the composer. */
  onRetry: (turn: Turn) => void
  /** Present for an editor on an empty thread: an example fills the composer. */
  editKind?: DiagramKind
  onStarter?: (starter: string) => void
  onExample?: (example: FewShotExample) => void
  /** Write the proposal of the run waiting for review (only these diagrams, when named). */
  onApprove?: (diagrams?: DiagramKind[]) => void
  /** Throw the proposal away. */
  onDiscard?: () => void
}

export function AiThread({
  items,
  currentUserId,
  memberEmails,
  newestBatchId,
  canUndo,
  undoing,
  onUndo,
  onRetry,
  onExample,
  editKind,
  onStarter,
  onApprove,
  onDiscard,
}: AiThreadProps) {
  if (items.length === 0) return <Welcome onExample={onExample} editKind={editKind} onStarter={onStarter} />
  const undoFor = (batch: AiBatch | null) =>
    batch !== null && batch.id === newestBatchId && canUndo ? () => onUndo(batch) : undefined

  return (
    <ol className="flex flex-col gap-6" data-testid="ai-thread">
      {items.map((item) =>
        item.type === 'turn' ? (
          <TurnEntry
            key={item.id}
            turn={item}
            onUndo={undoFor(item.batch)}
            undoing={undoing}
            onRetry={onRetry}
            onApprove={onApprove}
            onDiscard={onDiscard}
          />
        ) : (
          <NoteEntry
            key={item.id}
            note={item}
            who={
              item.batch.userId && item.batch.userId === currentUserId
                ? messages.ai.you
                : messages.ai.member(item.batch.userId ? accountName(item.batch.userId, memberEmails) : '?')
            }
            onUndo={undoFor(item.batch)}
            undoing={undoing}
          />
        ),
      )}
    </ol>
  )
}

const sampleIcons: Record<string, LucideIcon> = {
  sample_001: BookOpen,
  sample_003: Utensils,
  sample_007: GraduationCap,
}

function Welcome({ onExample, editKind, onStarter }: Pick<AiThreadProps, 'onExample' | 'editKind' | 'onStarter'>) {
  const labels: Record<string, string> = chat.samples
  const suggestions =
    editKind && onStarter
      ? chat.starters[editKind].map((title, index) => ({
          title,
          Icon: [Plus, Pencil, Minus][index] ?? Pencil,
          id: undefined,
          choose: () => onStarter(title),
        }))
      : onExample
        ? FEW_SHOT_EXAMPLES.map((example) => ({
            title: labels[example.id] ?? example.domain,
            Icon: sampleIcons[example.id] ?? BookOpen,
            id: example.id,
            choose: () => onExample(example),
          }))
        : []

  return (
    <div className="my-auto flex flex-col gap-6 py-3" data-testid="ai-welcome">
      <div className="flex flex-col items-center gap-2 text-center">
        <span className="bg-ai-soft text-ai-text mb-1 grid size-11 place-items-center rounded-2xl">
          <Sparkles aria-hidden className="size-6" />
        </span>
        <h3 className="text-lg font-semibold tracking-tight text-balance">
          {!onExample ? messages.ai.title : editKind ? chat.welcomeEdit : chat.welcomeTitle}
        </h3>
        {onExample && (
          <p className="text-muted-foreground max-w-72 text-[13px] leading-relaxed text-balance">{chat.welcomeBody}</p>
        )}
      </div>
      {suggestions.length > 0 && (
        <div className="flex flex-col gap-2">
          <p className="text-muted-foreground mb-0.5 text-xs font-medium">
            {editKind ? chat.editStarter : chat.tryExample}
          </p>
          {suggestions.map(({ title, Icon, id, choose }) => (
            <button
              type="button"
              key={title}
              onClick={choose}
              data-testid={id ? 'ai-example' : 'ai-starter'}
              data-example={id}
              className="group bg-card hover:border-ai/50 focus-visible:ring-ai flex items-center gap-3 rounded-xl border p-2.5 text-left text-sm font-medium transition-colors outline-none focus-visible:ring-2"
            >
              <span className="bg-ai-soft text-ai-text grid size-8 shrink-0 place-items-center rounded-lg">
                <Icon aria-hidden className="size-4" />
              </span>
              {title}
              <ArrowUpRight
                aria-hidden
                className="text-muted-foreground group-hover:text-ai-text ml-auto size-4 shrink-0"
              />
            </button>
          ))}
        </div>
      )}
    </div>
  )
}

/** Requirements run to pages; past this a request is folded to a few lines until asked for. */
export const FOLDED_PROMPT_CHARS = 280

export type UserBubbleProps = {
  prompt: string
  task: Turn['task']
  at: number
  /** With `truncated`: the job whose whole prompt is read when the bubble is opened. */
  jobId?: string | null
  /** `prompt` is the history's shortened copy (after a reload): there is more to show than it holds. */
  truncated?: boolean
}

export function UserBubble({ prompt, task, at, jobId = null, truncated = false }: UserBubbleProps) {
  const [expanded, setExpanded] = useState(false)
  const Icon = task === 'generate' ? Sparkles : Pencil
  const shortened = truncated && jobId !== null
  const long = shortened || prompt.length > FOLDED_PROMPT_CHARS
  const text = shortened ? `${prompt.trimEnd()}…` : prompt
  return (
    <div className="flex flex-col items-end gap-1">
      <div className="bg-secondary flex max-w-[90%] flex-col items-start gap-1 rounded-lg px-3 py-2">
        <p
          className={cn(
            'text-[13px] leading-relaxed break-words whitespace-pre-wrap',
            long && !expanded && 'line-clamp-5',
          )}
          data-testid="ai-user-message"
        >
          {shortened && expanded ? <FullPrompt jobId={jobId} shortened={text} /> : text}
        </p>
        {long && (
          <button
            type="button"
            className="text-muted-foreground hover:text-foreground focus-visible:ring-ring rounded-sm text-xs font-medium underline-offset-2 outline-none hover:underline focus-visible:ring-2"
            aria-expanded={expanded}
            data-testid="ai-user-message-toggle"
            onClick={() => setExpanded(!expanded)}
          >
            {expanded ? messages.ai.fewerChanges : chat.showAll}
          </button>
        )}
      </div>
      <span className="text-muted-foreground flex items-center gap-1 text-[11px]">
        <Icon className="size-3" aria-hidden />
        {messages.ai.history.tasks[task]} · {formatTime(at)}
      </span>
    </div>
  )
}

/** The whole request of a job the history lists shortened; the shortened copy stays until it arrives. */
function FullPrompt({ jobId, shortened }: { jobId: string; shortened: string }) {
  const full = useQuery({
    queryKey: queryKeys.aiJobPrompt(jobId),
    queryFn: () => getJobPrompt(jobId),
    staleTime: Infinity,
  })
  return <>{full.data ?? shortened}</>
}

export function AssistantBubble({ children, testId }: { children: ReactNode; testId?: string }) {
  return (
    <div className="flex items-start gap-2" data-testid={testId}>
      <span className="bg-ai-soft text-ai-text grid size-6 shrink-0 place-items-center rounded-md" aria-hidden>
        <Sparkles className="size-3.5" />
      </span>
      <div className="flex min-w-0 flex-1 flex-col gap-2 pt-0.5 text-[13px] leading-relaxed">{children}</div>
    </div>
  )
}

/** The outcome in one line, with a sign that does not depend on its colour. */
function Outcome({ icon: Icon, tone, children }: { icon: LucideIcon; tone: string; children: ReactNode }) {
  return (
    <p className="flex gap-1.5 font-medium">
      <Icon aria-hidden className={cn('mt-0.5 size-4 shrink-0', tone)} />
      <span className="min-w-0">{children}</span>
    </p>
  )
}

function stageLabel(run: AiRun): string | null {
  if (run.status === 'starting') return messages.ai.stages.queued
  if (!run.stage) return null
  const step = run.editStep
  if (run.stage === 'repairing') {
    return step
      ? messages.ai.stages.repairingStep(step.index, step.total, run.attempt ?? 1)
      : messages.ai.stages.repairing(run.attempt ?? 1)
  }
  if (step && (run.stage === 'generating_usecase' || run.stage === 'generating_class')) {
    return messages.ai.stages.editing(step.index, step.total)
  }
  return messages.ai.stages[run.stage]
}

/** The answer to the run this panel is following, as it unfolds. */
function LiveAnswer({
  run,
  changes,
  onRetry,
  onApprove,
  onDiscard,
}: {
  run: AiRun
  changes: ReactNode
  onRetry: () => void
  onApprove?: (diagrams?: DiagramKind[]) => void
  onDiscard?: () => void
}) {
  const running = run.status === 'starting' || run.status === 'running'
  const lintCount = run.error?.lintErrors?.length ?? 0
  return (
    <div
      role="status"
      aria-live="polite"
      data-testid="ai-progress"
      data-status={run.status}
      data-stage={run.stage ?? ''}
      className="flex flex-col gap-2"
    >
      {running && (
        <span className="flex items-center gap-2">
          <Spinner className="text-ai size-4" />
          <span data-testid="ai-progress-label">{stageLabel(run)}</span>
        </span>
      )}
      {running && run.editStep && (
        <p
          className="text-muted-foreground border-ai/40 border-l-2 pl-2 text-xs break-words"
          data-testid="ai-progress-step"
          data-index={run.editStep.index}
        >
          {run.editStep.text}
        </p>
      )}
      {run.status === 'review' && run.proposal && onApprove && onDiscard && (
        <ReviewCard proposal={run.proposal} onApprove={onApprove} onDiscard={onDiscard} />
      )}
      {run.status === 'succeeded' && (
        <Outcome icon={CircleCheck} tone="text-success">
          {chat.doneSummary(run.changeSet.length)}
        </Outcome>
      )}
      {run.status === 'cancelled' && <p className="text-muted-foreground">{messages.ai.stages.cancelled}</p>}
      {run.status === 'failed' && (
        <Outcome icon={CircleAlert} tone="text-destructive">
          {messages.ai.stages.failed}
        </Outcome>
      )}
      {run.problem && (
        <p
          className={run.status === 'failed' ? 'text-destructive' : 'text-muted-foreground'}
          data-testid="ai-problem"
          data-code={run.error?.code ?? ''}
        >
          {run.problem}
        </p>
      )}
      {lintCount > 0 && <p className="text-muted-foreground">{messages.ai.lintErrorsCount(lintCount)}</p>}
      {run.status === 'succeeded' && changes}
      {run.status === 'succeeded' && run.warningCount > 0 && (
        <p className="text-muted-foreground" data-testid="ai-warnings">
          {messages.ai.warningsCount(run.warningCount)}
        </p>
      )}
      {(run.status === 'failed' || run.status === 'cancelled') && (
        <Button size="sm" variant="outline" className="self-start" data-testid="ai-retry" onClick={onRetry}>
          <Pencil /> {chat.retry}
        </Button>
      )}
    </div>
  )
}

/** The answer to a job known only from the history (an earlier one, or one followed in another tab). */
function StoredAnswer({ turn, changes }: { turn: Turn; changes: ReactNode }) {
  const status = turn.job?.status ?? 'queued'
  if (status === 'queued' || status === 'running') {
    return (
      <span className="text-muted-foreground flex items-center gap-2">
        <Spinner className="text-ai size-4" />
        {chat.running}
      </span>
    )
  }
  if (status === 'succeeded') {
    return (
      <>
        <Outcome icon={CircleCheck} tone="text-success">
          {/* The document keeps only the latest runs: without its record there is no telling what one changed. */}
          {turn.batch ? chat.doneSummary(turn.batch.changeSet.length) : messages.ai.history.statuses.succeeded}
        </Outcome>
        {changes}
      </>
    )
  }
  return (
    <p className={status === 'failed' ? 'text-destructive' : 'text-muted-foreground'}>
      {messages.ai.history.statuses[status]}
    </p>
  )
}

function TurnEntry({
  turn,
  onUndo,
  undoing,
  onRetry,
  onApprove,
  onDiscard,
}: {
  turn: Turn
  onUndo?: () => void
  undoing: boolean
  onRetry: (turn: Turn) => void
  onApprove?: (diagrams?: DiagramKind[]) => void
  onDiscard?: () => void
}) {
  const [details, setDetails] = useState(false)
  const changes = turn.batch ? (
    <ChangeList batch={turn.batch} changes={turn.batch.changeSet} onUndo={onUndo} undoing={undoing} />
  ) : turn.live && turn.live.changeSet.length > 0 ? (
    <ChangeList batch={null} changes={turn.live.changeSet} undoing={undoing} />
  ) : null

  return (
    <li className="flex flex-col gap-2" data-testid="ai-turn" data-job-id={turn.jobId ?? ''}>
      <UserBubble
        prompt={turn.prompt}
        task={turn.task}
        at={turn.at}
        jobId={turn.jobId}
        truncated={turn.promptTruncated}
      />
      <AssistantBubble>
        {turn.live ? (
          <LiveAnswer
            run={turn.live}
            changes={changes}
            onRetry={() => onRetry(turn)}
            onApprove={onApprove}
            onDiscard={onDiscard}
          />
        ) : (
          <StoredAnswer turn={turn} changes={changes} />
        )}
        {turn.jobId && turn.job && (
          <>
            <button
              type="button"
              className="text-muted-foreground hover:text-foreground focus-visible:ring-ring flex min-h-6 items-center gap-0.5 self-start rounded-sm text-xs outline-none focus-visible:ring-2"
              aria-expanded={details}
              data-testid="ai-job-toggle"
              onClick={() => setDetails(!details)}
            >
              {details ? (
                <ChevronDown className="size-3" aria-hidden />
              ) : (
                <ChevronRight className="size-3" aria-hidden />
              )}
              {details ? chat.hideDetails : chat.details}
            </button>
            {details && (
              <div className="border-t pt-2">
                <JobDetailsLoader jobId={turn.jobId} />
              </div>
            )}
          </>
        )}
      </AssistantBubble>
    </li>
  )
}

function NoteEntry({ note, who, onUndo, undoing }: { note: Note; who: string; onUndo?: () => void; undoing: boolean }) {
  return (
    <li className="flex flex-col gap-2" data-testid="ai-note">
      <p className="text-muted-foreground flex items-center gap-2 text-[11px]">
        <span className="bg-border h-px flex-1" />
        {chat.memberRan(who, formatTime(note.at))}
        <span className="bg-border h-px flex-1" />
      </p>
      <AssistantBubble>
        <Outcome icon={CircleCheck} tone="text-success">
          {chat.doneSummary(note.batch.changeSet.length)}
        </Outcome>
        <ChangeList batch={note.batch} changes={note.batch.changeSet} onUndo={onUndo} undoing={undoing} />
      </AssistantBubble>
    </li>
  )
}

type ChangeListProps = {
  /** The run as the document recorded it; null while only the progress stream has told. */
  batch: AiBatch | null
  changes: Change[]
  onUndo?: () => void
  undoing: boolean
  testId?: string
}

function ChangeList({ batch, changes, onUndo, undoing, testId }: ChangeListProps) {
  const [expanded, setExpanded] = useState(false)
  if (changes.length === 0 && !onUndo) return null
  const rows = changeRows(changes)
  const shown = expanded ? rows : rows.slice(0, VISIBLE_CHANGES)
  // Counted in changes, not rows (one row may stand for several relations), so it adds up to the total in the summary.
  const hidden = rows.slice(shown.length).reduce((count, row) => count + row.refs.length, 0)

  return (
    <div
      className="flex flex-col gap-2"
      data-testid={testId ?? (batch ? 'ai-batch' : 'ai-run-changes')}
      data-job-id={batch?.jobId ?? ''}
    >
      {rows.length > 0 && (
        <ul className="bg-muted/70 flex flex-col gap-1 rounded-md px-2.5 py-2 text-xs">
          {shown.map((row) => (
            <li
              key={row.key}
              data-testid="ai-change"
              data-op={row.op}
              data-kind={row.kind}
              data-ref={row.refs.join(' ')}
              data-diagram={row.diagram}
              // The sign is drawn by CSS: the row's text stays the sentence itself.
              className={cn(
                'flex gap-1.5 break-words before:w-2 before:shrink-0 before:font-semibold',
                OP_SIGN[row.op],
              )}
            >
              {row.text}
            </li>
          ))}
          {(hidden > 0 || expanded) && (
            <li>
              <Button
                variant="link"
                size="sm"
                className="h-auto p-0 text-xs"
                data-testid="ai-changes-toggle"
                onClick={() => setExpanded(!expanded)}
              >
                {expanded ? messages.ai.fewerChanges : messages.ai.moreChanges(hidden)}
              </Button>
            </li>
          )}
        </ul>
      )}
      {onUndo && (
        // The question (save the current state first?) is asked by the panel, as for every restore.
        <Button variant="outline" className="w-full" disabled={undoing} data-testid="ai-undo" onClick={onUndo}>
          <RotateCcw /> {messages.ai.undo}
        </Button>
      )}
    </div>
  )
}

/** The steps an edit message was split into, in the order they ran, above the change list they add up to. */
function EditSteps({ steps }: { steps: EditStep[] }) {
  return (
    <div className="flex flex-col gap-1">
      <p className="text-muted-foreground text-xs">{messages.ai.review.steps(steps.length)}</p>
      <ol className="flex list-decimal flex-col gap-0.5 pl-5 text-xs" data-testid="ai-review-steps">
        {steps.map((step) => (
          <li key={step.index} data-testid="ai-review-step" data-status={step.status} className="break-words">
            {step.text}
            {step.status === 'unchanged' && (
              <span className="text-muted-foreground"> · {messages.ai.review.stepUnchanged}</span>
            )}
          </li>
        ))}
      </ol>
    </div>
  )
}

const KIND_LABEL: Record<DiagramKind, string> = { usecase: messages.ai.targetUsecase, class: messages.ai.targetClass }

/**
 * The proposal of a run asked to stop for review: what applying would change, nothing written yet. A generate that
 * wrote both diagrams can keep only one of them; Apply writes what is chosen, Discard throws it all away.
 */
function ReviewCard({
  proposal,
  onApprove,
  onDiscard,
}: {
  proposal: Proposal
  onApprove: (diagrams?: DiagramKind[]) => void
  onDiscard: () => void
}) {
  const titleId = useId()
  const card = useRef<HTMLDivElement>(null)
  const kinds = proposal.diagrams.map((diagram) => diagram.type)
  const [chosen, setChosen] = useState<DiagramKind[]>(kinds)
  const [sent, setSent] = useState(false)
  // The decision is the user's next step: the card takes the focus when it appears.
  useEffect(() => card.current?.focus(), [])

  const changes = proposal.changeSet.filter((change) => chosen.includes(change.diagram))
  const toggle = (kind: DiagramKind) =>
    setChosen(chosen.includes(kind) ? chosen.filter((value) => value !== kind) : [...chosen, kind])

  return (
    <div
      ref={card}
      tabIndex={-1}
      role="group"
      aria-labelledby={titleId}
      data-testid="ai-review"
      className={cn(CARD, 'border-ai/40 flex flex-col gap-3 outline-none')}
    >
      <div>
        <p id={titleId} className="font-semibold">
          {messages.ai.review.title(proposal.changeSet.length)}
        </p>
        <p className="text-muted-foreground text-xs">{messages.ai.review.hint}</p>
      </div>
      {proposal.editSteps && proposal.editSteps.length > 1 && <EditSteps steps={proposal.editSteps} />}
      {kinds.length > 1 && (
        <div className="flex flex-wrap gap-1">
          {kinds.map((kind) => (
            <button
              key={kind}
              type="button"
              aria-pressed={chosen.includes(kind)}
              disabled={sent}
              data-testid={`ai-review-diagram-${kind}`}
              onClick={() => toggle(kind)}
              className={cn(CHOICE, choiceTone(chosen.includes(kind)))}
            >
              {chosen.includes(kind) && <Check aria-hidden className="size-3" />}
              {messages.ai.review.diagram(
                KIND_LABEL[kind],
                proposal.changeSet.filter((change) => change.diagram === kind).length,
              )}
            </button>
          ))}
        </div>
      )}
      <ChangeList batch={null} changes={changes} undoing={false} testId="ai-review-changes" />
      <div className="grid grid-cols-2 gap-2">
        <Button
          variant="ai"
          disabled={sent || chosen.length === 0}
          data-testid="ai-review-apply"
          onClick={() => {
            setSent(true)
            onApprove(chosen.length === kinds.length ? undefined : chosen)
          }}
        >
          <Check /> {messages.ai.review.apply}
        </Button>
        <Button
          variant="outline"
          disabled={sent}
          data-testid="ai-review-discard"
          onClick={() => {
            setSent(true)
            onDiscard()
          }}
        >
          <X /> {messages.ai.review.discard}
        </Button>
      </div>
    </div>
  )
}
