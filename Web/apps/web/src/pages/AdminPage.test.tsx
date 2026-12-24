import { act, fireEvent, screen, within } from '@testing-library/react'
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from 'vitest'
import { messages } from '@/messages'
import { fakeApi, json, problem, type Route } from '@/test/fake-api'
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
const HEAVY_EMAIL = 'heavy@uml.test'
const LIGHT_EMAIL = 'light@uml.test'
const OVERVIEW = 'GET /api/stats/admin/overview?from=2026-09-23&to=2026-10-22'
const IDLE = 'd3333333-4444-4555-8666-777777777777'
const IDLE_EMAIL = 'idle@uml.test'
const usersKey = (page = 0, q = '') =>
  `GET /api/stats/admin/users?${q ? `q=${encodeURIComponent(q)}&` : ''}page=${page}&size=20&from=2026-09-23&to=2026-10-22`
const row = (userId: string, email: string | null, tokens: number, limit = 200_000, overridden = false) => ({
  userId,
  email,
  requests: tokens > 0 ? 3 : 0,
  tokensIn: tokens,
  tokensOut: 0,
  errors: 0,
  limit,
  overridden,
})
const usersPage = (users: ReturnType<typeof row>[], { total = users.length, page = 0, named = true } = {}) =>
  json({ from: '2026-09-23', to: '2026-10-22', page, size: 20, total, named, users })
/** Every account: two who used the AI (one the auth service could not name), one who never did. */
const EVERYONE = [row(HEAVY, HEAVY_EMAIL, 63_000), row(LIGHT, null, 2000), row(IDLE, IDLE_EMAIL, 0)]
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
    { ...zeros, userId: HEAVY, email: HEAVY_EMAIL, requests: 12, tokensIn: 39_000, tokensOut: 24_000, errors: 1 },
    // The auth service could not name this one: the row falls back to the start of the id, with nothing to edit by.
    { ...zeros, userId: LIGHT, email: null, requests: 2, tokensIn: 1000, tokensOut: 1000 },
  ],
  jobs: { finished: 5, succeeded: 4, failed: 1, cancelled: 0, repaired: 2, failureRate: 0.2, repairedRate: 0.4 },
}

