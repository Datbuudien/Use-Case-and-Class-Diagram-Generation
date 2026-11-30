import type { DiagramInfo } from '@uml/diagram-core'
import { ArrowUp, Eye, Loader2, Pencil, Sparkles, Square } from 'lucide-react'
import { useEffect, useId, useRef, type KeyboardEvent, type ReactNode } from 'react'
import { cn } from 'cn'
import { messages } from '@/messages'
import { Button } from '@/shared/ui/button'
import { chosenTargets, type GenerateTargets, type Placement } from './generate-plan'
import type { Task } from './thread'

const chat = messages.ai.chat

/** Same limit as the AI service: a longer text is refused there, never cut. */
export const MAX_PROMPT_CHARS = 8000

export type AiComposerProps = {
  text: string
  onTextChange: (text: string) => void
  task: Task
  /** The user picked a task; until then the panel chooses from the open diagram. */
  onTaskChange: (task: Task) => void
  activeDiagram?: DiagramInfo
  /** Elements of the open diagram the AI will read when asked to edit it. */
  elementCount: number
  busy: boolean
  /** What runs can still be stopped: a job not yet written into the document, or the requirements writer. */
  cancellable: boolean
  onCancel: () => void
  /** Label of the stop button: a job or the writer. */
  stopLabel?: string
  targets: GenerateTargets
  onTargetsChange: (targets: GenerateTargets) => void
  placement: Placement
  onPlacementChange: (placement: Placement) => void
  /** Generating would overwrite a diagram that has content: the panel asks first, here. */
  confirming: boolean
  onConfirm: () => void
  onDismissConfirm: () => void
  /** Sending this text goes through the requirements writer first (a short request). */
  viaWriter: boolean
  /** Sent in generate mode; the panel decides whether the writer comes first. */
  onGenerate: (prompt: string) => void
  /** "Generate directly": the writer is skipped. */
  onGenerateDirect: (prompt: string) => void
  onEdit: (prompt: string, diagram: DiagramInfo) => void
  /** Changes when the panel puts text in the box for the user to work on (an edited draft): focus moves here. */
  focusRequest?: number
}

function Chip({
  pressed,
  onClick,
  children,
  testId,
  disabled,
}: {
  pressed: boolean
  onClick: () => void
  children: ReactNode
  testId: string
  disabled?: boolean
}) {
  return (
    <button
      type="button"
      aria-pressed={pressed}
      disabled={disabled}
      data-testid={testId}
      onClick={onClick}
      className={cn(
        'flex items-center gap-1 rounded-full border px-2 py-0.5 text-[11px] transition-colors disabled:opacity-50',
        pressed
          ? 'border-brand-500/50 bg-brand-500/10 text-brand-600 dark:text-brand-300'
          : 'text-muted-foreground hover:bg-muted',
      )}
    >
      {children}
    </button>
  )
}

/**
 * One box for every request, as in a chat: Enter sends, Shift+Enter breaks the line. A short request to generate is
 * first rewritten into full requirements (unless the user generates directly); generating asks first when it would
 * overwrite a diagram that has content.
 */
