import type { DiagramInfo } from '@uml/diagram-core'
import { ArrowUp, Check, Pencil, Sparkles, Square } from 'lucide-react'
import { useEffect, useId, useRef, type KeyboardEvent, type ReactNode } from 'react'
import { cn } from 'cn'
import { messages } from '@/messages'
import { Button } from '@/shared/ui/button'
import { Segmented } from '@/shared/ui/segmented'
import { Spinner } from '@/shared/ui/spinner'
import { CHOICE, choiceTone } from './choice-style'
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

/** One line of the request's options: what is being chosen, then the choices. */
function Option({ label, children }: { label: string; children: ReactNode }) {
  const id = useId()
  return (
    <div role="group" aria-labelledby={id} className="flex min-h-7 flex-wrap items-center justify-between gap-2">
      <span id={id} className="text-muted-foreground shrink-0 text-xs">
        {label}
      </span>
      <div className="flex min-w-0 items-center gap-1">{children}</div>
    </div>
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

  return (
    <div className="flex shrink-0 flex-col gap-2">
      {confirming && <ConfirmReplace onConfirm={onConfirm} onDismiss={onDismissConfirm} />}
      <form
        data-testid="ai-composer"
        data-task={task}
        className="flex flex-col gap-2"
        onSubmit={(event) => {
          event.preventDefault()
          submit()
        }}
      >
        <Segmented
          label={chat.modeLabel}
          value={task}
          disabled={busy}
          className="flex w-full"
          options={[
            { value: 'generate', label: chat.modeGenerate, icon: Sparkles, testId: 'ai-mode-generate' },
            {
              value: 'edit',
              label: chat.modeEdit,
              icon: Pencil,
              disabled: !activeDiagram,
              testId: 'ai-mode-edit',
            },
          ]}
          onChange={(value) => {
            onTaskChange(value)
            if (confirming) onDismissConfirm()
          }}
        />
        <div className="bg-card border-input focus-within:border-ai focus-within:ring-ai/25 flex flex-col rounded-xl border shadow-xs transition-shadow duration-150 focus-within:ring-3">
          <textarea
            ref={input}
            rows={3}
            value={text}
            disabled={busy}
            aria-label={placeholder}
            aria-invalid={tooLong}
            aria-describedby={writerHint ? hintId : undefined}
            placeholder={placeholder}
            data-testid="ai-input"
            className="placeholder:text-muted-foreground field-sizing-content max-h-[min(24vh,13rem)] min-h-20 w-full resize-none bg-transparent px-3 pt-2.5 pb-1 text-sm leading-relaxed outline-none disabled:opacity-60"
            onChange={(event) => {
              onTextChange(event.target.value)
              if (confirming) onDismissConfirm()
            }}
            onKeyDown={onKeyDown}
          />
          <div className="mx-2 flex items-center justify-between gap-2 border-t py-2">
            {task === 'generate' ? (
              <div role="group" aria-label={chat.targetsLabel} className="flex items-center gap-1.5">
                {(['usecase', 'class'] as const).map((kind) => (
                  <button
                    key={kind}
                    type="button"
                    aria-pressed={targets[kind]}
                    disabled={busy}
                    data-testid={`ai-target-${kind}`}
                    className={cn(CHOICE, choiceTone(targets[kind]))}
                    onClick={() => {
                      onTargetsChange({ ...targets, [kind]: !targets[kind] })
                      if (confirming) onDismissConfirm()
                    }}
                  >
                    {targets[kind] && <Check aria-hidden className="size-3" />}
                    {kind === 'usecase' ? messages.ai.targetUsecase : messages.ai.targetClass}
                  </button>
                ))}
              </div>
            ) : (
              <span
                className={cn('min-w-0 truncate text-[11px]', tooLong ? 'text-destructive' : 'text-muted-foreground')}
              >
                {text.length > MAX_PROMPT_CHARS * 0.8 ? (
                  <span className="tabular-nums">{messages.ai.characters(text.length, MAX_PROMPT_CHARS)}</span>
                ) : (
                  chat.sendHint
                )}
              </span>
            )}
            {busy ? (
              cancellable ? (
                <Button
                  type="button"
                  size="sm"
                  variant="outline"
                  aria-label={stopLabel}
                  title={stopLabel}
                  data-testid="ai-cancel"
                  onClick={onCancel}
                >
                  <Square className="size-2.5 fill-current" /> {chat.stopShort}
                </Button>
              ) : (
                <Button type="button" size="icon-sm" variant="ai" disabled aria-label={chat.send}>
                  <Spinner />
                </Button>
              )
            ) : (
              <Button
                type="submit"
                size="icon"
                variant="ai"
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
        {task === 'generate' && text.length > MAX_PROMPT_CHARS * 0.8 && (
          <span
            className={cn('text-right text-xs tabular-nums', tooLong ? 'text-destructive' : 'text-muted-foreground')}
          >
            {messages.ai.characters(text.length, MAX_PROMPT_CHARS)}
          </span>
        )}
        {task === 'generate' ? (
          <div className="flex flex-col gap-1" data-testid="ai-generate-options">
            <Option label={chat.placementLabel}>
              {(['replace', 'new-tabs'] as const).map((value) => (
                <button
                  key={value}
                  type="button"
                  aria-pressed={placement === value}
                  disabled={busy}
                  data-testid={`ai-placement-${value}`}
                  className={cn(CHOICE, choiceTone(placement === value))}
                  onClick={() => {
                    onPlacementChange(value)
                    if (confirming) onDismissConfirm()
                  }}
                >
                  {value === 'replace' ? chat.placementReplace : chat.placementNewTabs}
                </button>
              ))}
            </Option>
          </div>
        ) : (
          activeDiagram && (
            <p className="text-muted-foreground truncate text-xs" title={activeDiagram.name}>
              {chat.editing(activeDiagram.name)}
            </p>
          )
        )}
      </form>
      {/* Only the way out shows; what the writer will do is the input's description, read by a screen reader. */}
      {writerHint && (
        <div className="flex items-center" data-testid="ai-writer-hint">
          <span id={hintId} className="sr-only">
            {messages.ai.writer.shortHint}
          </span>
          <Button
            type="button"
            variant="link"
            size="sm"
            className="text-ai-text h-auto p-0 text-xs"
            disabled={!ready}
            title={messages.ai.writer.shortHint}
            data-testid="ai-direct"
            onClick={() => ready && onGenerateDirect(prompt)}
          >
            <Sparkles className="size-3" aria-hidden />
            {messages.ai.writer.direct}
          </Button>
        </div>
      )}
    </div>
  )
}

function ConfirmReplace({ onConfirm, onDismiss }: { onConfirm: () => void; onDismiss: () => void }) {
  const yes = useRef<HTMLButtonElement>(null)
  // It may follow a click elsewhere in the panel (a drafted text approved): the question takes the focus.
  useEffect(() => yes.current?.focus(), [])
  return (
    <div
      className="border-warning/40 bg-warning/10 flex flex-col gap-2.5 rounded-lg border p-3"
      data-testid="ai-confirm-replace"
      role="alertdialog"
      aria-label={messages.ai.confirmReplace}
    >
      <p className="text-xs leading-relaxed">{messages.ai.confirmReplace}</p>
      <div className="flex gap-2">
        <Button ref={yes} size="sm" variant="ai" data-testid="ai-confirm-replace-yes" type="button" onClick={onConfirm}>
          {messages.ai.generate}
        </Button>
        <Button size="sm" variant="ghost" type="button" onClick={onDismiss}>
          {messages.ai.cancel}
        </Button>
      </div>
    </div>
  )
}
