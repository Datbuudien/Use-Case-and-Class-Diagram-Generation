import { describe, expect, it } from 'vitest'
import type { CallStats, Overview, Quota, Usage } from './api'
import {
  dayLabel,
  kpis,
  lastDays,
  latencyByModel,
  modelLabel,
  quotaGauge,
  tokensPerDay,
  topUserRows,
} from './chart-data'

const zeros = { requests: 0, tokensIn: 0, tokensOut: 0, costUsd: 0, notionalCostUsd: 0, errors: 0 }

const usage = (from: string, to: string, points: Usage['points']): Usage => ({
  granularity: 'day',
  from,
  to,
  zone: 'Asia/Ho_Chi_Minh',
  totals: zeros,
  points,
})

const quota = (used: number, limit: number): Quota => ({
  userId: 'u1',
  used,
  limit,
  remaining: Math.max(0, limit - used),
  defaultLimit: 200_000,
  overridden: false,
  resetsAt: '2026-10-22T17:00:00Z',
})

const calls = (model: string | null, over: Partial<CallStats> = {}): CallStats => ({
  model,
  calls: 10,
  tokensIn: 0,
  tokensOut: 0,
  errorRate: 0,
  repairRate: 0,
  fallbackRate: 0,
  cacheHitRate: 0,
  latencySamples: 10,
  latencyP50Ms: 1000,
  latencyP95Ms: 2000,
  ...over,
})

const overview = (over: Partial<Overview> = {}): Overview => ({
  from: '2026-09-23',
  to: '2026-10-22',
  zone: 'Asia/Ho_Chi_Minh',
  totals: { ...zeros, requests: 12, tokensIn: 3000, tokensOut: 1500, activeUsers: 3 },
  allModels: calls(null, { errorRate: 0.25, repairRate: null, latencyP50Ms: 82_800, latencyP95Ms: 177_600 }),
  byModel: [],
  topUsers: [],
  jobs: { finished: 4, succeeded: 3, failed: 1, cancelled: 0, repaired: 1, failureRate: 0.25, repairedRate: 0.25 },
  ...over,
})

describe('lastDays', () => {
  it('counts calendar days in Vietnam, today included', () => {
    // 2026-10-22 10:00 UTC is 17:00 the same day in Vietnam.
    expect(lastDays(7, Date.parse('2026-10-22T10:00:00Z'))).toEqual({ from: '2026-10-16', to: '2026-10-22' })
  })

  it('is already tomorrow in Vietnam at 23:30 UTC, the same day boundary as the quota', () => {
    expect(lastDays(1, Date.parse('2026-10-22T23:30:00Z'))).toEqual({ from: '2026-10-23', to: '2026-10-23' })
  })

  it('crosses month ends', () => {
    expect(lastDays(3, Date.parse('2026-03-01T05:00:00Z'))).toEqual({ from: '2026-02-27', to: '2026-03-01' })
  })
})

describe('tokensPerDay', () => {
  it('draws one bar per day with input, output and their sum', () => {
    const days = tokensPerDay(
      usage('2026-10-20', '2026-10-21', [
        { ...zeros, period: '2026-10-20', tokensIn: 1830, tokensOut: 1422, requests: 3, errors: 1 },
        { ...zeros, period: '2026-10-21' },
      ]),
    )
    expect(days).toEqual([
      { day: '2026-10-20', label: '20/10', tokensIn: 1830, tokensOut: 1422, total: 3252, requests: 3, errors: 1 },
      { day: '2026-10-21', label: '21/10', tokensIn: 0, tokensOut: 0, total: 0, requests: 0, errors: 0 },
    ])
  })

  it('fills a day the answer left out with zeros, in calendar order', () => {
    const days = tokensPerDay(
      usage('2026-10-30', '2026-11-02', [
        { ...zeros, period: '2026-11-02', tokensIn: 5 },
        { ...zeros, period: '2026-10-30', tokensIn: 7 },
      ]),
    )
    expect(days.map((d) => [d.label, d.tokensIn])).toEqual([
      ['30/10', 7],
      ['31/10', 0],
      ['01/11', 0],
      ['02/11', 5],
    ])
  })

  it('ignores a point outside the range of the report', () => {
    expect(tokensPerDay(usage('2026-10-22', '2026-10-22', [{ ...zeros, period: '2026-10-01', tokensIn: 9 }]))).toEqual([
      { day: '2026-10-22', label: '22/10', tokensIn: 0, tokensOut: 0, total: 0, requests: 0, errors: 0 },
    ])
  })
})

