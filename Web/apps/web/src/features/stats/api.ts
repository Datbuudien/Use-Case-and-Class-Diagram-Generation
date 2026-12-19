import { z } from 'zod'
import { api } from '@/shared/api/http'

// Bodies of the stats service (see StatsDtos on the server). Days are ISO dates in the zone the answer names
// (Asia/Ho_Chi_Minh), instants are UTC. Rates are fractions between 0 and 1, null when there was nothing to divide by;
// latencies are null when no answered call was measured. Money arrives as a JSON number (BigDecimal).

const TotalsSchema = z.object({
  requests: z.number(),
  tokensIn: z.number(),
  tokensOut: z.number(),
  costUsd: z.number(),
  notionalCostUsd: z.number(),
  errors: z.number(),
})
export type UsageTotals = z.infer<typeof TotalsSchema>

const UsagePointSchema = TotalsSchema.extend({ period: z.string() })
export type UsagePoint = z.infer<typeof UsagePointSchema>

export const UsageSchema = z.object({
  granularity: z.enum(['day', 'week', 'month']),
  from: z.string(),
  to: z.string(),
  zone: z.string(),
  totals: TotalsSchema,
  points: z.array(UsagePointSchema),
})
export type Usage = z.infer<typeof UsageSchema>

/** The email of an account as the auth service names it; null when it could not be asked or the account is gone. */
const EmailSchema = z.string().nullable().optional()

export const QuotaSchema = z.object({
  userId: z.string(),
  email: EmailSchema,
  used: z.number(),
  limit: z.number(),
  remaining: z.number(),
  defaultLimit: z.number(),
  /** An administrator set this user's limit; otherwise it is the default. */
  overridden: z.boolean(),
  /** The next midnight in Vietnam, when today's counter stops counting. */
  resetsAt: z.string(),
})
export type Quota = z.infer<typeof QuotaSchema>

const CallStatsSchema = z.object({
  /** Null for the line that covers every model. */
  model: z.string().nullable(),
  calls: z.number(),
  tokensIn: z.number(),
  tokensOut: z.number(),
  errorRate: z.number().nullable(),
  repairRate: z.number().nullable(),
  fallbackRate: z.number().nullable(),
  cacheHitRate: z.number().nullable(),
  /** Calls the percentiles come from: answered (status ok), not from the cache. */
  latencySamples: z.number(),
  latencyP50Ms: z.number().nullable(),
  latencyP95Ms: z.number().nullable(),
})
export type CallStats = z.infer<typeof CallStatsSchema>

const UserUsageSchema = TotalsSchema.extend({ userId: z.string(), email: EmailSchema })
export type UserUsage = z.infer<typeof UserUsageSchema>

export const OverviewSchema = z.object({
  from: z.string(),
  to: z.string(),
  zone: z.string(),
  totals: TotalsSchema.extend({ activeUsers: z.number() }),
  allModels: CallStatsSchema,
  byModel: z.array(CallStatsSchema),
  /** Most tokens first. */
  topUsers: z.array(UserUsageSchema),
  jobs: z.object({
    finished: z.number(),
    succeeded: z.number(),
    failed: z.number(),
    cancelled: z.number(),
    repaired: z.number(),
    failureRate: z.number().nullable(),
    repairedRate: z.number().nullable(),
  }),
})
export type Overview = z.infer<typeof OverviewSchema>

export const QuotaLimitsSchema = z.object({
  defaultLimit: z.number(),
  overrides: z.array(z.object({ userId: z.string(), email: EmailSchema, dailyTokenLimit: z.number() })),
})
export type QuotaLimits = z.infer<typeof QuotaLimitsSchema>

export const AdminUsersSchema = z.object({
  from: z.string(),
  to: z.string(),
  page: z.number(),
  size: z.number(),
  /** Accounts matching the search, over all pages. */
  total: z.number(),
  /** False when the auth service could not be asked: only the accounts with usage are listed, without emails. */
  named: z.boolean(),
  users: z.array(
    z.object({
      userId: z.string(),
      email: EmailSchema,
      requests: z.number(),
      tokensIn: z.number(),
      tokensOut: z.number(),
      errors: z.number(),
      /** The daily limit the account is held to: its own, or the default. */
      limit: z.number(),
      overridden: z.boolean(),
    }),
  ),
})
export type AdminUsers = z.infer<typeof AdminUsersSchema>
export type AdminUser = AdminUsers['users'][number]

/** Rows of the admin user list per page. */
export const USERS_PAGE_SIZE = 20

/** Same bound as the service: tokens in + out per day; 0 stops the user from starting AI jobs. */
export const MAX_DAILY_TOKENS = 1_000_000_000

/** Calendar days, both ends included, as ISO dates in Vietnam. */
export type DayRange = { from: string; to: string }

const rangeQuery = (range: DayRange, extra: Record<string, string> = {}) =>
  new URLSearchParams({ ...extra, from: range.from, to: range.to }).toString()

export const getMyUsage = (range: DayRange): Promise<Usage> =>
  api(`/stats/me/usage?${rangeQuery(range, { granularity: 'day' })}`, UsageSchema)

export const getMyQuota = (): Promise<Quota> => api('/stats/me/quota', QuotaSchema)

export const getOverview = (range: DayRange): Promise<Overview> =>
  api(`/stats/admin/overview?${rangeQuery(range)}`, OverviewSchema)

/** Every account, most tokens in the range first, then by email; `query` keeps those whose email contains it. */
export const getAdminUsers = (range: DayRange, query: string, page: number): Promise<AdminUsers> =>
  api(
    `/stats/admin/users?${rangeQuery(range, { ...(query ? { q: query } : {}), page: String(page), size: String(USERS_PAGE_SIZE) })}`,
    AdminUsersSchema,
  )

export const getQuotaLimits = (): Promise<QuotaLimits> => api('/stats/admin/quotas', QuotaLimitsSchema)

// Quotas are changed by the email of the account: the service looks the account up itself, so there is no lookup step.

export const setQuotaByEmail = (email: string, dailyTokenLimit: number): Promise<Quota> =>
  api('/stats/admin/quota', QuotaSchema, { method: 'PUT', body: JSON.stringify({ email, dailyTokenLimit }) })

export const resetQuotaByEmail = (email: string): Promise<Quota> =>
  api('/stats/admin/quota/reset', QuotaSchema, { method: 'POST', body: JSON.stringify({ email }) })