export function AiComposer({
  text,
  onTextChange,
  task,
  onTaskChange,
  activeDiagram,
  elementCount,
  busy,
  cancellable,
  onCancel,
  stopLabel = chat.stop,
  targets,
  onTargetsChange,
  placement,
  onPlacementChange,
  confirming,
  onConfirm,
  onDismissConfirm,
  viaWriter,
  onGenerate,
  onGenerateDirect,
  onEdit,
  focusRequest,
}: AiComposerProps) {
  const input = useRef<HTMLTextAreaElement>(null)
  const hintId = useId()
  const chosen = chosenTargets(targets)
  const prompt = text.trim()
  const tooLong = text.length > MAX_PROMPT_CHARS
  const ready =
    !busy && prompt.length > 0 && !tooLong && (task === 'generate' ? chosen.length > 0 : activeDiagram !== undefined)
  const writerHint = task === 'generate' && viaWriter && prompt.length > 0 && !busy

  useEffect(() => {
    if (focusRequest) input.current?.focus()
  }, [focusRequest])

  const submit = () => {
    if (!ready) return
    if (task === 'edit') onEdit(prompt, activeDiagram!)
    else onGenerate(prompt)
  }

  const onKeyDown = (event: KeyboardEvent<HTMLTextAreaElement>) => {
    // An input method (Vietnamese Telex, for one) confirms its word with Enter: that Enter is not a send.
    if (event.key !== 'Enter' || event.shiftKey || event.nativeEvent.isComposing) return
    event.preventDefault()
    submit()
  }

  const placeholder =
    task === 'generate' ? chat.placeholderGenerate : chat.placeholderEdit[activeDiagram?.type ?? 'usecase']
  const context =
    task === 'edit'
      ? activeDiagram
        ? chat.contextEdit(activeDiagram.name, elementCount)
        : chat.noDiagram
      : chat.contextGenerate(
          chosen
            .map((kind) => (kind === 'usecase' ? messages.ai.targetUsecase : messages.ai.targetClass))
            .join(' + ') || '—',
          placement === 'replace' ? chat.placementReplace : chat.placementNewTabs,
        )

  return (
    <div className="flex shrink-0 flex-col gap-1.5">
      {confirming && <ConfirmReplace onConfirm={onConfirm} onDismiss={onDismissConfirm} />}
      <form
        data-testid="ai-composer"
        data-task={task}
        className="bg-background focus-within:border-brand-500/60 focus-within:ring-brand-500/15 flex flex-col gap-1.5 rounded-2xl border p-2 shadow-sm transition-shadow focus-within:ring-3"
        onSubmit={(event) => {
          event.preventDefault()
          submit()
        }}
      >
        <textarea
          ref={input}
          rows={1}
          value={text}
          disabled={busy}
          aria-label={placeholder}
          aria-invalid={tooLong}
          aria-describedby={writerHint ? hintId : undefined}
          placeholder={placeholder}
          data-testid="ai-input"
          className="placeholder:text-muted-foreground field-sizing-content max-h-40 min-h-9 w-full resize-none bg-transparent px-1.5 py-1 text-xs leading-relaxed outline-none disabled:opacity-60"
          onChange={(event) => {
            onTextChange(event.target.value)
            if (confirming) onDismissConfirm()
          }}
          onKeyDown={onKeyDown}
        />
        {task === 'generate' && (
          <div className="flex flex-wrap items-center gap-1 px-1" data-testid="ai-generate-options">
            {(['usecase', 'class'] as const).map((kind) => (
              <Chip
                key={kind}
                pressed={targets[kind]}
                disabled={busy}
                testId={`ai-target-${kind}`}
                onClick={() => {
                  onTargetsChange({ ...targets, [kind]: !targets[kind] })
                  if (confirming) onDismissConfirm()
                }}
              >
                {kind === 'usecase' ? messages.ai.targetUsecase : messages.ai.targetClass}
              </Chip>
            ))}
            <span className="bg-border mx-0.5 h-3.5 w-px" aria-hidden />
            {(['replace', 'new-tabs'] as const).map((value) => (
              <Chip
                key={value}
                pressed={placement === value}
                disabled={busy}
                testId={`ai-placement-${value}`}
                onClick={() => {
                  onPlacementChange(value)
                  if (confirming) onDismissConfirm()
                }}
              >
                {value === 'replace' ? chat.placementReplace : chat.placementNewTabs}
              </Chip>
            ))}
          </div>
        )}
        <div className="flex items-center justify-between gap-2">
          <div className="bg-muted flex rounded-full p-0.5" role="group" aria-label={chat.modeLabel}>
            {(['generate', 'edit'] as const).map((value) => {
              const Icon = value === 'generate' ? Sparkles : Pencil
              const selected = task === value
              return (
                <button
                  key={value}
                  type="button"
                  aria-pressed={selected}
                  disabled={busy || (value === 'edit' && !activeDiagram)}
                  data-testid={`ai-mode-${value}`}
                  onClick={() => {
                    onTaskChange(value)
                    if (confirming) onDismissConfirm()
                  }}
                  className={cn(
                    'flex items-center gap-1 rounded-full px-2.5 py-1 text-[11px] font-medium transition-colors disabled:opacity-50',
                    selected
                      ? 'bg-background text-foreground shadow-sm'
                      : 'text-muted-foreground hover:text-foreground',
                  )}
                >
                  <Icon className="size-3" aria-hidden />
                  {value === 'generate' ? chat.modeGenerate : chat.modeEdit}
                </button>
              )
            })}
          </div>
          <div className="flex items-center gap-2">
            {text.length > MAX_PROMPT_CHARS * 0.8 && (
              <span className={cn('text-[10px] tabular-nums', tooLong ? 'text-destructive' : 'text-muted-foreground')}>
                {messages.ai.characters(text.length, MAX_PROMPT_CHARS)}
              </span>
            )}
            {busy ? (
              cancellable ? (
                <Button
                  type="button"
                  size="icon-sm"
                  variant="outline"
                  className="rounded-full"
                  aria-label={stopLabel}
                  title={stopLabel}
                  data-testid="ai-cancel"
                  onClick={onCancel}
                >
                  <Square className="size-3 fill-current" />
                </Button>
              ) : (
                <Button type="button" size="icon-sm" className="rounded-full" disabled aria-label={chat.send}>
                  <Loader2 className="animate-spin" />
                </Button>
              )
            ) : (
              <Button
                type="submit"
                size="icon-sm"
                className="rounded-full"
                disabled={!ready}
                aria-label={chat.send}
                title={chat.sendHint}
                data-testid="ai-send"
              >
                <ArrowUp />
              </Button>
            )}
          </div>
        </div>
      </form>
      {writerHint && (
        <div className="flex flex-col items-start gap-0.5 px-1" data-testid="ai-writer-hint">
          <p id={hintId} className="text-muted-foreground text-[10px] leading-snug">
            {messages.ai.writer.shortHint}
          </p>
          <Button
            type="button"
            variant="link"
            size="sm"
            className="h-auto p-0 text-[11px]"
            disabled={!ready}
            data-testid="ai-direct"
            onClick={() => ready && onGenerateDirect(prompt)}
          >
            <Sparkles className="size-3" aria-hidden />
            {messages.ai.writer.direct}
          </Button>
        </div>
      )}
      <p className="text-muted-foreground flex items-center gap-1 px-1 text-[10px]" data-testid="ai-context">
        <Eye className="size-3 shrink-0" aria-hidden />
        <span className="min-w-0 truncate">{context}</span>
      </p>
    </div>
  )
}

function ConfirmReplace({ onConfirm, onDismiss }: { onConfirm: () => void; onDismiss: () => void }) {
  const yes = useRef<HTMLButtonElement>(null)
  // It may follow a click elsewhere in the panel (a drafted text approved): the question takes the focus.
  useEffect(() => yes.current?.focus(), [])
  return (
    <div
      className="flex flex-col gap-2 rounded-xl border border-amber-500/40 bg-amber-500/10 p-2.5"
      data-testid="ai-confirm-replace"
      role="alertdialog"
      aria-label={messages.ai.confirmReplace}
    >
      <p className="text-xs">{messages.ai.confirmReplace}</p>
      <div className="flex gap-2">
        <Button
          ref={yes}
          size="sm"
          className="h-7 text-xs"
          data-testid="ai-confirm-replace-yes"
          type="button"
          onClick={onConfirm}
        >
          {messages.ai.generate}
        </Button>
        <Button size="sm" variant="ghost" className="h-7 text-xs" type="button" onClick={onDismiss}>
          {messages.ai.cancel}
        </Button>
      </div>
    </div>
  )
}
