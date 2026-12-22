import { cn } from 'cn'
import { AlertTriangle, Ban } from 'lucide-react'
import { messages } from '@/messages'
import { formatInteger } from '@/shared/lib/format-number'
import { formatVietnamTime } from '@/shared/lib/format-date'
import type { QuotaGauge, QuotaLevel } from './chart-data'

const text = messages.stats.quota

const FILL: Record<QuotaLevel, string> = {
  ok: 'bg-[var(--viz-series-1)]',
  warning: 'bg-[var(--viz-warning)]',
  exceeded: 'bg-destructive',
}

type QuotaMeterProps = {
  gauge: QuotaGauge
  className?: string
}

/**
 * Today's quota as a bar with its numbers. The level is said in words and with an icon as well as by the colour of
 * the bar, so it does not rest on colour alone.
 */
export function QuotaMeter({ gauge, className }: QuotaMeterProps) {
  const used = formatInteger(gauge.used)
  const limit = formatInteger(gauge.limit)
  return (
    <div className={cn('flex flex-col gap-1.5', className)} data-testid="quota-meter" data-level={gauge.level}>
      <div className="flex flex-wrap items-baseline justify-between gap-x-3 gap-y-0.5 text-sm">
        <span className="font-medium tabular-nums">{text.usedOf(used, limit)}</span>
        <span className="text-muted-foreground text-xs">{text.resets(formatVietnamTime(gauge.resetsAt))}</span>
      </div>
      <div
        role="meter"
        aria-label={text.label}
        aria-valuemin={0}
        aria-valuemax={gauge.limit}
        aria-valuenow={Math.min(gauge.used, gauge.limit)}
        aria-valuetext={text.usedOf(used, limit)}
        className="bg-secondary h-2 w-full overflow-hidden rounded-full"
      >
        <div
          className={cn('h-full rounded-full transition-[width]', FILL[gauge.level])}
          style={{ width: `${gauge.fraction * 100}%` }}
        />
      </div>
      <div className="text-muted-foreground flex flex-wrap items-center gap-x-3 gap-y-0.5 text-xs">
        {gauge.level === 'ok' ? (
          <span>{text.remaining(formatInteger(gauge.remaining))}</span>
        ) : (
          <span className={cn('flex items-center gap-1', gauge.level === 'exceeded' && 'text-destructive')}>
            {gauge.level === 'exceeded' ? (
              <Ban className="size-3.5" aria-hidden />
            ) : (
              <AlertTriangle className="size-3.5" aria-hidden />
            )}
            {gauge.level === 'exceeded' ? (gauge.limit === 0 ? text.blocked : text.exceeded) : text.warning}
          </span>
        )}
        {gauge.overridden && <span>{text.own}</span>}
      </div>
    </div>
  )
}
