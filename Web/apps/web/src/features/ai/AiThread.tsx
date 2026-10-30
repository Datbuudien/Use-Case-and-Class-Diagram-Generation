import { ChevronDown, ChevronRight, Loader2, Pencil, RotateCcw, Sparkles } from 'lucide-react'
import { useState, type ReactNode } from 'react'
import { cn } from 'cn'
import type { AiBatch, Change } from '@/features/collab'
import { messages } from '@/messages'
import { formatTime } from '@/shared/lib/format-date'
import { Button } from '@/shared/ui/button'
import { changeMessage } from './change-messages'
import { FEW_SHOT_EXAMPLES, type FewShotExample } from './few-shot'
import { JobDetailsLoader } from './JobDetails'
import type { Note, ThreadItem, Turn } from './thread'
import type { AiRun } from './use-ai-job'

const chat = messages.ai.chat

/** Entries of one answer shown before "show more": a generation easily changes forty elements. */
export const VISIBLE_CHANGES = 8

const OP_SIGN: Record<Change['op'], string> = {
  added: "before:content-['+'] before:text-emerald-600 dark:before:text-emerald-400",
  updated: "before:content-['~'] before:text-brand-500",
  deleted: "before:content-['−'] before:text-destructive",
}

export type AiThreadProps = {
  items: ThreadItem[]
  currentUserId: string | null
  /** The newest batch of the document: the only one that can be undone. */
  newestBatchId: string | null
  /** An editor with no job running. */
  canUndo: boolean
  undoing: boolean
  onUndo: (batch: AiBatch) => void
  /** Puts a request that did not go through back into the composer. */
  onRetry: (turn: Turn) => void
  /** Present for an editor on an empty thread: an example fills the composer. */
  onExample?: (example: FewShotExample) => void
}

export function AiThread({
  items,
  currentUserId,
  newestBatchId,
  canUndo,
  undoing,
  onUndo,
  onRetry,
  onExample,
}: AiThreadProps) {
  if (items.length === 0) return <Welcome onExample={onExample} />
  const undoFor = (batch: AiBatch | null) =>
    batch !== null && batch.id === newestBatchId && canUndo ? () => onUndo(batch) : undefined

  return (
    <ol className="flex flex-col gap-4" data-testid="ai-thread">
      {items.map((item) =>
        item.type === 'turn' ? (
          <TurnEntry key={item.id} turn={item} onUndo={undoFor(item.batch)} undoing={undoing} onRetry={onRetry} />
        ) : (
          <NoteEntry
            key={item.id}
            note={item}
            who={
              item.batch.userId && item.batch.userId === currentUserId
                ? messages.ai.you
                : messages.ai.member(item.batch.userId ?? '?')
            }
            onUndo={undoFor(item.batch)}
            undoing={undoing}
          />
        ),
      )}
    </ol>
  )
}

function Welcome({ onExample }: { onExample?: (example: FewShotExample) => void }) {
  return (
    <div className="flex flex-col items-center gap-3 px-2 pt-6 text-center" data-testid="ai-welcome">
      <span className="from-brand-500 to-brand-700 grid size-11 place-items-center rounded-2xl bg-gradient-to-br text-white shadow-md">
        <Sparkles className="size-5" aria-hidden />
      </span>
      <p className="text-sm font-semibold">{chat.welcomeTitle}</p>
      <p className="text-muted-foreground text-xs leading-relaxed">{chat.welcomeBody}</p>
      {onExample && (
        <div className="mt-2 flex w-full flex-col gap-1.5">
          <p className="text-muted-foreground text-left text-[11px] font-medium">{chat.tryExample}</p>
          {FEW_SHOT_EXAMPLES.map((example) => (
            <button
              key={example.id}
              type="button"
              data-testid="ai-example"
              data-example={example.id}
              className="hover:border-brand-500/50 hover:bg-brand-500/5 rounded-xl border px-3 py-2 text-left transition-colors"
              onClick={() => onExample(example)}
            >
              <span className="block text-xs font-medium">{messages.ai.exampleLabel(example.domain)}</span>
              <span className="text-muted-foreground line-clamp-2 text-[11px]">{example.requirements}</span>
            </button>
          ))}
        </div>
      )}
    </div>
  )
}

