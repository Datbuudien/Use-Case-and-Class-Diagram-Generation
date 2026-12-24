import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { addActor, createDiagram, createUndoManager, initDoc, listDiagrams, type DiagramInfo } from '@uml/diagram-core'
import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, describe, expect, it, vi } from 'vitest'
import * as Y from 'yjs'
import { CollabContext, type CollabState } from '@/features/collab'
import { messages } from '@/messages'
import { fakeApi, json, type Route } from '@/test/fake-api'
import { AiPanel } from './AiPanel'

const PROJECT_ID = '11111111-2222-3333-4444-555555555555'
const HISTORY = `GET /api/ai/jobs?mine=true&projectId=${PROJECT_ID}&size=10`
const review = messages.ai.review

const session: Record<string, Route> = {
  'POST /api/auth/refresh': () => json({ accessToken: 'token', expiresIn: 900 }),
  'GET /api/auth/me': () => json({ id: 'u-me', email: 'me@uml.local', displayName: 'Tôi', roles: ['USER'] }),
  [HISTORY]: () => json({ items: [], page: 0, size: 10, total: 0 }),
  'GET /api/stats/me/quota': () =>
    json({
      userId: 'u-me',
      used: 0,
      limit: 200_000,
      remaining: 200_000,
      defaultLimit: 200_000,
      overridden: false,
      resetsAt: '2026-09-16T17:00:00Z',
    }),
}

const change = (op: string, diagram: 'usecase' | 'class', kind: string, name: string, ref: string) => ({
  op,
  diagram,
  diagramId: `d-${diagram}`,
  kind,
  ref,
  name,
})

const PROPOSAL = [
  change('added', 'usecase', 'actor', 'Thủ thư', 'a1'),
  change('added', 'usecase', 'usecase', 'Mượn sách', 'uc1'),
  change('added', 'usecase', 'relation', 'association', 'r1'),
  change('added', 'usecase', 'relation', 'association', 'r2'),
  change('added', 'class', 'class', 'Book', 'c1'),
]
const DIAGRAMS = [
  { type: 'usecase', diagramId: 'd-usecase' },
  { type: 'class', diagramId: 'd-class' },
]

const encoder = new TextEncoder()

/** The job's progress stream, written into by the test as the server would. */
function jobStream() {
  let controller!: ReadableStreamDefaultController<Uint8Array>
  let seq = 0
  const response = new Response(
    new ReadableStream<Uint8Array>({
      start(c) {
        controller = c
      },
    }),
    { headers: { 'Content-Type': 'text/event-stream' } },
  )
  return {
    response,
    send: (data: { stage: string } & Record<string, unknown>) => {
      seq += 1
      controller.enqueue(encoder.encode(`id: ${seq}\nevent: ${data.stage}\ndata: ${JSON.stringify(data)}\n\n`))
    },
    close: () => controller.close(),
  }
}

const LONG_PROMPT = Array.from({ length: 90 }, (_, i) => `word${i}`).join(' ')

function setup({ content = false, role = 'editor' as CollabState['role'] } = {}) {
  const doc = new Y.Doc({ guid: PROJECT_ID })
  initDoc(doc, 'init')
  const usecase = createDiagram(doc, { type: 'usecase', name: 'Use Case' }, 'init')
  if (content) addActor(doc, usecase, { name: 'Member' })
  const state: CollabState = {
    doc,
    provider: null,
    role,
    status: 'connected',
    synced: true,
    unsynced: 0,
    authError: null,
    undo: createUndoManager(doc),
  }
  const active: DiagramInfo = listDiagrams(doc)[0]!
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  const onShowDiagram = vi.fn()
  render(
    <QueryClientProvider client={queryClient}>
      <CollabContext.Provider value={state}>
        <AiPanel projectId={PROJECT_ID} activeDiagram={active} onShowDiagram={onShowDiagram} onClose={() => {}} />
      </CollabContext.Provider>
    </QueryClientProvider>,
  )
  return { user: userEvent.setup(), onShowDiagram }
}

/** A generate sent through the composer (long enough to skip the requirements writer). */
async function generate(user: ReturnType<typeof userEvent.setup>) {
  await user.click(screen.getByTestId('ai-input'))
  await user.paste(LONG_PROMPT)
  await user.click(screen.getByTestId('ai-send'))
}

