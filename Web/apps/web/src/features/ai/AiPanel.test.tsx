import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import {
  addActor,
  createDiagram,
  createUndoManager,
  getAiBatches,
  initDoc,
  listDiagrams,
  type DiagramInfo,
} from '@uml/diagram-core'
import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, describe, expect, it, vi } from 'vitest'
import * as Y from 'yjs'
import { CollabContext, type CollabRole, type CollabState } from '@/features/collab'
import { messages } from '@/messages'
import { fakeApi, json, problem, type Route } from '@/test/fake-api'
import { AiPanel } from './AiPanel'
import { FEW_SHOT_EXAMPLES } from './few-shot'

const PROJECT_ID = '11111111-2222-3333-4444-555555555555'
const ME = { id: 'u-me', email: 'me@uml.local', displayName: 'Tôi', roles: ['USER'] }
const HISTORY = `GET /api/ai/jobs?mine=true&projectId=${PROJECT_ID}&size=10`
const session = {
  'POST /api/auth/refresh': () => json({ accessToken: 'token', expiresIn: 900 }),
  'GET /api/auth/me': () => json(ME),
  [HISTORY]: () => json({ items: [], page: 0, size: 10, total: 0 }),
  'GET /api/stats/me/quota': () => json(quotaOf(1200, 200_000)),
}

function quotaOf(used: number, limit: number) {
  return {
    userId: ME.id,
    used,
    limit,
    remaining: Math.max(0, limit - used),
    defaultLimit: 200_000,
    overridden: false,
    resetsAt: '2026-09-16T17:00:00Z',
  }
}

const encoder = new TextEncoder()
const sse = (...events: object[]) =>
  new Response(
    new ReadableStream({
      start(controller) {
        events.forEach((data, index) => {
          const stage = (data as { stage: string }).stage
          controller.enqueue(encoder.encode(`id: ${index + 1}\nevent: ${stage}\ndata: ${JSON.stringify(data)}\n\n`))
        })
        controller.close()
      },
    }),
    { headers: { 'Content-Type': 'text/event-stream' } },
  )

const CHANGES = [
  { op: 'added', diagram: 'usecase', diagramId: 'd-uc', kind: 'actor', ref: 'a3', name: 'Thủ thư', key: 'k-a3' },
  { op: 'updated', diagram: 'usecase', diagramId: 'd-uc', kind: 'usecase', ref: 'uc1', name: 'Mượn sách', key: 'k1' },
  { op: 'deleted', diagram: 'usecase', diagramId: 'd-uc', kind: 'relation', ref: 'r4', name: 'association' },
]

function setup({ role = 'editor' as CollabRole, playground = false, content = false } = {}) {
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
  const onShowDiagram = vi.fn()
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  const { unmount } = render(
    <QueryClientProvider client={queryClient}>
      <CollabContext.Provider value={state}>
        <AiPanel
          projectId={playground ? undefined : PROJECT_ID}
          activeDiagram={active}
          onShowDiagram={onShowDiagram}
          onClose={() => {}}
        />
      </CollabContext.Provider>
    </QueryClientProvider>,
  )
  return { doc, usecase, onShowDiagram, unmount, user: userEvent.setup() }
}

/** A batch as the collaboration service records it in the document. */
function writeBatch(doc: Y.Doc, id: string, userId: string, jobId: string, changeSet: object[], at = new Date()) {
  doc.transact(() => {
    const record = new Y.Map<unknown>()
    getAiBatches(doc).set(id, record as never)
    record.set('at', at.toISOString())
    record.set('userId', userId)
    record.set('jobId', jobId)
    record.set('diagramId', 'd-uc')
    record.set('nodeKeys', [])
    record.set('edgeKeys', [])
    record.set('changeSet', changeSet)
  }, 'remote')
}

afterEach(() => vi.unstubAllGlobals())

