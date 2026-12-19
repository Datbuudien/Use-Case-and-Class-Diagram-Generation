import { screen, within } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { messages } from '@/messages'
import { fakeApi, json, problem } from '@/test/fake-api'
import { renderWithProviders } from '@/test/render'
import { UsageDashboard } from './UsageDashboard'

const USER_ID = '6f1c2a5e-8d3b-4c1a-9e2f-0a1b2c3d4e5f'
const EMAIL = 'an@uml.test'
const zeros = { requests: 0, tokensIn: 0, tokensOut: 0, costUsd: 0, notionalCostUsd: 0, errors: 0 }
const MONTH = 'GET /api/stats/me/usage?granularity=day&from=2026-09-23&to=2026-10-22'
const WEEK = 'GET /api/stats/me/usage?granularity=day&from=2026-10-16&to=2026-10-22'

const usage = (from: string, to: string, points: object[], totals = zeros) =>
  json({ granularity: 'day', from, to, zone: 'Asia/Ho_Chi_Minh', totals, points })

const quota = {
  userId: USER_ID,
  used: 3252,
  limit: 200_000,
  remaining: 196_748,
  defaultLimit: 200_000,
  overridden: false,
  resetsAt: '2026-10-22T17:00:00Z',
}

beforeEach(() => {
  // Only the clock: the ranges are "the last n days in Vietnam", and user-event needs real timers.
  vi.useFakeTimers({ toFake: ['Date'] })
  vi.setSystemTime(new Date('2026-10-22T10:00:00Z'))
})

afterEach(() => {
  vi.useRealTimers()
  vi.unstubAllGlobals()
})

describe('UsageDashboard', () => {
  it("shows today's quota, the totals of the last 30 days and a row per day behind the chart", async () => {
    fakeApi({
      'GET /api/stats/me/quota': () => json(quota),
      [MONTH]: () =>
        usage(
          '2026-09-23',
          '2026-10-22',
          [{ ...zeros, period: '2026-10-22', requests: 3, tokensIn: 1830, tokensOut: 1422, errors: 1 }],
          { ...zeros, requests: 3, tokensIn: 1830, tokensOut: 1422, errors: 1 },
        ),
    })
    renderWithProviders(<UsageDashboard email={EMAIL} />)

    expect(await screen.findByTestId('usage-total-tokens-value')).toHaveTextContent('3.252')
    expect(screen.getByTestId('usage-requests-value')).toHaveTextContent('3')
    expect(screen.getByTestId('usage-errors-value')).toHaveTextContent('1')

    const meter = await screen.findByRole('meter', { name: messages.stats.quota.label })
    expect(meter).toHaveAttribute('aria-valuenow', '3252')
    expect(meter).toHaveAttribute('aria-valuemax', '200000')
    expect(screen.getByTestId('quota-meter')).toHaveAttribute('data-level', 'ok')
    expect(screen.getByTestId('quota-meter')).toHaveTextContent('Còn 196.748 token')

    // 30 days, every one of them a row — the empty ones as zeros.
    const rows = within(screen.getByTestId('tokens-table')).getAllByRole('row').slice(1)
    expect(rows).toHaveLength(30)
    expect(rows[0]).toHaveTextContent('23/09')
    expect(rows[29]).toHaveTextContent(/22\/10\s*1\.830\s*1\.422\s*3\s*1/)

    expect(screen.getByTestId('account-email')).toHaveTextContent(EMAIL)
  })

  it('asks for the last 7 days when that range is picked', async () => {
    const api = fakeApi({
      'GET /api/stats/me/quota': () => json(quota),
      [MONTH]: () => usage('2026-09-23', '2026-10-22', []),
      [WEEK]: () => usage('2026-10-16', '2026-10-22', []),
    })
    const { user } = renderWithProviders(<UsageDashboard email={EMAIL} />)
    await screen.findByTestId('tokens-table')

    await user.click(screen.getByRole('button', { name: messages.stats.rangeDays(7) }))

    await vi.waitFor(() => expect(api.calledWith(WEEK)).toBe(1))
    await vi.waitFor(() =>
      expect(within(screen.getByTestId('tokens-table')).getAllByRole('row').slice(1)).toHaveLength(7),
    )
    expect(screen.getByRole('button', { name: messages.stats.rangeDays(7) })).toHaveAttribute('aria-pressed', 'true')
    expect(screen.getByText(messages.stats.usage.perDayEmpty)).toBeInTheDocument()
  })

  it('offers to try again when the usage cannot be loaded', async () => {
    let fail = true
    fakeApi({
      'GET /api/stats/me/quota': () => json(quota),
      [MONTH]: () => (fail ? problem(503, 'service-unavailable') : usage('2026-09-23', '2026-10-22', [])),
    })
    const { user } = renderWithProviders(<UsageDashboard email={EMAIL} />)

    expect(await screen.findByText(messages.stats.loadFailed)).toBeInTheDocument()
    fail = false
    await user.click(screen.getByRole('button', { name: messages.stats.retry }))
    expect(await screen.findByTestId('tokens-table')).toBeInTheDocument()
  })
})