afterEach(() => vi.unstubAllGlobals())

describe('reviewing what the AI proposes before it is written', () => {
  it('shows the proposal, writes it on Apply, and then reports the run as done', async () => {
    const stream = jobStream()
    let created: { review?: boolean } = {}
    let approved: unknown
    fakeApi({
      ...session,
      'POST /api/ai/jobs': ({ body }) => {
        created = body as typeof created
        return json({ jobId: 'j1' }, 202)
      },
      'GET /api/ai/jobs/j1/events': () => stream.response,
      'POST /api/ai/jobs/j1/approve': ({ body }) => {
        approved = body
        stream.send({ stage: 'applying' })
        stream.send({ stage: 'done', snapshotId: 's1', changeSet: PROPOSAL })
        stream.close()
        return json({
          id: 'j1',
          projectId: PROJECT_ID,
          task: 'generate',
          status: 'succeeded',
          stage: 'done',
          snapshotId: 's1',
          changeSet: PROPOSAL,
          error: null,
        })
      },
    })
    const { user } = setup()
    await generate(user)
    expect(created.review).toBe(true)
    stream.send({ stage: 'queued' })
    stream.send({ stage: 'review', changeSet: PROPOSAL, diagrams: DIAGRAMS, expiresAt: '2026-12-01T10:30:00Z' })

    const card = await screen.findByTestId('ai-review')
    // The card arrives with a stream event, outside any user action, and takes the focus in an effect that can run
    // after the card is already in the page: wait for the focus instead of expecting it on the first look.
    await waitFor(() => expect(card).toHaveFocus())
    expect(card).toHaveTextContent(review.title(5))
    expect(card).toHaveTextContent(review.hint)
    expect(screen.getByTestId('ai-progress')).toHaveAttribute('data-status', 'review')
    // Two relations of the same kind are one line; every other change has its own.
    const rows = within(screen.getByTestId('ai-review-changes')).getAllByTestId('ai-change')
    expect(rows.map((row) => row.textContent)).toEqual([
      'Đã thêm actor Thủ thư',
      'Đã thêm use case Mượn sách',
      'Đã thêm 2 quan hệ',
      'Đã thêm class Book',
    ])
    expect(rows[2]).toHaveAttribute('data-ref', 'r1 r2')
    // Waiting for the decision: the composer cannot start another run.
    expect(screen.getByTestId('ai-input')).toBeDisabled()

    await user.click(screen.getByTestId('ai-review-apply'))
    await waitFor(() => expect(screen.getByTestId('ai-progress')).toHaveAttribute('data-status', 'succeeded'))
    expect(approved).toEqual({})
    expect(screen.queryByTestId('ai-review')).toBeNull()
  })

  it('writes only the diagrams left chosen', async () => {
    const stream = jobStream()
    let approved: unknown
    fakeApi({
      ...session,
      'POST /api/ai/jobs': () => json({ jobId: 'j2' }, 202),
      'GET /api/ai/jobs/j2/events': () => stream.response,
      'POST /api/ai/jobs/j2/approve': ({ body }) => {
        approved = body
        return json({
          id: 'j2',
          projectId: PROJECT_ID,
          task: 'generate',
          status: 'running',
          stage: 'applying',
          snapshotId: null,
          changeSet: null,
          error: null,
        })
      },
    })
    const { user } = setup()
    await generate(user)
    stream.send({ stage: 'review', changeSet: PROPOSAL, diagrams: DIAGRAMS, expiresAt: '2026-12-01T10:30:00Z' })

    const classChip = await screen.findByTestId('ai-review-diagram-class')
    expect(classChip).toHaveTextContent('Class · 1')
    expect(screen.getByTestId('ai-review-diagram-usecase')).toHaveTextContent('Use case · 4')
    await user.click(classChip)
    expect(classChip).toHaveAttribute('aria-pressed', 'false')
    expect(within(screen.getByTestId('ai-review-changes')).queryByText('Đã thêm class Book')).toBeNull()
    // With nothing chosen there is nothing to apply.
    const usecaseChip = screen.getByTestId('ai-review-diagram-usecase')
    await user.click(usecaseChip)
    expect(screen.getByTestId('ai-review-apply')).toBeDisabled()
    await user.click(usecaseChip)

    await user.click(screen.getByTestId('ai-review-apply'))
    await waitFor(() => expect(approved).toEqual({ diagrams: ['usecase'] }))
  })

  it('throws the proposal away on Discard', async () => {
    const stream = jobStream()
    const api = fakeApi({
      ...session,
      'POST /api/ai/jobs': () => json({ jobId: 'j3' }, 202),
      'GET /api/ai/jobs/j3/events': () => stream.response,
      'DELETE /api/ai/jobs/j3': () => {
        stream.send({ stage: 'cancelled', status: 'cancelled' })
        stream.close()
        return json({
          id: 'j3',
          projectId: PROJECT_ID,
          task: 'generate',
          status: 'cancelled',
          stage: 'cancelled',
          snapshotId: null,
          changeSet: null,
          error: null,
        })
      },
    })
    const { user } = setup()
    await generate(user)
    stream.send({ stage: 'review', changeSet: PROPOSAL, diagrams: DIAGRAMS, expiresAt: '2026-12-01T10:30:00Z' })
    await user.click(await screen.findByTestId('ai-review-discard'))

    await waitFor(() => expect(screen.getByTestId('ai-progress')).toHaveAttribute('data-status', 'cancelled'))
    expect(api.calledWith('DELETE /api/ai/jobs/j3')).toBe(1)
    expect(screen.queryByTestId('ai-review')).toBeNull()
    expect(screen.getByTestId('ai-input')).toBeEnabled()
  })

  it('says why a proposal ended when nobody decided in time', async () => {
    const stream = jobStream()
    fakeApi({
      ...session,
      'POST /api/ai/jobs': () => json({ jobId: 'j4' }, 202),
      'GET /api/ai/jobs/j4/events': () => stream.response,
    })
    const { user } = setup()
    await generate(user)
    stream.send({ stage: 'review', changeSet: PROPOSAL, diagrams: DIAGRAMS, expiresAt: '2026-12-01T10:30:00Z' })
    await screen.findByTestId('ai-review')
    stream.send({
      stage: 'cancelled',
      status: 'cancelled',
      error: { code: 'review-expired', message: 'nobody approved the proposal in time' },
    })
    stream.close()

    expect(await screen.findByTestId('ai-problem')).toHaveTextContent(messages.ai.errors['review-expired'])
  })

  it('shows one diagram without a choice for an edit', async () => {
    const stream = jobStream()
    fakeApi({
      ...session,
      'POST /api/ai/jobs': () => json({ jobId: 'j5' }, 202),
      'GET /api/ai/jobs/j5/events': () => stream.response,
    })
    const { user } = setup({ content: true })
    await user.type(screen.getByTestId('ai-input'), 'Thêm actor Thủ thư{Enter}')
    stream.send({
      stage: 'review',
      changeSet: [change('added', 'usecase', 'actor', 'Thủ thư', 'a2')],
      diagrams: [DIAGRAMS[0]],
      expiresAt: '2026-12-01T10:30:00Z',
    })

    const card = await screen.findByTestId('ai-review')
    expect(card).toHaveTextContent(review.title(1))
    expect(screen.queryByTestId('ai-review-diagram-usecase')).toBeNull()
    // One instruction: no list of steps.
    expect(screen.queryByTestId('ai-review-steps')).toBeNull()
  })
})