/** Requirements run to pages; past this a request is folded to a few lines until asked for. */
export const FOLDED_PROMPT_CHARS = 280

function UserBubble({ turn }: { turn: Turn }) {
  const [expanded, setExpanded] = useState(false)
  const Icon = turn.task === 'generate' ? Sparkles : Pencil
  const long = turn.prompt.length > FOLDED_PROMPT_CHARS
  return (
    <div className="flex flex-col items-end gap-1">
      <div className="bg-brand-500 flex max-w-[85%] flex-col items-start gap-1 rounded-2xl rounded-br-md px-3 py-2 text-white shadow-sm">
        <p
          className={cn('text-xs leading-relaxed break-words whitespace-pre-wrap', long && !expanded && 'line-clamp-5')}
          data-testid="ai-user-message"
        >
          {turn.prompt}
        </p>
        {long && (
          <button
            type="button"
            className="text-[11px] font-medium text-white/80 underline-offset-2 hover:underline"
            aria-expanded={expanded}
            data-testid="ai-user-message-toggle"
            onClick={() => setExpanded(!expanded)}
          >
            {expanded ? messages.ai.fewerChanges : chat.showAll}
          </button>
        )}
      </div>
      <span className="text-muted-foreground flex items-center gap-1 text-[10px]">
        <Icon className="size-3" aria-hidden />
        {messages.ai.history.tasks[turn.task]} · {formatTime(turn.at)}
      </span>
    </div>
  )
}

function AssistantBubble({ children, testId }: { children: ReactNode; testId?: string }) {
  return (
    <div className="flex items-start gap-2" data-testid={testId}>
      <span
        className="from-brand-500 to-brand-700 mt-0.5 grid size-6 shrink-0 place-items-center rounded-full bg-gradient-to-br text-white"
        aria-hidden
      >
        <Sparkles className="size-3" />
      </span>
      <div className="bg-muted/70 flex max-w-[calc(100%-2rem)] min-w-0 flex-col gap-1.5 rounded-2xl rounded-tl-md px-3 py-2 text-xs leading-relaxed">
        {children}
      </div>
    </div>
  )
}

function TypingDots() {
  return (
    <span className="flex gap-0.5" aria-hidden>
      {[0, 150, 300].map((delay) => (
        <span
          key={delay}
          className="bg-muted-foreground/70 size-1.5 animate-bounce rounded-full"
          style={{ animationDelay: `${delay}ms` }}
        />
      ))}
    </span>
  )
}

function stageLabel(run: AiRun): string | null {
  if (run.status === 'starting') return messages.ai.stages.queued
  if (!run.stage) return null
  if (run.stage === 'repairing') return messages.ai.stages.repairing(run.attempt ?? 1)
  return messages.ai.stages[run.stage]
}

