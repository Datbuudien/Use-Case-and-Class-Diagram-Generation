import { screen, within } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { messages } from '@/messages/vi'
import { fakeApi, json } from '@/test/fake-api'
import { renderWithProviders } from '@/test/render'
import { RecentJobs } from './RecentJobs'

const JOBS = 'GET /api/ai/jobs?mine=true&size=20'
const job = (id: string, projectId: string, over: object = {}) => ({
  id,
  projectId,
  task: 'generate',
  status: 'succeeded',
  stage: 'done',
  prompt: 'Hệ thống thư viện',
  createdAt: '2026-10-22T03:00:00Z',
  finishedAt: '2026-10-22T03:01:00Z',
  ...over,
})
const project = (id: string, name: string) => ({
  id,
  name,
  ownerId: 'u1',
  visibility: 'private',
  role: 'owner',
  createdAt: '2026-10-01T00:00:00Z',
  updatedAt: '2026-10-01T00:00:00Z',
})

afterEach(() => vi.unstubAllGlobals())

describe('RecentJobs', () => {
  it('lists the jobs of every project, linking those the user can still open', async () => {
    fakeApi({
      [JOBS]: () =>
        json({
          items: [
            job('j2', 'p-lib', { task: 'edit', status: 'failed', prompt: 'Thêm class Sách' }),
            job('j1', 'p-gone'),
          ],
          total: 2,
        }),
      'GET /api/projects': () => json([project('p-lib', 'Thư viện')]),
    })
    renderWithProviders(<RecentJobs />)

    const rows = await screen.findAllByTestId('recent-job')
    expect(rows.map((row) => [row.dataset.task, row.dataset.status])).toEqual([
      ['edit', 'failed'],
      ['generate', 'succeeded'],
    ])
    expect(await within(rows[0]!).findByRole('link', { name: 'Thư viện' })).toHaveAttribute('href', '/p/p-lib')
    expect(rows[0]).toHaveTextContent(messages.ai.history.statuses.failed)
    expect(rows[0]).toHaveTextContent('Thêm class Sách')
    expect(within(rows[1]!).queryByRole('link')).toBeNull()
    expect(rows[1]).toHaveTextContent(messages.ai.recent.unknownProject)
  })

  it('says when there is nothing yet', async () => {
    fakeApi({ [JOBS]: () => json({ items: [], total: 0 }), 'GET /api/projects': () => json([]) })
    renderWithProviders(<RecentJobs />)
    expect(await screen.findByText(messages.ai.recent.empty)).toBeInTheDocument()
  })
})