const quotaOf = (userId: string, email: string, limit: number, overridden: boolean) => ({
  userId,
  email,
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
      [usersKey()]: () => usersPage(EVERYONE),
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
    expect(screen.getByTestId('kpi-job-failures')).toHaveTextContent('trong 5 yêu cầu đã kết thúc')
    expect(screen.getByTestId('kpi-cache-rate-value')).toHaveTextContent('—')
    expect(screen.getByTestId('nav-admin')).toBeInTheDocument()
  })

  it('lists p50 and p95 per model, busiest first', async () => {
    fakeApi({
      ...session(ADMIN),
      [OVERVIEW]: () => json(overview),
      [usersKey()]: () => usersPage(EVERYONE),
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

  it('lists every account by email, also those who never used the AI, and edits one from the table', async () => {
    let saved: unknown
    const api = fakeApi({
      ...session(ADMIN),
      [OVERVIEW]: () => json(overview),
      [usersKey()]: () =>
        usersPage(saved ? [row(HEAVY, HEAVY_EMAIL, 63_000, 0, true), ...EVERYONE.slice(1)] : EVERYONE),
      'GET /api/stats/admin/quotas': () =>
        json({
          defaultLimit: 200_000,
          overrides: saved ? [{ userId: HEAVY, email: HEAVY_EMAIL, dailyTokenLimit: 0 }] : [],
        }),
      'PUT /api/stats/admin/quota': ({ body }) => {
        saved = body
        return json(quotaOf(HEAVY, HEAVY_EMAIL, 0, true))
      },
    })
    const { user } = renderRoutes(routes, '/admin')

    const rows = await screen.findAllByTestId('admin-user')
    expect(rows.map((element) => element.getAttribute('data-user-id'))).toEqual([HEAVY, LIGHT, IDLE])
    expect(screen.getByTestId('admin-users-total')).toHaveTextContent('3 tài khoản')
    expect(rows[0]).toHaveTextContent(HEAVY_EMAIL)
    expect(rows[0]).not.toHaveTextContent(HEAVY.slice(0, 8))
    expect(rows[1]).toHaveTextContent('c2222222')
    expect(within(rows[1]!).queryByTestId('admin-user-edit')).not.toBeInTheDocument()
    expect(rows[2]).toHaveTextContent(IDLE_EMAIL)
    expect(within(rows[0]!).getByTestId('admin-user-limit')).toHaveTextContent('200.000')
    // One page only: no pager.
    expect(screen.queryByTestId('admin-users-next')).not.toBeInTheDocument()

    await user.click(within(rows[0]!).getByTestId('admin-user-edit'))
    expect(screen.getByTestId('quota-email')).toHaveValue(HEAVY_EMAIL)

    await user.type(screen.getByTestId('quota-limit'), '0')
    await user.click(screen.getByTestId('quota-save'))

    expect(await screen.findByText(messages.stats.editor.saved)).toBeInTheDocument()
    expect(saved).toEqual({ email: HEAVY_EMAIL, dailyTokenLimit: 0 })
    expect(screen.getByTestId('quota-current')).toHaveAttribute('data-limit', '0')
    expect(screen.getByTestId('quota-current')).toHaveTextContent(
      `${HEAVY_EMAIL}: hôm nay đã dùng 63.000 / 0 token · đang có hạn mức riêng`,
    )
    // The list is asked again, so the table shows the new limit as the user's own.
    await vi.waitFor(() => expect(api.calledWith(usersKey())).toBe(2))
    await vi.waitFor(() =>
      expect(within(screen.getAllByTestId('admin-user')[0]!).getByTestId('admin-user-limit')).toHaveTextContent(
        `0(${messages.stats.admin.ownLimit})`,
      ),
    )
    // Nothing was looked up on the way: the email went straight into the change.
    expect(api.seen.some((call) => call.includes('/quotas/'))).toBe(false)
  })

  it('searches by email and pages through the accounts', async () => {
    const many = Array.from({ length: 20 }, (_, i) => row(`u-${i}`, `user${i}@uml.test`, 0))
    const api = fakeApi({
      ...session(ADMIN),
      [OVERVIEW]: () => json(overview),
      [usersKey()]: () => usersPage(many, { total: 45 }),
      [usersKey(1)]: () => usersPage([row(IDLE, IDLE_EMAIL, 0)], { total: 45, page: 1 }),
      [usersKey(0, 'idle')]: () => usersPage([row(IDLE, IDLE_EMAIL, 0)]),
      [usersKey(0, 'nobody')]: () => usersPage([]),
      'GET /api/stats/admin/quotas': () => json({ defaultLimit: 200_000, overrides: [] }),
    })
    const { user } = renderRoutes(routes, '/admin')

    expect(await screen.findByTestId('admin-users-page')).toHaveTextContent('Trang 1/3')
    expect(screen.getByTestId('admin-users-prev')).toBeDisabled()
    await user.click(screen.getByTestId('admin-users-next'))
    expect(await screen.findByText(IDLE_EMAIL)).toBeInTheDocument()
    expect(screen.getByTestId('admin-users-page')).toHaveTextContent('Trang 2/3')

    // A search starts again from the first page.
    await user.type(screen.getByTestId('admin-users-search'), ' idle ')
    await vi.waitFor(() => expect(api.calledWith(usersKey(0, 'idle'))).toBe(1))
    await vi.waitFor(() => expect(screen.getAllByTestId('admin-user')).toHaveLength(1))
    expect(screen.queryByTestId('admin-users-page')).not.toBeInTheDocument()

    await user.clear(screen.getByTestId('admin-users-search'))
    await user.type(screen.getByTestId('admin-users-search'), 'nobody')
    expect(await screen.findByText(messages.stats.admin.usersNoMatch)).toBeInTheDocument()
  })

  it('stays on the page turned to right after the list appeared', async () => {
    const many = Array.from({ length: 20 }, (_, i) => row(`u-${i}`, `user${i}@uml.test`, 0))
    fakeApi({
      ...session(ADMIN),
      [OVERVIEW]: () => json(overview),
      [usersKey()]: () => usersPage(many, { total: 45 }),
      [usersKey(1)]: () => usersPage([row(IDLE, IDLE_EMAIL, 0)], { total: 45, page: 1 }),
      'GET /api/stats/admin/quotas': () => json({ defaultLimit: 200_000, overrides: [] }),
    })
    renderRoutes(routes, '/admin')

    fireEvent.click(await screen.findByTestId('admin-users-next'))
    // Longer than the pause after typing: nothing was typed, so nothing may send the list back to its first page.
    await act(() => new Promise((resolve) => setTimeout(resolve, 400)))
    expect(screen.getByTestId('admin-users-page')).toHaveTextContent('Trang 2/3')
  })

  it('says when only the accounts with usage could be listed', async () => {
    fakeApi({
      ...session(ADMIN),
      [OVERVIEW]: () => json(overview),
      [usersKey()]: () => usersPage([row(HEAVY, null, 63_000)], { named: false }),
      'GET /api/stats/admin/quotas': () => json({ defaultLimit: 200_000, overrides: [] }),
    })
    renderRoutes(routes, '/admin')

    expect(await screen.findByText(messages.stats.admin.usersUnnamed)).toBeInTheDocument()
    expect(screen.getByTestId('admin-user')).toHaveTextContent('b1111111')
  })

  it('puts the user of a typed email back on the default limit, with no lookup first', async () => {
    let reset: unknown
    const api = fakeApi({
      ...session(ADMIN),
      [OVERVIEW]: () => json(overview),
      [usersKey()]: () => usersPage(EVERYONE),
      'GET /api/stats/admin/quotas': () =>
        json({
          defaultLimit: 200_000,
          overrides: reset ? [] : [{ userId: LIGHT, email: LIGHT_EMAIL, dailyTokenLimit: 5000 }],
        }),
      'POST /api/stats/admin/quota/reset': ({ body }) => {
        reset = body
        return json(quotaOf(LIGHT, LIGHT_EMAIL, 200_000, false))
      },
    })
    const { user } = renderRoutes(routes, '/admin')
    // The overrides list names people by email too.
    expect(await screen.findByRole('button', { name: `${LIGHT_EMAIL} · 5.000` })).toBeInTheDocument()

    await user.type(screen.getByTestId('quota-email'), `  ${LIGHT_EMAIL.toUpperCase()} `)
    await user.click(screen.getByTestId('quota-reset'))

    expect(await screen.findByText(messages.stats.editor.cleared)).toBeInTheDocument()
    expect(reset).toEqual({ email: LIGHT_EMAIL.toUpperCase() })
    expect(screen.getByTestId('quota-current')).toHaveTextContent(`${LIGHT_EMAIL}: hôm nay`)
    expect(screen.getByTestId('quota-current')).toHaveTextContent('đang theo mặc định')
    expect(await screen.findByText(messages.stats.editor.overridesEmpty)).toBeInTheDocument()
    expect(api.calledWith('POST /api/stats/admin/quota/reset')).toBe(1)
  })

  it('changes nothing when no account has the email', async () => {
    const api = fakeApi({
      ...session(ADMIN),
      [OVERVIEW]: () => json(overview),
      [usersKey()]: () => usersPage(EVERYONE),
      'GET /api/stats/admin/quotas': () => json({ defaultLimit: 200_000, overrides: [] }),
      'PUT /api/stats/admin/quota': () => problem(404, 'not-found'),
    })
    const { user } = renderRoutes(routes, '/admin')
    await screen.findByTestId('quota-editor')

    await user.type(screen.getByTestId('quota-email'), 'nobody@uml.test')
    await user.type(screen.getByTestId('quota-limit'), '10')
    await user.click(screen.getByTestId('quota-save'))

    await vi.waitFor(() => expect(api.calledWith('PUT /api/stats/admin/quota')).toBe(1))
    await vi.waitFor(() => expect(screen.getByTestId('quota-save')).toBeEnabled())
    expect(screen.queryByTestId('quota-current')).not.toBeInTheDocument()
    expect(screen.getByTestId('quota-email')).toHaveValue('nobody@uml.test')
  })

  it('refuses something that is not an email and a limit that is not a whole number in range', async () => {
    const api = fakeApi({
      ...session(ADMIN),
      [OVERVIEW]: () => json(overview),
      [usersKey()]: () => usersPage(EVERYONE),
      'GET /api/stats/admin/quotas': () => json({ defaultLimit: 200_000, overrides: [] }),
    })
    const { user } = renderRoutes(routes, '/admin')
    await screen.findByTestId('quota-editor')

    await user.type(screen.getByTestId('quota-email'), 'not an email')
    await user.type(screen.getByTestId('quota-limit'), '-5')
    expect(screen.getByText(messages.stats.editor.emailInvalid)).toBeInTheDocument()
    expect(screen.getByText(messages.stats.editor.limitInvalid('1.000.000.000'))).toBeInTheDocument()
    expect(screen.getByTestId('quota-save')).toBeDisabled()
    expect(screen.getByTestId('quota-reset')).toBeDisabled()

    await user.clear(screen.getByTestId('quota-limit'))
    await user.type(screen.getByTestId('quota-limit'), '1000000001')
    expect(screen.getByTestId('quota-save')).toBeDisabled()
    expect(api.seen.some((call) => call.includes('/admin/quota/') || call.startsWith('PUT'))).toBe(false)
  })

  it('keeps everyone else out without asking the service', async () => {
    const api = fakeApi(session(USER))
    renderRoutes(routes, '/admin')

    expect(await screen.findByTestId('admin-forbidden')).toHaveTextContent(messages.stats.forbidden)
    expect(screen.queryByTestId('nav-admin')).not.toBeInTheDocument()
    expect(api.seen.some((call) => call.includes('/stats/'))).toBe(false)
  })
})