/** The answer to the run this panel is following, as it unfolds. */
function LiveAnswer({ run, changes, onRetry }: { run: AiRun; changes: ReactNode; onRetry: () => void }) {
  const running = run.status === 'starting' || run.status === 'running'
  const lintCount = run.error?.lintErrors?.length ?? 0
  return (
    <div
      role="status"
      aria-live="polite"
      data-testid="ai-progress"
      data-status={run.status}
      data-stage={run.stage ?? ''}
      className="flex flex-col gap-1.5"
    >
      {running && (
        <span className="flex items-center gap-2">
          <TypingDots />
          <span className="text-muted-foreground">{stageLabel(run)}</span>
        </span>
      )}
      {run.status === 'succeeded' && <p>{chat.doneSummary(run.changeSet.length)}</p>}
      {run.status === 'cancelled' && <p className="text-muted-foreground">{messages.ai.stages.cancelled}</p>}
      {run.status === 'failed' && <p className="font-medium">{messages.ai.stages.failed}</p>}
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
        <Button size="sm" variant="outline" className="h-7 self-start text-xs" data-testid="ai-retry" onClick={onRetry}>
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
      <span className="text-muted-foreground flex items-center gap-1.5">
        <Loader2 className="size-3.5 animate-spin" aria-hidden />
        {chat.running}
      </span>
    )
  }
  if (status === 'succeeded') {
    return (
      <>
        <p>{chat.doneSummary(turn.batch?.changeSet.length ?? 0)}</p>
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
}: {
  turn: Turn
  onUndo?: () => void
  undoing: boolean
  onRetry: (turn: Turn) => void
}) {
  const [details, setDetails] = useState(false)
  const changes = turn.batch ? (
    <ChangeList batch={turn.batch} changes={turn.batch.changeSet} onUndo={onUndo} undoing={undoing} />
  ) : turn.live && turn.live.changeSet.length > 0 ? (
    <ChangeList batch={null} changes={turn.live.changeSet} undoing={undoing} />
  ) : null

  return (
    <li className="flex flex-col gap-2" data-testid="ai-turn" data-job-id={turn.jobId ?? ''}>
      <UserBubble turn={turn} />
      <AssistantBubble>
        {turn.live ? (
          <LiveAnswer run={turn.live} changes={changes} onRetry={() => onRetry(turn)} />
        ) : (
          <StoredAnswer turn={turn} changes={changes} />
        )}
        {turn.jobId && turn.job && (
          <>
            <button
              type="button"
              className="text-muted-foreground hover:text-foreground flex items-center gap-0.5 self-start text-[11px]"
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
              <div className="border-t pt-2 text-[11px]">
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
      <p className="text-muted-foreground flex items-center gap-2 text-[10px]">
        <span className="bg-border h-px flex-1" />
        {chat.memberRan(who, formatTime(note.at))}
        <span className="bg-border h-px flex-1" />
      </p>
      <AssistantBubble>
        <p>{chat.doneSummary(note.batch.changeSet.length)}</p>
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
}

function ChangeList({ batch, changes, onUndo, undoing }: ChangeListProps) {
  const [expanded, setExpanded] = useState(false)
  const [confirming, setConfirming] = useState(false)
  if (changes.length === 0 && !onUndo) return null
  const shown = expanded ? changes : changes.slice(0, VISIBLE_CHANGES)
  const hidden = changes.length - shown.length

  return (
    <div
      className="flex flex-col gap-1"
      data-testid={batch ? 'ai-batch' : 'ai-run-changes'}
      data-job-id={batch?.jobId ?? ''}
    >
      {changes.length > 0 && (
        <ul className="bg-background/70 flex flex-col gap-0.5 rounded-lg border px-2 py-1.5">
          {shown.map((change, index) => (
            <li
              key={`${change.diagramId}:${change.ref}:${change.op}:${index}`}
              data-testid="ai-change"
              data-op={change.op}
              data-kind={change.kind}
              data-ref={change.ref}
              data-diagram={change.diagram}
              // The sign is drawn by CSS: the row's text stays the sentence itself.
              className={cn('flex gap-1.5 break-words before:w-2 before:shrink-0', OP_SIGN[change.op])}
            >
              {changeMessage(change)}
            </li>
          ))}
          {(hidden > 0 || expanded) && (
            <li>
              <Button
                variant="link"
                size="sm"
                className="h-auto p-0 text-[11px]"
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
        <div className="flex flex-wrap items-center gap-2">
          {confirming ? (
            <>
              <p>{messages.ai.undoConfirm}</p>
              <Button
                size="sm"
                variant="destructive"
                className="h-7 text-xs"
                disabled={undoing}
                data-testid="ai-undo-confirm"
                onClick={() => {
                  setConfirming(false)
                  onUndo()
                }}
              >
                {messages.ai.undo}
              </Button>
              <Button size="sm" variant="ghost" className="h-7 text-xs" onClick={() => setConfirming(false)}>
                {messages.ai.cancel}
              </Button>
            </>
          ) : (
            <Button
              size="sm"
              variant="outline"
              className="h-7 text-xs"
              disabled={undoing}
              data-testid="ai-undo"
              onClick={() => setConfirming(true)}
            >
              <RotateCcw /> {messages.ai.undo}
            </Button>
          )}
        </div>
      )}
    </div>
  )
}
