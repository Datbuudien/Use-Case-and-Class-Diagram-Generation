import { screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { messages } from '@/messages/vi'
import { fakeApi, json, problem } from '@/test/fake-api'
import { renderWithProviders } from '@/test/render'
import { QuotaBanner } from './QuotaBanner'

const quota = (used: number, limit: number) => ({
  userId: 'u1',
  used,
  limit,
  remaining: Math.max(0, limit - used),
  defaultLimit: 200_000,
  overridden: limit !== 200_000,
  resetsAt: '2026-10-22T17:00:00Z',
})

afterEach(() => vi.unstubAllGlobals())

describe('QuotaBanner', () => {
  it('is one quiet line while there is room', async () => {
    fakeApi({ 'GET /api/stats/me/quota': () => json(quota(12_300, 200_000)) })
    renderWithProviders(<QuotaBanner />)
    const banner = await screen.findByTestId('quota-banner')
    expect(banner).toHaveAttribute('data-level', 'ok')
    expect(banner).toHaveTextContent('12.300 / 200.000 token')
    expect(screen.queryByRole('alert')).not.toBeInTheDocument()
  })

  it('warns once 80 % of the quota is used, and says when it starts over', async () => {
    fakeApi({ 'GET /api/stats/me/quota': () => json(quota(170_000, 200_000)) })
    renderWithProviders(<QuotaBanner />)
    const banner = await screen.findByRole('status')
    expect(banner).toHaveAttribute('data-level', 'warning')
    expect(banner).toHaveTextContent(messages.stats.quota.warning)
    expect(banner).toHaveTextContent(/Hạn mức được làm mới lúc/)
  })

  it('alerts when the quota is used up', async () => {
    fakeApi({ 'GET /api/stats/me/quota': () => json(quota(200_400, 200_000)) })
    renderWithProviders(<QuotaBanner />)
    const banner = await screen.findByRole('alert')
    expect(banner).toHaveAttribute('data-level', 'exceeded')
    expect(banner).toHaveTextContent(messages.stats.quota.exceeded)
    expect(banner).toHaveTextContent('200.400 / 200.000 token')
  })

  it('says the account was stopped when an administrator set the limit to 0', async () => {
    fakeApi({ 'GET /api/stats/me/quota': () => json(quota(0, 0)) })
    renderWithProviders(<QuotaBanner />)
    expect(await screen.findByRole('alert')).toHaveTextContent(messages.stats.quota.blocked)
  })

  it('says nothing when the quota cannot be read', async () => {
    const api = fakeApi({ 'GET /api/stats/me/quota': () => problem(503, 'service-unavailable') })
    renderWithProviders(<QuotaBanner />)
    await waitFor(() => expect(api.calledWith('GET /api/stats/me/quota')).toBe(1))
    expect(screen.queryByTestId('quota-banner')).not.toBeInTheDocument()
  })
})