describe('a job the page lost sight of (a reload, or another tab)', () => {
  const listed = (status: string, stage: string) => ({
    id: 'j9',
    projectId: PROJECT_ID,
    task: 'generate',
    status,
    stage,
    prompt: 'The first line of a long request',
    promptTruncated: true,
    createdAt: '2026-12-01T10:00:00Z',
    finishedAt: null,
  })
  const page = (item: unknown) => json({ items: [item], page: 0, size: 10, total: 1 })
  const stored = (status: string, stage: string) => ({
    ...listed(status, stage),
    snapshotId: null,
    changeSet: null,
    error: null,
  })

  it('is followed again, so its proposal can still be applied', async () => {
    const stream = jobStream()
    let approved: unknown
    const api = fakeApi({
      ...session,
      [HISTORY]: () => page(listed('running', 'review')),
      'GET /api/ai/jobs/j9/events': () => stream.response,
      'POST /api/ai/jobs/j9/approve': ({ body }) => {
        approved = body
        stream.send({ stage: 'applying' })
        stream.send({ stage: 'done', snapshotId: 's1', changeSet: PROPOSAL })
        stream.close()
        return json(stored('succeeded', 'done'))
      },
    })
    const { user, onShowDiagram } = setup()
    // The service replays the job's events from the start to whoever connects.
    stream.send({ stage: 'queued' })
    stream.send({ stage: 'review', changeSet: PROPOSAL, diagrams: DIAGRAMS, expiresAt: '2026-12-01T10:30:00Z' })

    expect(await screen.findByTestId('ai-review')).toHaveTextContent(review.title(5))
    expect(screen.getByTestId('ai-user-message')).toHaveTextContent('The first line of a long request…')
    expect(screen.getByTestId('ai-input')).toBeDisabled()

    await user.click(screen.getByTestId('ai-review-apply'))
    await waitFor(() => expect(screen.getByTestId('ai-progress')).toHaveAttribute('data-status', 'succeeded'))
    expect(approved).toEqual({})
    await waitFor(() => expect(onShowDiagram).toHaveBeenCalledWith('d-usecase'))
    // The history still lists it as running for a moment: that does not start following it a second time.
    expect(api.calledWith('GET /api/ai/jobs/j9/events')).toBe(1)
  })

  it('stays on the open diagram when the proposal was applied elsewhere', async () => {
    const stream = jobStream()
    fakeApi({
      ...session,
      [HISTORY]: () => page(listed('running', 'review')),
      'GET /api/ai/jobs/j9/events': () => stream.response,
    })
    const { onShowDiagram } = setup()
    stream.send({ stage: 'review', changeSet: PROPOSAL, diagrams: DIAGRAMS, expiresAt: '2026-12-01T10:30:00Z' })
    await screen.findByTestId('ai-review')
    stream.send({ stage: 'done', snapshotId: 's1', changeSet: PROPOSAL })
    stream.close()
    await waitFor(() => expect(screen.getByTestId('ai-progress')).toHaveAttribute('data-status', 'succeeded'))
    expect(onShowDiagram).not.toHaveBeenCalled()
  })

  it('gives back the whole request, not the shortened copy, when it ends without a result', async () => {
    const stream = jobStream()
    fakeApi({
      ...session,
      [HISTORY]: () => page(listed('running', 'generating_usecase')),
      'GET /api/ai/jobs/j9/events': () => stream.response,
      'GET /api/ai/jobs/j9': () => json({ ...stored('failed', 'failed'), prompt: LONG_PROMPT }),
    })
    const { user } = setup()
    stream.send({ stage: 'failed', error: { code: 'model-error', message: 'x' } })
    stream.close()
    await user.click(await screen.findByTestId('ai-retry'))
    await waitFor(() => expect(screen.getByTestId('ai-input')).toHaveValue(LONG_PROMPT))
  })

  it('is left alone in the panel of a viewer, who could not decide it', async () => {
    const api = fakeApi({ ...session, [HISTORY]: () => page(listed('running', 'review')) })
    setup({ role: 'viewer' })
    expect(await screen.findByText(messages.ai.chat.running)).toBeInTheDocument()
    expect(api.calledWith('GET /api/ai/jobs/j9/events')).toBe(0)
  })
})

