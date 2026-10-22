import { screen, within } from '@testing-library/react'
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from 'vitest'
import { messages } from '@/messages/vi'
import { fakeApi, json, type Route } from '@/test/fake-api'
import { renderRoutes } from '@/test/render'
import { AdminPage } from './AdminPage'

const ADMIN = {
  id: 'a0000000-0000-4000-8000-000000000001',
  email: 'admin@uml.local',
  displayName: 'Admin',
  roles: ['ADMIN'],
}
const USER = { ...ADMIN, id: 'u0000000-0000-4000-8000-000000000002', roles: ['USER'] }
const HEAVY = 'b1111111-2222-4333-8444-555555555555'
const LIGHT = 'c2222222-3333-4444-8555-666666666666'
const OVERVIEW = 'GET /api/stats/admin/overview?from=2026-09-23&to=2026-10-22'
const zeros = { requests: 0, tokensIn: 0, tokensOut: 0, costUsd: 0, notionalCostUsd: 0, errors: 0 }

const calls = (model: string | null, over: object = {}) => ({
  model,
  calls: 10,
  tokensIn: 0,
  tokensOut: 0,
  errorRate: 0.1,
  repairRate: 0.2,
  fallbackRate: 0,
  cacheHitRate: null,
  latencySamples: 9,
  latencyP50Ms: 82_800,
  latencyP95Ms: 177_600,
  ...over,
})

const overview = {
  from: '2026-09-23',
  to: '2026-10-22',
  zone: 'Asia/Ho_Chi_Minh',
  totals: { ...zeros, requests: 14, tokensIn: 40_000, tokensOut: 25_000, activeUsers: 2 },
  allModels: calls(null, { calls: 14 }),
  byModel: [
    calls('ollama_chat/uml-qwen3-8b'),
    calls('gemini/gemini-2.5-flash', { calls: 4, latencySamples: 4, latencyP50Ms: 4100, latencyP95Ms: 6900 }),
  ],
  topUsers: [
    { ...zeros, userId: HEAVY, requests: 12, tokensIn: 39_000, tokensOut: 24_000, errors: 1 },
    { ...zeros, userId: LIGHT, requests: 2, tokensIn: 1000, tokensOut: 1000 },
  ],
  jobs: { finished: 5, succeeded: 4, failed: 1, cancelled: 0, repaired: 2, failureRate: 0.2, repairedRate: 0.4 },
}

const quotaOf = (userId: string, limit: number, overridden: boolean) => ({
  userId,
  used: 63_000,
  limit,
  remaining: Math.max(0, limit - 63_000),
  defaultLimit: 200_000,
  overridden,
  resetsAt: '2026-10-22T17:00:00Z',
})

function session(user: typeof ADMIN): Record<string, Route> {
  return {
    'POST /api/auth/refresh': () => json({ accessToken: 'token', expiresIn: 900 }),
    'GET /api/auth/me': () => json(user),
  }
}

const routes = [{ path: '/admin', element: <AdminPage /> }]

// The dashboard is lazy and carries the charting library: importing it cold takes seconds on a busy machine, which
// would count against the first test rather than against anything it checks.
beforeAll(async () => {
  await import('@/features/stats/AdminDashboard')
}, 60_000)

beforeEach(() => {
  vi.useFakeTimers({ toFake: ['Date'] })
  vi.setSystemTime(new Date('2026-10-22T10:00:00Z'))
})

afterEach(() => {
  vi.useRealTimers()
  vi.unstubAllGlobals()
})

