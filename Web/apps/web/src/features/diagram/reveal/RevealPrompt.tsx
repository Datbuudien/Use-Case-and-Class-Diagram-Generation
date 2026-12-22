import { LayoutGrid, Sparkles } from 'lucide-react'
import { messages } from '@/messages'
import { Button } from '@/shared/ui/button'
import { Spinner } from '@/shared/ui/spinner'
import type { RevealView } from './reveal-plan'

export type RevealPromptProps = {
  view: RevealView | null
  arranging: boolean
  onArrange: () => void
  onKeep: () => void
}

/**
 * The card under the pile of a generated diagram: counts the elements as they drop, then offers to spread them out.
 * Never part of an exported picture.
 */
export function RevealPrompt({ view, arranging, onArrange, onKeep }: RevealPromptProps) {
  if (view === null || (view.phase !== 'dropping' && view.phase !== 'stacked')) return null
  const total = view.order.length
  const ready = view.phase === 'stacked'
  return (
    <div
      data-testid="reveal-prompt"
      data-phase={view.phase}
      className="export-exclude pointer-events-none absolute inset-x-0 bottom-4 z-10 flex justify-center px-4"
    >
      <div
        role="status"
        aria-live="polite"
        className="bg-card animate-in fade-in slide-in-from-bottom-2 pointer-events-auto flex max-w-md flex-col gap-3 rounded-xl border p-4 shadow-md duration-200 motion-reduce:animate-none"
      >
        <div className="flex items-start gap-3">
          <span className="bg-ai-soft text-ai-text grid size-8 shrink-0 place-items-center rounded-lg">
            {ready ? <Sparkles className="size-4" aria-hidden /> : <Spinner className="size-4" />}
          </span>
          <div className="grid gap-0.5">
            <p className="text-sm font-semibold">
              {ready ? messages.reveal.readyTitle(total) : messages.reveal.dropping(view.shown, total)}
            </p>
            <p className="text-muted-foreground text-xs">
              {ready ? messages.reveal.readyHint : messages.reveal.droppingHint}
            </p>
          </div>
        </div>
        <div className="bg-secondary h-1 overflow-hidden rounded-full" aria-hidden>
          <div
            className="bg-ai h-full rounded-full transition-[width] duration-150"
            style={{ width: `${total === 0 ? 0 : (view.shown / total) * 100}%` }}
          />
        </div>
        <div className="flex flex-wrap justify-end gap-2">
          <Button variant="outline" disabled={arranging} onClick={onKeep} data-testid="reveal-keep">
            {messages.reveal.keep}
          </Button>
          <Button loading={arranging} onClick={onArrange} data-testid="reveal-arrange">
            {!arranging && <LayoutGrid />} {messages.diagram.autoLayout}
          </Button>
        </div>
      </div>
    </div>
  )
}