describe('the AI panel', () => {
  it('is only for projects on the server', () => {
    fakeApi(session)
    setup({ playground: true })
    expect(screen.getByTestId('ai-panel')).toHaveTextContent(messages.ai.projectOnly)
    expect(screen.queryByTestId('ai-send')).toBeNull()
  })

  it('lets a viewer read the activity but run nothing', async () => {
    fakeApi(session)
    const { doc } = setup({ role: 'viewer' })
    writeBatch(doc, 'b1', 'u-other', 'j1', CHANGES)
    expect(screen.getByTestId('ai-panel')).toHaveTextContent(messages.ai.viewerHint)
    expect(screen.queryByTestId('ai-composer')).toBeNull()
    expect(await screen.findAllByTestId('ai-change')).toHaveLength(3)
    expect(screen.queryByTestId('ai-undo')).toBeNull()
    // A viewer cannot start a job, so their quota is not the panel's business.
    expect(screen.queryByTestId('quota-banner')).toBeNull()
  })

  it('greets an empty conversation with only the few-shot examples, and fills the composer from one', async () => {
    fakeApi(session)
    const { user } = setup()
    const examples = await screen.findAllByTestId('ai-example')
    expect(examples).toHaveLength(FEW_SHOT_EXAMPLES.length)
    await user.click(examples[0]!)
    expect(screen.getByTestId('ai-input')).toHaveValue(FEW_SHOT_EXAMPLES[0]!.requirements)
    expect(screen.getByTestId('ai-composer')).toHaveAttribute('data-task', 'generate')
  })

  it('offers edit starters that focus the draft without submitting it', async () => {
    fakeApi(session)
    const { user } = setup({ content: true })
    const starters = await screen.findAllByTestId('ai-starter')
    expect(screen.queryByTestId('ai-example')).toBeNull()
    await user.click(starters[0]!)
    expect(screen.getByTestId('ai-input')).toHaveFocus()
    expect(screen.getByTestId('ai-input')).toHaveValue(messages.ai.chat.starters.usecase[0] + ' ')
    expect(screen.getByTestId('ai-composer')).toHaveAttribute('data-task', 'edit')
  })

  it('generates into an empty diagram and edits one that has content, unless the user picks', async () => {
    fakeApi(session)
    const { user } = setup({ content: true })
    expect(screen.getByTestId('ai-composer')).toHaveAttribute('data-task', 'edit')
    expect(screen.getByTestId('ai-input')).toHaveAttribute('placeholder', messages.ai.chat.placeholderEdit.usecase)
    await user.click(screen.getByTestId('ai-mode-generate'))
    expect(screen.getByTestId('ai-composer')).toHaveAttribute('data-task', 'generate')
    expect(screen.getByTestId('ai-mode-generate')).toHaveAttribute('aria-pressed', 'true')
  })

  it('sends with Enter, breaks the line with Shift+Enter, and shows the request as a message', async () => {
    let request: { prompt?: string } = {}
    fakeApi({
      ...session,
      'POST /api/ai/jobs': ({ body }) => {
        request = body as typeof request
        return json({ jobId: 'j6' }, 202)
      },
      'GET /api/ai/jobs/j6/events': () => sse({ stage: 'queued' }, { stage: 'done', snapshotId: 's', changeSet: [] }),
    })
    const { user } = setup()
    // An edit never goes through the requirements writer, so Enter sends the job itself.
    await user.click(screen.getByTestId('ai-mode-edit'))
    const input = screen.getByTestId('ai-input')
    await user.type(input, 'Thư viện{Shift>}{Enter}{/Shift}mượn sách{Enter}')

    await waitFor(() => expect(screen.getByTestId('ai-progress')).toHaveAttribute('data-status', 'succeeded'))
    expect(request.prompt).toBe('Thư viện\nmượn sách')
    expect(input).toHaveValue('')
    expect(screen.getByTestId('ai-user-message')).toHaveTextContent('Thư viện mượn sách')
  })

  it('generates into the existing diagrams, follows the progress, and opens the result', async () => {
    let request: unknown
    const routes: Record<string, Route> = {
      ...session,
      'POST /api/ai/jobs': ({ body }) => {
        request = body
        return json({ jobId: 'j1' }, 202)
      },
      'GET /api/ai/jobs/j1/events': () =>
        sse(
          { stage: 'queued' },
          { stage: 'generating_usecase' },
          { stage: 'repairing', attempt: 1, lintErrors: [{}] },
          { stage: 'generating_class' },
          { stage: 'applying' },
          { stage: 'done', snapshotId: 's1', changeSet: CHANGES, warnings: [{ code: 'multi-edge-label' }] },
        ),
    }
    const api = fakeApi(routes)
    const { user, usecase, onShowDiagram } = setup()
    await waitFor(() => expect(api.calledWith(HISTORY)).toBe(1))

    await user.type(screen.getByTestId('ai-input'), 'Hệ thống thư viện cho thành viên mượn sách')
    await user.click(screen.getByTestId('ai-direct'))

    await waitFor(() => expect(screen.getByTestId('ai-progress')).toHaveAttribute('data-status', 'succeeded'))
    expect(request).toEqual({
      projectId: PROJECT_ID,
      task: 'generate',
      prompt: 'Hệ thống thư viện cho thành viên mượn sách',
      language: 'vi',
      targets: ['usecase', 'class'],
      // The class diagram does not exist yet: the collaboration service creates it.
      diagramIds: { usecase },
      // The panel always asks to review before anything is written.
      review: true,
    })
    expect(onShowDiagram).toHaveBeenCalledWith(usecase)
    expect(screen.getByTestId('ai-progress')).toHaveTextContent(messages.ai.chat.doneSummary(3))
    expect(screen.getByTestId('ai-warnings')).toHaveTextContent(messages.ai.warningsCount(1))
    // The history is asked again once the job exists and once it is over.
    await waitFor(() => expect(api.calledWith(HISTORY)).toBeGreaterThanOrEqual(2))
  })

  it('asks before replacing a diagram that has content', async () => {
    const api = fakeApi({ ...session, 'POST /api/ai/jobs': () => problem(409, 'job-in-progress') })
    const { user } = setup({ content: true })
    await user.click(screen.getByTestId('ai-mode-generate'))
    await user.type(screen.getByTestId('ai-input'), 'Library')
    await user.click(screen.getByTestId('ai-direct'))
    expect(screen.getByTestId('ai-confirm-replace')).toBeInTheDocument()
    expect(api.calledWith('POST /api/ai/jobs')).toBe(0)

    await user.click(screen.getByTestId('ai-confirm-replace-yes'))
    expect(await screen.findByTestId('ai-problem')).toHaveTextContent(messages.errors['job-in-progress'])
  })

  it('generates into new tabs, and removes them again when the job fails', async () => {
    let request: { diagramIds?: Record<string, string> } = {}
    fakeApi({
      ...session,
      'POST /api/ai/jobs': ({ body }) => {
        request = body as typeof request
        return json({ jobId: 'j2' }, 202)
      },
      'GET /api/ai/jobs/j2/events': () =>
        sse(
          { stage: 'queued' },
          { stage: 'failed', error: { code: 'lint-unrecoverable', message: 'x', lintErrors: [{}, {}] } },
        ),
    })
    const { user, doc } = setup()
    const before = listDiagrams(doc).length

    await user.type(screen.getByTestId('ai-input'), 'Library')
    await user.click(screen.getByTestId('ai-placement-new-tabs'))
    await user.click(screen.getByTestId('ai-direct'))

    expect(await screen.findByTestId('ai-problem')).toHaveTextContent(messages.ai.errors['lint-unrecoverable'])
    expect(screen.getByTestId('ai-progress')).toHaveTextContent(messages.ai.lintErrorsCount(2))
    expect(Object.keys(request.diagramIds ?? {})).toEqual(['usecase', 'class'])
    expect(listDiagrams(doc)).toHaveLength(before)
  })

  it('says when the quota starts over', async () => {
    fakeApi({
      ...session,
      'POST /api/ai/jobs': () =>
        new Response(
          JSON.stringify({
            type: 'https://uml-collab.local/problems/quota-exceeded',
            status: 429,
            resetsAt: '2026-09-17T00:00:00+07:00',
          }),
          { status: 429 },
        ),
    })
    const { user } = setup()
    await user.type(screen.getByTestId('ai-input'), 'Library')
    await user.click(screen.getByTestId('ai-direct'))
    expect(await screen.findByTestId('ai-problem')).toHaveTextContent(messages.ai.errors['quota-exceeded'])
    expect(screen.getByTestId('ai-problem')).toHaveTextContent(/Hạn mức được làm mới lúc/)
  })

  it('keeps the quota out of sight while there is room and alerts once a request is refused for it', async () => {
    let refused = false
    const api = fakeApi({
      ...session,
      'GET /api/stats/me/quota': () => json(refused ? quotaOf(200_100, 200_000) : quotaOf(150_000, 200_000)),
      'POST /api/ai/jobs': () => {
        refused = true
        return problem(429, 'quota-exceeded')
      },
    })
    const { user } = setup()
    await waitFor(() => expect(api.calledWith('GET /api/stats/me/quota')).toBe(1))
    expect(screen.queryByTestId('quota-banner')).toBeNull()

    await user.type(screen.getByTestId('ai-input'), 'Library')
    await user.click(screen.getByTestId('ai-direct'))

    expect(await screen.findByTestId('ai-problem')).toHaveTextContent(messages.ai.errors['quota-exceeded'])
    const banner = await screen.findByRole('alert')
    expect(banner).toHaveAttribute('data-level', 'exceeded')
    expect(banner).toHaveTextContent(messages.stats.quota.exceeded)
    expect(api.calledWith('GET /api/stats/me/quota')).toBe(2)
  })

  it('asks the quota again once a job is over, since it spent tokens', async () => {
    const api = fakeApi({
      ...session,
      'POST /api/ai/jobs': () => json({ jobId: 'jq' }, 202),
      'GET /api/ai/jobs/jq/events': () => sse({ stage: 'queued' }, { stage: 'done', snapshotId: 's', changeSet: [] }),
    })
    const { user } = setup()
    await waitFor(() => expect(api.calledWith('GET /api/stats/me/quota')).toBe(1))
    await user.type(screen.getByTestId('ai-input'), 'Library')
    await user.click(screen.getByTestId('ai-placement-new-tabs'))
    await user.click(screen.getByTestId('ai-direct'))

    await waitFor(() => expect(screen.getByTestId('ai-progress')).toHaveAttribute('data-status', 'succeeded'))
    await waitFor(() => expect(api.calledWith('GET /api/stats/me/quota')).toBe(2))
  })

  it('asks the AI to edit the open diagram', async () => {
    let request: unknown
    fakeApi({
      ...session,
      'POST /api/ai/jobs': ({ body }) => {
        request = body
        return json({ jobId: 'j3' }, 202)
      },
      'GET /api/ai/jobs/j3/events': () => sse({ stage: 'queued' }, { stage: 'done', snapshotId: 's3', changeSet: [] }),
    })
    const { user, usecase } = setup()
    await user.click(screen.getByTestId('ai-mode-edit'))
    await user.type(screen.getByTestId('ai-input'), 'Thêm actor Thủ thư')
    await user.click(screen.getByTestId('ai-send'))

    await waitFor(() => expect(screen.getByTestId('ai-progress')).toHaveAttribute('data-status', 'succeeded'))
    expect(request).toEqual({
      projectId: PROJECT_ID,
      task: 'edit',
      prompt: 'Thêm actor Thủ thư',
      language: 'vi',
      diagramId: usecase,
      review: true,
    })
  })

  it('says so when the AI gave the diagram back unchanged', async () => {
    fakeApi({
      ...session,
      'POST /api/ai/jobs': () => json({ jobId: 'j5' }, 202),
      'GET /api/ai/jobs/j5/events': () =>
        sse({ stage: 'queued' }, { stage: 'failed', error: { code: 'no-change', message: 'x' } }),
    })
    const { user } = setup()
    await user.click(screen.getByTestId('ai-mode-edit'))
    await user.type(screen.getByTestId('ai-input'), 'Thêm actor Quản trị viên')
    await user.click(screen.getByTestId('ai-send'))

    expect(await screen.findByTestId('ai-problem')).toHaveTextContent(messages.ai.errors['no-change'])
  })

  it('cancels a running job', async () => {
    let release: () => void = () => {}
    const api = fakeApi({
      ...session,
      'POST /api/ai/jobs': () => json({ jobId: 'j4' }, 202),
      'GET /api/ai/jobs/j4/events': () =>
        new Response(
          new ReadableStream({
            start(controller) {
              controller.enqueue(encoder.encode('id: 1\nevent: queued\ndata: {"stage":"queued"}\n\n'))
              release = () => {
                controller.enqueue(encoder.encode('id: 2\nevent: cancelled\ndata: {"stage":"cancelled"}\n\n'))
                controller.close()
              }
            },
          }),
        ),
      'DELETE /api/ai/jobs/j4': () => {
        release()
        return json({
          id: 'j4',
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
    await user.type(screen.getByTestId('ai-input'), 'Library')
    await user.click(screen.getByTestId('ai-direct'))
    await user.click(await screen.findByTestId('ai-cancel'))

    await waitFor(() => expect(screen.getByTestId('ai-progress')).toHaveAttribute('data-status', 'cancelled'))
    expect(api.calledWith('DELETE /api/ai/jobs/j4')).toBe(1)
  })

  it('shows every run of the project from the document, in words built from the change set', async () => {
    const OTHER = '99998888-0000-4000-8000-000000000000'
    fakeApi({
      ...session,
      [`GET /api/projects/${PROJECT_ID}`]: () =>
        json({
          id: PROJECT_ID,
          name: 'Thư viện',
          ownerId: OTHER,
          visibility: 'private',
          role: 'editor',
          createdAt: '2026-10-01T00:00:00Z',
          updatedAt: '2026-10-01T00:00:00Z',
          members: [{ userId: OTHER, email: 'lan@uml.test', role: 'owner', joinedAt: '2026-10-01T00:00:00Z' }],
        }),
    })
    const { doc } = setup()
    writeBatch(doc, 'b-old', OTHER, 'j0', CHANGES.slice(0, 1), new Date(Date.now() - 60_000))
    writeBatch(doc, 'b-new', ME.id, 'j1', CHANGES)

    // Oldest first, as a chat reads; neither job is in the user's history, so both are notes.
    const batches = await screen.findAllByTestId('ai-batch')
    expect(batches.map((batch) => batch.getAttribute('data-job-id'))).toEqual(['j0', 'j1'])
    const notes = screen.getAllByTestId('ai-note')
    await waitFor(() => expect(notes[1]).toHaveTextContent(messages.ai.you))
    // Another member by their email, not by an account id.
    await waitFor(() => expect(notes[0]).toHaveTextContent(messages.ai.member('lan@uml.test')))
    expect(notes[0]).not.toHaveTextContent('99998888')

    const rows = within(batches[1]!).getAllByTestId('ai-change')
    expect(rows.map((row) => row.textContent)).toEqual([
      'Đã thêm actor Thủ thư',
      'Đã cập nhật use case Mượn sách',
      'Đã xoá quan hệ association',
    ])
    expect(rows.map((row) => [row.dataset.op, row.dataset.kind, row.dataset.ref])).toEqual(
      CHANGES.map((change) => [change.op, change.kind, change.ref]),
    )
    // Only the newest run can be undone.
    expect(within(batches[0]!).queryByTestId('ai-undo')).toBeNull()
    expect(within(batches[1]!).getByTestId('ai-undo')).toBeInTheDocument()
  })

  it('tells the user’s own jobs as turns: their request, then the answer and its details', async () => {
    const job = (id: string, status: string, prompt: string, minutesAgo: number) => ({
      id,
      projectId: PROJECT_ID,
      task: 'edit',
      status,
      stage: status === 'succeeded' ? 'done' : 'failed',
      prompt,
      createdAt: new Date(Date.now() - minutesAgo * 60_000).toISOString(),
      finishedAt: null,
    })
    const api = fakeApi({
      ...session,
      [HISTORY]: () =>
        json({
          items: [job('j2', 'failed', 'Xoá use case Gia hạn', 1), job('j1', 'succeeded', 'Thêm actor Thủ thư', 5)],
          page: 0,
          size: 10,
          total: 2,
        }),
      'GET /api/ai/jobs/j1': () =>
        json({
          id: 'j1',
          projectId: PROJECT_ID,
          task: 'edit',
          status: 'succeeded',
          stage: 'done',
          modelAlias: 'uml-local',
          changeSet: CHANGES,
          warnings: [],
          error: null,
          steps: [],
          createdAt: '2026-10-30T03:00:00Z',
          startedAt: null,
          finishedAt: null,
        }),
    })
    const { doc, user } = setup()
    writeBatch(doc, 'b1', ME.id, 'j1', CHANGES, new Date(Date.now() - 4 * 60_000))

    const turns = await screen.findAllByTestId('ai-turn')
    expect(turns.map((turn) => turn.getAttribute('data-job-id'))).toEqual(['j1', 'j2'])
    expect(within(turns[0]!).getByTestId('ai-user-message')).toHaveTextContent('Thêm actor Thủ thư')
    expect(within(turns[0]!).getAllByTestId('ai-change')).toHaveLength(3)
    expect(turns[1]).toHaveTextContent(messages.ai.history.statuses.failed)
    // The batch belongs to a turn, so it is not told again as a note.
    expect(screen.queryByTestId('ai-note')).toBeNull()

    await user.click(within(turns[0]!).getByTestId('ai-job-toggle'))
    await waitFor(() => expect(api.calledWith('GET /api/ai/jobs/j1')).toBe(1))
  })

  it('does not claim that an old job changed nothing once its record has left the document', async () => {
    fakeApi({
      ...session,
      [HISTORY]: () =>
        json({
          items: [
            {
              id: 'j1',
              projectId: PROJECT_ID,
              task: 'edit',
              status: 'succeeded',
              stage: 'done',
              prompt: 'Thêm actor Thủ thư',
              createdAt: '2026-10-30T03:00:00Z',
              finishedAt: null,
            },
          ],
          page: 0,
          size: 10,
          total: 1,
        }),
    })
    setup()
    const turn = await screen.findByTestId('ai-turn')
    expect(turn).toHaveTextContent(messages.ai.history.statuses.succeeded)
    expect(turn).not.toHaveTextContent(messages.ai.chat.doneSummary(0))
  })

  it('offers the whole of a long request after a reload, though the history lists it shortened', async () => {
    const whole = `Quy trình của Người quản lý thư viện: ${'quản lý sách, độc giả và phiếu mượn. '.repeat(12)}Kết thúc.`
    const api = fakeApi({
      ...session,
      [HISTORY]: () =>
        json({
          items: [
            {
              id: 'j1',
              projectId: PROJECT_ID,
              task: 'generate',
              status: 'succeeded',
              stage: 'done',
              prompt: whole.slice(0, 120),
              promptTruncated: true,
              createdAt: new Date(Date.now() - 60_000).toISOString(),
              finishedAt: null,
            },
          ],
          page: 0,
          size: 10,
          total: 1,
        }),
      'GET /api/ai/jobs/j1': () => json({ id: 'j1', prompt: whole }),
    })
    const { user } = setup()

    const message = await screen.findByTestId('ai-user-message')
    expect(message).toHaveTextContent(`${whole.slice(0, 120).trimEnd()}…`)
    await user.click(screen.getByTestId('ai-user-message-toggle'))
    await waitFor(() => expect(message).toHaveTextContent('Kết thúc.'))
    expect(api.calledWith('GET /api/ai/jobs/j1')).toBe(1)
  })

  it('puts a request that failed back into the composer', async () => {
    fakeApi({
      ...session,
      'POST /api/ai/jobs': () => json({ jobId: 'j7' }, 202),
      'GET /api/ai/jobs/j7/events': () =>
        sse({ stage: 'queued' }, { stage: 'failed', error: { code: 'model-error', message: 'x' } }),
    })
    const { user } = setup()
    await user.type(screen.getByTestId('ai-input'), 'Library')
    await user.click(screen.getByTestId('ai-direct'))

    expect(await screen.findByTestId('ai-problem')).toHaveTextContent(messages.ai.errors['model-error'])
    expect(screen.getByTestId('ai-input')).toHaveValue('')
    await user.click(screen.getByTestId('ai-retry'))
    expect(screen.getByTestId('ai-input')).toHaveValue('Library')
  })

  it('undoes the AI by restoring the snapshot taken just before it, after asking whether to keep the result', async () => {
    const bodies: unknown[] = []
    const automatic = (id: string, minute: number, jobId: string) => ({
      id,
      reason: 'before_ai',
      label: null,
      note: null,
      parentId: null,
      head: false,
      createdBy: null,
      createdAt: `2026-09-19T03:${minute}:00Z`,
      updatedAt: `2026-09-19T03:${minute}:00Z`,
      jobId,
      diagrams: [],
    })
    const restore = `POST /api/projects/${PROJECT_ID}/snapshots/s-j1/restore`
    const api = fakeApi({
      ...session,
      [`GET /api/projects/${PROJECT_ID}/snapshots`]: () =>
        json([automatic('s-other', 10, 'j0'), automatic('s-j1', 20, 'j1')]),
      [restore]: ({ body }) => {
        bodies.push(body)
        return json({ savedSnapshotId: 's-kept', restoredFrom: 's-j1', diagrams: [] })
      },
    })
    const { doc, user } = setup()
    writeBatch(doc, 'b1', 'u-other', 'j1', CHANGES)

    await user.click(await screen.findByTestId('ai-undo'))
    // The same question as any restore; cancelling it restores nothing.
    await user.click(await screen.findByTestId('restore-choice-cancel'))
    expect(api.calledWith(restore)).toBe(0)

    await user.click(screen.getByTestId('ai-undo'))
    const name = await screen.findByTestId('restore-save-name')
    await user.clear(name)
    await user.type(name, 'Kết quả AI{Enter}')

    await waitFor(() => expect(bodies).toEqual([{ save: { label: 'Kết quả AI', note: null } }]))
  })

  it('folds a long change set', async () => {
    fakeApi(session)
    const { doc, user } = setup()
    const many = Array.from({ length: 12 }, (_, n) => ({ ...CHANGES[0]!, ref: `a${n}`, name: `Actor ${n}` }))
    writeBatch(doc, 'b1', ME.id, 'j1', many)
    expect(await screen.findAllByTestId('ai-change')).toHaveLength(8)
    await user.click(screen.getByTestId('ai-changes-toggle'))
    expect(screen.getAllByTestId('ai-change')).toHaveLength(12)
  })

  it('counts the folded changes, not the folded rows, so they add up to the summary', async () => {
    fakeApi(session)
    const { doc, user } = setup()
    const actors = Array.from({ length: 8 }, (_, n) => ({ ...CHANGES[0]!, ref: `a${n}`, name: `Actor ${n}` }))
    // Five relations are told in one row.
    const relations = Array.from({ length: 5 }, (_, n) => ({ ...CHANGES[0]!, kind: 'relation' as const, ref: `r${n}` }))
    writeBatch(doc, 'b1', ME.id, 'j1', [...actors, ...relations])
    expect(await screen.findAllByTestId('ai-change')).toHaveLength(8)
    expect(screen.getByTestId('ai-changes-toggle')).toHaveTextContent('Xem thêm 5 thay đổi')
    await user.click(screen.getByTestId('ai-changes-toggle'))
    expect(screen.getAllByTestId('ai-change')).toHaveLength(9)
  })

  it('keeps the tabs made for a run when the panel goes away before the job has ended', async () => {
    fakeApi({
      ...session,
      'POST /api/ai/jobs': () => json({ jobId: 'j5' }, 202),
      // The job runs on: the stream never reaches its end while the panel is there.
      'GET /api/ai/jobs/j5/events': () =>
        new Response(
          new ReadableStream({
            start(controller) {
              controller.enqueue(encoder.encode('id: 1\nevent: queued\ndata: {"stage":"queued"}\n\n'))
            },
          }),
        ),
    })
    const { user, doc, unmount } = setup()
    const before = listDiagrams(doc).length
    await user.type(screen.getByTestId('ai-input'), 'Library')
    await user.click(screen.getByTestId('ai-placement-new-tabs'))
    await user.click(screen.getByTestId('ai-direct'))
    await waitFor(() => expect(screen.getByTestId('ai-progress')).toHaveAttribute('data-stage', 'queued'))
    expect(listDiagrams(doc)).toHaveLength(before + 2)

    unmount()
    await new Promise((resolve) => setTimeout(resolve, 20))
    // The job may still write into them; only a job the server says is over gives its tabs back.
    expect(listDiagrams(doc)).toHaveLength(before + 2)
  })
})