describe('an edit message the AI split into steps', () => {
  const STEP_1 = 'Thêm actor Kế toán'
  const STEP_2 = 'Đổi tên use case Mượn sách thành Mượn tài liệu'
  const stages = messages.ai.stages

  it('says which step runs, then lists the numbered steps above the one change list', async () => {
    const stream = jobStream()
    fakeApi({
      ...session,
      'POST /api/ai/jobs': () => json({ jobId: 'j6' }, 202),
      'GET /api/ai/jobs/j6/events': () => stream.response,
    })
    const { user } = setup({ content: true })
    await user.type(screen.getByTestId('ai-input'), `${STEP_1}; ${STEP_2}{Enter}`)

    stream.send({ stage: 'generating_usecase' })
    const label = await screen.findByTestId('ai-progress-label')
    await waitFor(() => expect(label).toHaveTextContent(stages.generating_usecase))
    expect(screen.queryByTestId('ai-progress-step')).toBeNull()

    stream.send({ stage: 'generating_usecase', editStep: { index: 1, total: 2, text: STEP_1 } })
    await waitFor(() => expect(screen.getByTestId('ai-progress-label')).toHaveTextContent(stages.editing(1, 2)))
    expect(screen.getByTestId('ai-progress-step')).toHaveTextContent(STEP_1)

    stream.send({ stage: 'repairing', attempt: 1, editStep: { index: 2, total: 2, text: STEP_2 } })
    await waitFor(() =>
      expect(screen.getByTestId('ai-progress-label')).toHaveTextContent(stages.repairingStep(2, 2, 1)),
    )
    expect(screen.getByTestId('ai-progress-step')).toHaveTextContent(STEP_2)

    stream.send({
      stage: 'review',
      changeSet: [
        change('added', 'usecase', 'actor', 'Kế toán', 'a2'),
        change('updated', 'usecase', 'usecase', 'Mượn tài liệu', 'uc1'),
      ],
      diagrams: [DIAGRAMS[0]],
      expiresAt: '2026-12-01T10:30:00Z',
      editSteps: [
        { index: 1, text: STEP_1, status: 'changed' },
        { index: 2, text: STEP_2, status: 'changed' },
      ],
    })

    const card = await screen.findByTestId('ai-review')
    expect(card).toHaveTextContent(review.title(2))
    expect(card).toHaveTextContent(review.steps(2))
    const list = within(card).getByTestId('ai-review-steps')
    expect(list.tagName).toBe('OL')
    expect(
      within(list)
        .getAllByTestId('ai-review-step')
        .map((step) => step.textContent),
    ).toEqual([STEP_1, STEP_2])
    // The steps come first, then the change list they add up to.
    const changes = within(card).getByTestId('ai-review-changes')
    expect(list.compareDocumentPosition(changes) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
    expect(within(changes).getAllByTestId('ai-change')).toHaveLength(2)
    expect(screen.queryByTestId('ai-progress-step')).toBeNull()
  })

  it('marks a step that changed nothing', async () => {
    const stream = jobStream()
    fakeApi({
      ...session,
      'POST /api/ai/jobs': () => json({ jobId: 'j7' }, 202),
      'GET /api/ai/jobs/j7/events': () => stream.response,
    })
    const { user } = setup({ content: true })
    await user.type(screen.getByTestId('ai-input'), `${STEP_1}; ${STEP_2}{Enter}`)
    stream.send({
      stage: 'review',
      changeSet: [change('updated', 'usecase', 'usecase', 'Mượn tài liệu', 'uc1')],
      diagrams: [DIAGRAMS[0]],
      expiresAt: '2026-12-01T10:30:00Z',
      editSteps: [
        { index: 1, text: STEP_1, status: 'unchanged' },
        { index: 2, text: STEP_2, status: 'changed' },
      ],
    })

    const [first, second] = within(await screen.findByTestId('ai-review-steps')).getAllByTestId('ai-review-step')
    expect(first).toHaveAttribute('data-status', 'unchanged')
    expect(first).toHaveTextContent(review.stepUnchanged)
    expect(second).not.toHaveTextContent(review.stepUnchanged)
  })

  it('names the step that failed and says nothing was written', async () => {
    const stream = jobStream()
    fakeApi({
      ...session,
      'POST /api/ai/jobs': () => json({ jobId: 'j8' }, 202),
      'GET /api/ai/jobs/j8/events': () => stream.response,
    })
    const { user } = setup({ content: true })
    await user.type(screen.getByTestId('ai-input'), `${STEP_1}; ${STEP_2}{Enter}`)
    stream.send({
      stage: 'failed',
      status: 'failed',
      error: {
        code: 'invalid-output',
        message: 'step 2 of 2: the model did not answer with one diagram JSON object',
        step: { index: 2, total: 2, text: STEP_2 },
      },
    })
    stream.close()

    const problem = await screen.findByTestId('ai-problem')
    expect(problem).toHaveAttribute('data-code', 'invalid-output')
    expect(problem).toHaveTextContent(messages.ai.stepFailed(2, 2, STEP_2))
    expect(problem).toHaveTextContent(messages.ai.errors['invalid-output'])
    expect(screen.queryByTestId('ai-review')).toBeNull()
  })
})
