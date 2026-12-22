import { cn } from 'cn'
import { AlertTriangle, Ban } from 'lucide-react'
import { messages } from '@/messages'
import { formatInteger } from '@/shared/lib/format-number'
import { formatVietnamTime } from '@/shared/lib/format-date'
import { quotaGauge } from './chart-data'
import { useMyQuota } from './queries'

const text = messages.stats.quota

/**
 * Today's quota at the top of the AI panel, once it runs low or out; while there is room it says nothing (the usage
 * page has the numbers). Says nothing either when the quota cannot be read — the services still decide on every
 * request, and a failed read is no reason to alarm anyone.
 */
export function QuotaBanner() {
  const quota = useMyQuota()
  if (!quota.data) return null
  const gauge = quotaGauge(quota.data)
  if (gauge.level === 'ok') return null
  const usedOf = text.usedOf(formatInteger(gauge.used), formatInteger(gauge.limit))

  const exceeded = gauge.level === 'exceeded'
  const Icon = exceeded ? Ban : AlertTriangle
  return (
    <div
      role={exceeded ? 'alert' : 'status'}
      data-testid="quota-banner"
      data-level={gauge.level}
      className={cn(
        'flex gap-2 rounded-md border p-2 text-xs',
        exceeded
          ? 'border-destructive/40 bg-destructive/10 text-destructive'
          : 'border-[var(--viz-warning)]/40 bg-[var(--viz-warning)]/10',
      )}
    >
      <Icon className="mt-0.5 size-3.5 shrink-0" aria-hidden />
      <div className="flex flex-col gap-0.5">
        <p className="font-medium">{exceeded ? (gauge.limit === 0 ? text.blocked : text.exceeded) : text.warning}</p>
        <p className="tabular-nums">
          {usedOf} · {text.bannerResets(formatVietnamTime(gauge.resetsAt))}
        </p>
      </div>
    </div>
  )
}