describe('quotaGauge', () => {
  it('is ok below 80 % of the limit', () => {
    expect(quotaGauge(quota(1000, 10_000))).toMatchObject({ fraction: 0.1, remaining: 9000, level: 'ok' })
  })

  it('warns from 80 % on', () => {
    expect(quotaGauge(quota(8000, 10_000)).level).toBe('warning')
    expect(quotaGauge(quota(7999, 10_000)).level).toBe('ok')
  })

  it('is exceeded at the limit, the point where the services refuse new jobs', () => {
    expect(quotaGauge(quota(10_000, 10_000))).toMatchObject({ fraction: 1, remaining: 0, level: 'exceeded' })
  })

  it('fills the bar without spilling when two jobs overshoot the limit', () => {
    expect(quotaGauge(quota(12_500, 10_000))).toMatchObject({ fraction: 1, remaining: 0, level: 'exceeded' })
  })

  it('treats a limit of 0 as an account stopped by an administrator, not as 0 % used', () => {
    expect(quotaGauge(quota(0, 0))).toMatchObject({ fraction: 1, remaining: 0, level: 'exceeded' })
  })
})

describe('latencyByModel', () => {
  it('keeps the model name for the tooltip and drops the provider prefix for the axis', () => {
    expect(modelLabel('ollama_chat/uml-qwen3-8b')).toBe('uml-qwen3-8b')
    expect(modelLabel('gemini/gemini-2.5-flash')).toBe('gemini-2.5-flash')
    expect(modelLabel('uml-default')).toBe('uml-default')
  })

  it('lists measured models, busiest first, with p50 and p95 in milliseconds', () => {
    const rows = latencyByModel(
      overview({
        byModel: [
          calls('gemini/gemini-2.5-flash', { calls: 3, latencySamples: 3, latencyP50Ms: 4100, latencyP95Ms: 6900 }),
          calls('ollama_chat/uml-qwen3-8b', { calls: 40, latencySamples: 38, latencyP50Ms: 82_800 }),
        ],
      }),
    )
    expect(rows).toEqual([
      { model: 'ollama_chat/uml-qwen3-8b', label: 'uml-qwen3-8b', p50: 82_800, p95: 2000, samples: 38, calls: 40 },
      { model: 'gemini/gemini-2.5-flash', label: 'gemini-2.5-flash', p50: 4100, p95: 6900, samples: 3, calls: 3 },
    ])
  })

  it('leaves out a model with no answered call rather than drawing it as instant', () => {
    const rows = latencyByModel(
      overview({
        byModel: [
          calls('ollama_chat/broken', { latencySamples: 0, latencyP50Ms: null, latencyP95Ms: null }),
          calls(null),
        ],
      }),
    )
    expect(rows).toEqual([])
  })
})

describe('kpis', () => {
  it('reads the totals and the rates over all models, keeping a rate over nothing as null', () => {
    expect(kpis(overview())).toEqual({
      totalTokens: 4500,
      requests: 12,
      activeUsers: 3,
      errorRate: 0.25,
      repairRate: null,
      fallbackRate: 0,
      cacheHitRate: 0,
      latencyP50Ms: 82_800,
      latencyP95Ms: 177_600,
      jobsFinished: 4,
      jobFailureRate: 0.25,
    })
  })
})

describe('topUserRows', () => {
  const ranked = overview({
    topUsers: [
      { ...zeros, userId: 'u-a', tokensIn: 900, tokensOut: 100, requests: 4, errors: 1 },
      { ...zeros, userId: 'u-b', tokensIn: 50, tokensOut: 50, requests: 1 },
    ],
  })

  it('shows each user with the limit they are held to: their own, or the default', () => {
    expect(topUserRows(ranked, { defaultLimit: 200_000, overrides: [{ userId: 'u-b', dailyTokenLimit: 0 }] })).toEqual([
      { userId: 'u-a', totalTokens: 1000, requests: 4, errors: 1, limit: 200_000, overridden: false },
      { userId: 'u-b', totalTokens: 100, requests: 1, errors: 0, limit: 0, overridden: true },
    ])
  })

  it('has no limit to show until the limits have loaded', () => {
    expect(topUserRows(ranked, undefined).map((row) => row.limit)).toEqual([null, null])
  })
})

describe('dayLabel', () => {
  it('is day/month', () => {
    expect(dayLabel('2026-01-05')).toBe('05/01')
  })
})
