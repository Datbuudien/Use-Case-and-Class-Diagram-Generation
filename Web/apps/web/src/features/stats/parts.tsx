import type { ReactNode } from 'react'
import { messages } from '@/messages'
import { Segmented } from '@/shared/ui/segmented'
import { Skeleton } from '@/shared/ui/skeleton'
import { ErrorState } from '@/shared/ui/state-view'
import { RANGE_OPTIONS, type RangeDays } from './helpers'

export function RangePicker({ value, onChange }: { value: RangeDays; onChange: (days: RangeDays) => void }) {
  return (
    <Segmented
      label={messages.stats.range}
      value={String(value)}
      options={RANGE_OPTIONS.map((days) => ({ value: String(days), label: messages.stats.rangeDays(days) }))}
      onChange={(picked) => {
        const days = RANGE_OPTIONS.find((option) => String(option) === picked)
        if (days !== undefined) onChange(days)
      }}
    />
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
    <div className="flex min-w-0 flex-col gap-1" data-testid={testId}>
      <span className="text-muted-foreground text-xs">{label}</span>
      <span className="text-lg font-semibold tabular-nums" data-testid={testId ? `${testId}-value` : undefined}>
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
    <section
      aria-label={title}
      className="bg-card flex flex-col gap-4 rounded-lg border p-4 sm:p-5"
      data-testid={testId}
    >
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
  return <ErrorState compact title={message} retryLabel={messages.stats.retry} onRetry={onRetry} />
}

/** Figures on their way: a block of the size they will take. */
export function LoadingBlock({ className }: { className: string }) {
  return (
    <div role="status">
      <span className="sr-only">{messages.app.loading}</span>
      <Skeleton className={className} />
    </div>
  )
}
