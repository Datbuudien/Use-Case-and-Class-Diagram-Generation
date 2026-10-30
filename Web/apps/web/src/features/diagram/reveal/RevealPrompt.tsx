import { LayoutGrid, Loader2, Sparkles } from 'lucide-react'
import { messages } from '@/messages/vi'
import { Button } from '@/shared/ui/button'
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
      className="export-exclude pointer-events-none absolute inset-x-0 bottom-6 z-10 flex justify-center px-4"
    >
      <div
        role="status"
        aria-live="polite"
        className="bg-card/95 animate-in fade-in slide-in-from-bottom-4 pointer-events-auto flex max-w-md flex-col gap-3 rounded-2xl border p-4 shadow-xl shadow-slate-900/10 backdrop-blur"
      >
        <div className="flex items-start gap-3">
          <span className="from-brand-500 to-brand-700 grid size-9 shrink-0 place-items-center rounded-full bg-gradient-to-br text-white shadow-sm">
            {ready ? (
              <Sparkles className="size-4" aria-hidden />
            ) : (
              <Loader2 className="size-4 animate-spin" aria-hidden />
            )}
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
        <div className="bg-muted h-1 overflow-hidden rounded-full" aria-hidden>
          <div
            className="bg-brand-500 h-full rounded-full transition-[width] duration-150"
            style={{ width: `${total === 0 ? 0 : (view.shown / total) * 100}%` }}
          />
        </div>
        <div className="flex flex-wrap justify-end gap-2">
          <Button variant="ghost" size="sm" disabled={arranging} onClick={onKeep} data-testid="reveal-keep">
            {messages.reveal.keep}
          </Button>
          <Button size="sm" disabled={arranging} onClick={onArrange} data-testid="reveal-arrange">
            {arranging ? <Loader2 className="animate-spin" /> : <LayoutGrid />} {messages.diagram.autoLayout}
          </Button>
        </div>
      </div>
    </div>
  )
}