describe('AdminPage', () => {
  it('shows the KPIs, keeping a rate over nothing as a dash', async () => {
    fakeApi({
      ...session(ADMIN),
      [OVERVIEW]: () => json(overview),
      'GET /api/stats/admin/quotas': () => json({ defaultLimit: 200_000, overrides: [] }),
    })
    renderRoutes(routes, '/admin')

    expect(await screen.findByTestId('kpi-tokens-value')).toHaveTextContent('65.000')
    expect(screen.getByTestId('kpi-requests-value')).toHaveTextContent('14')
    expect(screen.getByTestId('kpi-users-value')).toHaveTextContent('2')
    expect(screen.getByTestId('kpi-p50-value')).toHaveTextContent('82,8 giây')
    expect(screen.getByTestId('kpi-p95-value')).toHaveTextContent('177,6 giây')
    expect(screen.getByTestId('kpi-error-rate-value')).toHaveTextContent('10%')
    expect(screen.getByTestId('kpi-job-failures-value')).toHaveTextContent('20%')
    expect(screen.getByTestId('kpi-job-failures')).toHaveTextContent('trên 5 lượt kết thúc')
    expect(screen.getByTestId('kpi-cache-rate-value')).toHaveTextContent('—')
    expect(screen.getByTestId('nav-admin')).toBeInTheDocument()
  })

  it('lists p50 and p95 per model, busiest first', async () => {
    fakeApi({
      ...session(ADMIN),
      [OVERVIEW]: () => json(overview),
      'GET /api/stats/admin/quotas': () => json({ defaultLimit: 200_000, overrides: [] }),
    })
    renderRoutes(routes, '/admin')

    const rows = within(await screen.findByTestId('latency-table'))
      .getAllByRole('row')
      .slice(1)
    expect(rows.map((row) => row.textContent)).toEqual([
      'ollama_chat/uml-qwen3-8b82,8177,6910',
      'gemini/gemini-2.5-flash4,16,944',
    ])
  })

  it('ranks the top users with the limit each is held to, and edits one from the table', async () => {
    let saved: unknown
    const api = fakeApi({
      ...session(ADMIN),
      [OVERVIEW]: () => json(overview),
      'GET /api/stats/admin/quotas': () =>
        json({ defaultLimit: 200_000, overrides: saved ? [{ userId: HEAVY, dailyTokenLimit: 0 }] : [] }),
      [`GET /api/stats/admin/quotas/${HEAVY}`]: () => json(quotaOf(HEAVY, 200_000, false)),
      [`PUT /api/stats/admin/quotas/${HEAVY}`]: ({ body }) => {
        saved = body
        return json(quotaOf(HEAVY, 0, true))
      },
    })
    const { user } = renderRoutes(routes, '/admin')

    const rows = await screen.findAllByTestId('top-user')
    expect(rows.map((row) => row.getAttribute('data-user-id'))).toEqual([HEAVY, LIGHT])
    expect(within(rows[0]!).getByTestId('top-user-limit')).toHaveTextContent('200.000')

    await user.click(within(rows[0]!).getByTestId('top-user-edit'))
    expect(screen.getByTestId('quota-user-id')).toHaveValue(HEAVY)
    expect(await screen.findByTestId('quota-current')).toHaveTextContent(
      'Hôm nay đã dùng 63.000 / 200.000 token · đang theo mặc định',
    )
    expect(screen.getByTestId('quota-reset')).toBeDisabled()

    await user.type(screen.getByTestId('quota-limit'), '0')
    await user.click(screen.getByTestId('quota-save'))

    expect(await screen.findByText(messages.stats.editor.saved)).toBeInTheDocument()
    expect(saved).toEqual({ dailyTokenLimit: 0 })
    expect(screen.getByTestId('quota-current')).toHaveAttribute('data-limit', '0')
    expect(screen.getByTestId('quota-reset')).toBeEnabled()
    // The overrides are asked again, so the table shows the new limit as the user's own.
    await vi.waitFor(() => expect(api.calledWith('GET /api/stats/admin/quotas')).toBe(2))
    expect(within((await screen.findAllByTestId('top-user'))[0]!).getByTestId('top-user-limit')).toHaveTextContent(
      `0(${messages.stats.admin.ownLimit})`,
    )
  })

  it('puts a user back on the default limit', async () => {
    let cleared = false
    fakeApi({
      ...session(ADMIN),
      [OVERVIEW]: () => json(overview),
      'GET /api/stats/admin/quotas': () =>
        json({ defaultLimit: 200_000, overrides: cleared ? [] : [{ userId: LIGHT, dailyTokenLimit: 5000 }] }),
      [`GET /api/stats/admin/quotas/${LIGHT}`]: () => json(quotaOf(LIGHT, 5000, true)),
      [`DELETE /api/stats/admin/quotas/${LIGHT}`]: () => {
        cleared = true
        return json(quotaOf(LIGHT, 200_000, false))
      },
    })
    const { user } = renderRoutes(routes, '/admin')

    // Picked from the list of overrides this time.
    await user.click(await screen.findByRole('button', { name: /c2222222 · 5\.000/ }))
    expect(await screen.findByTestId('quota-current')).toHaveTextContent('đang có hạn mức riêng')
    await user.click(screen.getByTestId('quota-reset'))

    expect(await screen.findByText(messages.stats.editor.cleared)).toBeInTheDocument()
    expect(screen.getByTestId('quota-current')).toHaveTextContent('đang theo mặc định')
    expect(await screen.findByText(messages.stats.editor.overridesEmpty)).toBeInTheDocument()
  })

  it('refuses an id that is not a UUID and a limit that is not a whole number in range', async () => {
    const api = fakeApi({
      ...session(ADMIN),
      [OVERVIEW]: () => json(overview),
      'GET /api/stats/admin/quotas': () => json({ defaultLimit: 200_000, overrides: [] }),
    })
    const { user } = renderRoutes(routes, '/admin')
    await screen.findByTestId('quota-editor')

    await user.type(screen.getByTestId('quota-user-id'), 'not-an-id')
    await user.type(screen.getByTestId('quota-limit'), '-5')
    expect(screen.getByText(messages.stats.editor.userIdInvalid)).toBeInTheDocument()
    expect(screen.getByText(messages.stats.editor.limitInvalid('1.000.000.000'))).toBeInTheDocument()
    expect(screen.getByTestId('quota-save')).toBeDisabled()

    await user.clear(screen.getByTestId('quota-limit'))
    await user.type(screen.getByTestId('quota-limit'), '1000000001')
    expect(screen.getByTestId('quota-save')).toBeDisabled()
    expect(api.seen.some((call) => call.includes('/quotas/not-an-id'))).toBe(false)
  })

  it('keeps everyone else out without asking the service', async () => {
    const api = fakeApi(session(USER))
    renderRoutes(routes, '/admin')

    expect(await screen.findByTestId('admin-forbidden')).toHaveTextContent(messages.stats.forbidden)
    expect(screen.queryByTestId('nav-admin')).not.toBeInTheDocument()
    expect(api.seen.some((call) => call.includes('/stats/'))).toBe(false)
  })
})
