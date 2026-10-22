import type { DayRange, Overview, Quota, QuotaLimits, Usage } from './api'

// Pure mappings from the stats service's answers to what the charts, tiles and tables draw. Kept apart from the
// components so the numbers on screen can be tested without rendering an SVG.

/** Vietnam has one offset all year (UTC+7, no daylight saving): the day the services count usage and quota by. */
const VN_OFFSET_MS = 7 * 3600 * 1000
const DAY_MS = 24 * 3600 * 1000

const isoDay = (utcMs: number): string => new Date(utcMs).toISOString().slice(0, 10)

/** The last `days` calendar days in Vietnam, today included. */
export function lastDays(days: number, now = Date.now()): DayRange {
  const today = Date.parse(isoDay(now + VN_OFFSET_MS))
  return { from: isoDay(today - (days - 1) * DAY_MS), to: isoDay(today) }
}

/** "2026-10-22" → "22/10", the label of a day on an axis. */
export const dayLabel = (day: string): string => `${day.slice(8, 10)}/${day.slice(5, 7)}`

export type TokenDay = {
  day: string
  label: string
  tokensIn: number
  tokensOut: number
  total: number
  requests: number
  errors: number
}

/**
 * One bar per day of the report, oldest first. The service already lists empty days as zeros; a day missing anyway
 * is added as zeros rather than skipped, because a categorical axis would otherwise close the gap and draw two
 * distant days side by side.
 */
export function tokensPerDay(usage: Usage): TokenDay[] {
  const byDay = new Map(usage.points.map((point) => [point.period, point]))
  const days: TokenDay[] = []
  const end = Date.parse(usage.to)
  for (let at = Date.parse(usage.from); at <= end; at += DAY_MS) {
    const day = isoDay(at)
    const point = byDay.get(day)
    const tokensIn = point?.tokensIn ?? 0
    const tokensOut = point?.tokensOut ?? 0
    days.push({
      day,
      label: dayLabel(day),
      tokensIn,
      tokensOut,
      total: tokensIn + tokensOut,
      requests: point?.requests ?? 0,
      errors: point?.errors ?? 0,
    })
  }
  return days
}

export type QuotaLevel = 'ok' | 'warning' | 'exceeded'

/** From this share of the limit on, the quota is shown as running out. */
export const QUOTA_WARNING_AT = 0.8

export type QuotaGauge = {
  used: number
  limit: number
  remaining: number
  /** Share of the limit used, clamped to 0..1 for the bar. */
  fraction: number
  level: QuotaLevel
  resetsAt: string
  overridden: boolean
}

/**
 * The quota as a bar. A limit of 0 (an administrator stopped the account) is exhausted, not "0 % used"; usage over
 * the limit — two jobs finishing together may overshoot it — fills the bar without spilling.
 */
export function quotaGauge(quota: Quota): QuotaGauge {
  const fraction = quota.limit <= 0 ? 1 : Math.min(1, Math.max(0, quota.used / quota.limit))
  const exhausted = quota.limit <= 0 || quota.used >= quota.limit
  return {
    used: quota.used,
    limit: quota.limit,
    remaining: Math.max(0, quota.limit - quota.used),
    fraction,
    level: exhausted ? 'exceeded' : fraction >= QUOTA_WARNING_AT ? 'warning' : 'ok',
    resetsAt: quota.resetsAt,
    overridden: quota.overridden,
  }
}

export type ModelLatency = {
  model: string
  /** The model without its LiteLLM provider prefix, for the axis. */
  label: string
  p50: number
  p95: number
  samples: number
  calls: number
}

/** "ollama_chat/uml-qwen3-8b" → "uml-qwen3-8b". */
export const modelLabel = (model: string): string => model.slice(model.lastIndexOf('/') + 1) || model

/**
 * p50/p95 per model, in milliseconds, busiest model first. Only models with measured answers are drawn: a model whose
 * every call failed has no latency, and a zero bar would claim it answers instantly.
 */
export function latencyByModel(overview: Overview): ModelLatency[] {
  return overview.byModel
    .flatMap((row) =>
      row.model !== null && row.latencySamples > 0 && row.latencyP50Ms !== null && row.latencyP95Ms !== null
        ? [
            {
              model: row.model,
              label: modelLabel(row.model),
              p50: row.latencyP50Ms,
              p95: row.latencyP95Ms,
              samples: row.latencySamples,
              calls: row.calls,
            },
          ]
        : [],
    )
    .sort((a, b) => b.calls - a.calls || a.model.localeCompare(b.model))
}

export type Kpis = {
  totalTokens: number
  requests: number
  activeUsers: number
  errorRate: number | null
  repairRate: number | null
  fallbackRate: number | null
  cacheHitRate: number | null
  latencyP50Ms: number | null
  latencyP95Ms: number | null
  jobsFinished: number
  jobFailureRate: number | null
}

export function kpis(overview: Overview): Kpis {
  const all = overview.allModels
  return {
    totalTokens: overview.totals.tokensIn + overview.totals.tokensOut,
    requests: overview.totals.requests,
    activeUsers: overview.totals.activeUsers,
    errorRate: all.errorRate,
    repairRate: all.repairRate,
    fallbackRate: all.fallbackRate,
    cacheHitRate: all.cacheHitRate,
    latencyP50Ms: all.latencyP50Ms,
    latencyP95Ms: all.latencyP95Ms,
    jobsFinished: overview.jobs.finished,
    jobFailureRate: overview.jobs.failureRate,
  }
}

export type TopUserRow = {
  userId: string
  totalTokens: number
  requests: number
  errors: number
  /** The user's daily limit: their own when an administrator set one, else the default; null until limits load. */
  limit: number | null
  overridden: boolean
}

/** The overview's top users, with the daily limit each of them is held to. */
export function topUserRows(overview: Overview, limits: QuotaLimits | undefined): TopUserRow[] {
  const own = new Map(limits?.overrides.map((entry) => [entry.userId, entry.dailyTokenLimit]))
  return overview.topUsers.map((user) => {
    const override = own.get(user.userId)
    return {
      userId: user.userId,
      totalTokens: user.tokensIn + user.tokensOut,
      requests: user.requests,
      errors: user.errors,
      limit: override ?? limits?.defaultLimit ?? null,
      overridden: override !== undefined,
    }
  })
}
