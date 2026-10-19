import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { messages } from '@/messages/vi'
import { change, jobJson, lint, PROJECT_ID } from '@/test/ai-jobs'
import { fakeApi, json, problem, type Route } from '@/test/fake-api'
import { JobHistory } from './JobHistory'

const listUrl = (size = 10) => `GET /api/ai/jobs?mine=true&projectId=${PROJECT_ID}&size=${size}`

const summary = (id: string, status: string, task = 'generate', prompt = `Yêu cầu ${id}`) => ({
  id,
  projectId: PROJECT_ID,
  task,
  status,
  stage: status === 'succeeded' ? 'done' : status,
  prompt,
  createdAt: '2026-10-19T08:00:00Z',
  finishedAt: status === 'running' ? null : '2026-10-19T08:01:00Z',
})

const page = (items: object[], total = items.length) => json({ items, page: 0, size: 10, total })

function setup(routes: Record<string, Route>) {
  const api = fakeApi(routes)
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  render(
    <QueryClientProvider client={queryClient}>
      <JobHistory projectId={PROJECT_ID} />
    </QueryClientProvider>,
  )
  return { api, user: userEvent.setup() }
}

afterEach(() => vi.unstubAllGlobals())

describe('JobHistory', () => {
  it('lists the user’s own jobs of this project, failed and cancelled ones included', async () => {
    const { api } = setup({
      [listUrl()]: () =>
        page([summary('j3', 'failed', 'edit'), summary('j2', 'cancelled'), summary('j1', 'succeeded')]),
    })
    const entries = await screen.findAllByTestId('ai-job')
    expect(entries.map((entry) => entry.dataset.status)).toEqual(['failed', 'cancelled', 'succeeded'])
    expect(entries[0]).toHaveTextContent(`${messages.ai.history.tasks.edit} · ${messages.ai.history.statuses.failed}`)
    expect(entries[0]).toHaveTextContent('Yêu cầu j3')
    expect(api.calledWith(listUrl())).toBe(1)
  })

  it('says when there is nothing yet', async () => {
    setup({ [listUrl()]: () => page([]) })
    expect(await screen.findByText(messages.ai.history.empty)).toBeInTheDocument()
    expect(screen.queryByTestId('ai-history-more')).toBeNull()
  })

  it('says when the list cannot be loaded', async () => {
    setup({ [listUrl()]: () => problem(503, 'unavailable') })
    expect(await screen.findByText(messages.ai.history.loadFailed)).toBeInTheDocument()
  })

  it('opens the details of one job from the service, and closes them again', async () => {
    const { api, user } = setup({
      [listUrl()]: () => page([summary('j2', 'failed'), summary('j1', 'succeeded')]),
      'GET /api/ai/jobs/j1': () =>
        json(
          jobJson({ id: 'j1', changeSet: [change('added', 'class', 'Payment')] }, [
            { step: 'class', attempt: 0, outcome: 'accepted', fallback: true, model: 'gemini/gemini-2.5-flash' },
          ]),
        ),
    })
    const [, done] = await screen.findAllByTestId('ai-job')
    const toggle = within(done!).getByTestId('ai-job-toggle')
    expect(toggle).toHaveAttribute('aria-expanded', 'false')

    await user.click(toggle)
    const details = await within(done!).findByTestId('job-details')
    expect(toggle).toHaveAttribute('aria-expanded', 'true')
    expect(within(details).getByTestId('job-change')).toHaveTextContent('Đã thêm class Payment')
    expect(within(details).getByTestId('job-fallback')).toHaveTextContent('gemini/gemini-2.5-flash')
    expect(api.calledWith('GET /api/ai/jobs/j2')).toBe(0)

    await user.click(toggle)
    expect(within(done!).queryByTestId('job-details')).toBeNull()
  })

  it('shows lint errors of a failed job it opens', async () => {
    const { user } = setup({
      [listUrl()]: () => page([summary('j1', 'failed')]),
      'GET /api/ai/jobs/j1': () =>
        json(
          jobJson(
            {
              id: 'j1',
              status: 'failed',
              stage: 'failed',
              changeSet: null,
              error: { code: 'lint-unrecoverable', message: 'x', lintErrors: [lint('cycle', 'classes[c2]')] },
            },
            [{ step: 'class', attempt: 2, outcome: 'repair', lintErrors: [lint('cycle', 'classes[c2]')] }],
          ),
        ),
    })
    await user.click(await screen.findByTestId('ai-job-toggle'))
    expect(await screen.findByTestId('job-error')).toHaveTextContent(messages.ai.errors['lint-unrecoverable'])
    expect(screen.getByTestId('job-remaining-error')).toHaveAttribute('data-code', 'cycle')
  })

  it('keeps the details of a running job fresh until it is over', async () => {
    let calls = 0
    const { user } = setup({
      [listUrl()]: () => page([summary('j1', 'running')]),
      'GET /api/ai/jobs/j1': () => {
        calls += 1
        return calls === 1
          ? json(jobJson({ id: 'j1', status: 'running', stage: 'generating_class', changeSet: null }))
          : json(jobJson({ id: 'j1', changeSet: [change('deleted', 'class', 'Fine')] }))
      },
    })
    await user.click(await screen.findByTestId('ai-job-toggle'))
    expect(await screen.findByTestId('job-running')).toHaveTextContent(messages.ai.stages.generating_class)
    await waitFor(() => expect(screen.getByTestId('job-details')).toHaveAttribute('data-status', 'succeeded'), {
      timeout: 5000,
    })
    expect(screen.getByTestId('job-change')).toHaveTextContent('Đã xoá class Fine')
  })

  it('asks for a longer page when there are more jobs than shown', async () => {
    const first = Array.from({ length: 10 }, (_, index) => summary(`j${20 - index}`, 'succeeded'))
    const longer = [...first, summary('j10', 'failed')]
    const { user } = setup({
      [listUrl()]: () => page(first, 11),
      [listUrl(20)]: () => page(longer, 11),
    })
    expect(await screen.findAllByTestId('ai-job')).toHaveLength(10)
    await user.click(screen.getByTestId('ai-history-more'))
    await waitFor(() => expect(screen.getAllByTestId('ai-job')).toHaveLength(11))
    expect(screen.queryByTestId('ai-history-more')).toBeNull()
  })
})
