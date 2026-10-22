import type { ReactNode } from 'react'
import { messages } from '@/messages/vi'
import { Button } from '@/shared/ui/button'
import { RANGE_OPTIONS, type RangeDays } from './helpers'

export function RangePicker({ value, onChange }: { value: RangeDays; onChange: (days: RangeDays) => void }) {
  return (
    <div role="group" aria-label={messages.stats.range} className="flex gap-1" data-testid="stats-range">
      {RANGE_OPTIONS.map((days) => (
        <Button
          key={days}
          size="sm"
          variant={days === value ? 'secondary' : 'ghost'}
          aria-pressed={days === value}
          onClick={() => onChange(days)}
        >
          {messages.stats.rangeDays(days)}
        </Button>
      ))}
    </div>
  )
}

/** One headline number with its label, and a line of context under it when there is one. */
export function StatTile({
  label,
  value,
  hint,
  testId,
}: {
  label: string
  value: string
  hint?: string
  testId?: string
}) {
  return (
    <div className="flex flex-col gap-1 rounded-lg border p-3" data-testid={testId}>
      <span className="text-muted-foreground text-xs">{label}</span>
      <span className="text-xl font-semibold tabular-nums" data-testid={testId ? `${testId}-value` : undefined}>
        {value}
      </span>
      {hint !== undefined && <span className="text-muted-foreground text-xs">{hint}</span>}
    </div>
  )
}

/** A titled section of a dashboard. */
export function Panel({
  title,
  description,
  actions,
  children,
  testId,
}: {
  title: string
  description?: string
  actions?: ReactNode
  children: ReactNode
  testId?: string
}) {
  return (
    <section aria-label={title} className="flex flex-col gap-3 rounded-xl border p-4" data-testid={testId}>
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="flex flex-col gap-0.5">
          <h2 className="text-sm font-semibold">{title}</h2>
          {description !== undefined && <p className="text-muted-foreground text-xs">{description}</p>}
        </div>
        {actions}
      </div>
      {children}
    </section>
  )
}

/**
 * The numbers behind a chart, folded under it: what a screen reader reads instead of the drawing, and what anyone can
 * copy from.
 */
export function TableView({ children }: { children: ReactNode }) {
  return (
    <details className="text-xs">
      <summary className="text-muted-foreground cursor-pointer select-none">{messages.stats.tableView}</summary>
      <div className="mt-2 max-h-64 overflow-auto">{children}</div>
    </details>
  )
}

/** The failure of a dashboard query, with a way to ask again. */
export function LoadFailed({ message, onRetry }: { message: string; onRetry: () => void }) {
  return (
    <div role="alert" className="flex flex-col items-start gap-2">
      <p className="text-destructive text-sm">{message}</p>
      <Button variant="outline" size="sm" onClick={onRetry}>
        {messages.stats.retry}
      </Button>
    </div>
  )
}
