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
import { WRITER_WORD_LIMIT } from './writer-routing'

const PROJECT_ID = '11111111-2222-3333-4444-555555555555'
const HISTORY = `GET /api/ai/jobs?mine=true&projectId=${PROJECT_ID}&size=10`
const CLARIFY = 'POST /api/ai/requirements/clarify'
const DRAFT = 'POST /api/ai/requirements/draft'
const JOBS = 'POST /api/ai/jobs'
const writer = messages.ai.writer

const session: Record<string, Route> = {
  'POST /api/auth/refresh': () => json({ accessToken: 'token', expiresIn: 900 }),
  'GET /api/auth/me': () => json({ id: 'u-me', email: 'me@uml.local', displayName: 'Tôi', roles: ['USER'] }),
  [HISTORY]: () => json({ items: [], page: 0, size: 10, total: 0 }),
  'GET /api/stats/me/quota': () =>
    json({
      userId: 'u-me',
      used: 1200,
      limit: 200_000,
      remaining: 198_800,
      defaultLimit: 200_000,
      overridden: false,
      resetsAt: '2026-09-16T17:00:00Z',
    }),
}

const QUESTIONS = [
  { id: 'q1', text: 'Ai sử dụng hệ thống?', suggestions: ['Độc giả', 'Thủ thư', 'Cổng thanh toán'] },
  { id: 'q2', text: 'Chức năng nào quan trọng nhất?', suggestions: ['Mượn sách', 'Trả sách'] },
  { id: 'q3', text: 'Có quy định nào cần tuân theo?', suggestions: [] },
]

const DRAFT_TEXT =
  'Quy trình của độc giả:\n* Độc giả có họ tên và email.\n* Độc giả mượn sách còn trong kho.\n\nQuy tắc nghiệp vụ:\n* Mỗi độc giả mượn tối đa năm cuốn.'
const doneOf = (text: string, words = text.split(/\s+/).filter(Boolean).length, warnings: object[] = []) => ({
  text,
  words,
  model: 'uml-writer-ollama',
  tokensIn: 900,
  tokensOut: 250,
  warnings,
})

const encoder = new TextEncoder()
const frame = (event: string, data: object) => encoder.encode(`event: ${event}\ndata: ${JSON.stringify(data)}\n\n`)

/** A whole draft stream at once. */
const draftStream = (...events: [string, object][]) =>
  new Response(
    new ReadableStream({
      start(controller) {
        for (const [event, data] of events) controller.enqueue(frame(event, data))
        controller.close()
      },
    }),
    { headers: { 'Content-Type': 'text/event-stream' } },
  )

/** A draft stream the test writes into piece by piece. */
function heldStream() {
  let controller!: ReadableStreamDefaultController<Uint8Array>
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
    send: (event: string, data: object) => controller.enqueue(frame(event, data)),
    close: () => controller.close(),
  }
}

const events = (...pieces: string[]): [string, object][] => [
  ...pieces.map((text): [string, object] => ['delta', { text }]),
  ['done', doneOf(pieces.join('').trim())],
]

const sseJob = () =>
  new Response(
    new ReadableStream({
      start(controller) {
        controller.enqueue(encoder.encode('id: 1\nevent: queued\ndata: {"stage":"queued"}\n\n'))
        controller.enqueue(
          encoder.encode('id: 2\nevent: done\ndata: {"stage":"done","snapshotId":"s","changeSet":[]}\n\n'),
        )
        controller.close()
      },
    }),
    { headers: { 'Content-Type': 'text/event-stream' } },
  )

const LONG_PROMPT = Array.from({ length: WRITER_WORD_LIMIT }, (_, i) => `word${i}`).join(' ')

function setup({ content = false } = {}) {
  const doc = new Y.Doc({ guid: PROJECT_ID })
  initDoc(doc, 'init')
  const usecase = createDiagram(doc, { type: 'usecase', name: 'Use Case' }, 'init')
  if (content) addActor(doc, usecase, { name: 'Member' })
  const state: CollabState = {
    doc,
    provider: null,
    role: 'editor',
    status: 'connected',
    synced: true,
    unsynced: 0,
    authError: null,
    undo: createUndoManager(doc),
  }
  const active: DiagramInfo = listDiagrams(doc)[0]!
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  render(
    <QueryClientProvider client={queryClient}>
      <CollabContext.Provider value={state}>
        <AiPanel projectId={PROJECT_ID} activeDiagram={active} onShowDiagram={vi.fn()} onClose={() => {}} />
      </CollabContext.Provider>
    </QueryClientProvider>,
  )
  return { doc, usecase, user: userEvent.setup() }
}

async function send(user: ReturnType<typeof userEvent.setup>, text: string) {
  const input = screen.getByTestId('ai-input')
  await user.click(input)
  await user.paste(text)
  await user.click(screen.getByTestId('ai-send'))
}

afterEach(() => vi.unstubAllGlobals())

describe('the requirements writer in the AI panel', () => {
  it(`generates a request of ${WRITER_WORD_LIMIT} words or more directly, as before`, async () => {
    let request: { prompt?: string } = {}
    const api = fakeApi({
      ...session,
      [JOBS]: ({ body }) => {
        request = body as typeof request
        return json({ jobId: 'j1' }, 202)
      },
      'GET /api/ai/jobs/j1/events': sseJob,
    })
    const { user } = setup()
    await user.click(screen.getByTestId('ai-input'))
    await user.paste(LONG_PROMPT)
    expect(screen.queryByTestId('ai-writer-hint')).toBeNull()
    await user.click(screen.getByTestId('ai-send'))

    await waitFor(() => expect(screen.getByTestId('ai-progress')).toHaveAttribute('data-status', 'succeeded'))
    expect(request.prompt).toBe(LONG_PROMPT)
    expect(api.calledWith(CLARIFY)).toBe(0)
    expect(screen.queryByTestId('ai-writer')).toBeNull()
  })

  it('says a short request will be rewritten and offers to generate it directly', async () => {
    fakeApi(session)
    const { user } = setup()
    await user.type(screen.getByTestId('ai-input'), 'Thư viện')
    const hint = screen.getByTestId('ai-writer-hint')
    expect(hint).toHaveTextContent(writer.shortHint)
    expect(within(hint).getByTestId('ai-direct')).toHaveTextContent(writer.direct)
    expect(screen.getByTestId('ai-input')).toHaveAccessibleDescription(writer.shortHint)
    // Editing is never rewritten.
    await user.click(screen.getByTestId('ai-mode-edit'))
    expect(screen.queryByTestId('ai-writer-hint')).toBeNull()
  })

  it('asks the questions, sends the answers with the request, streams the draft and generates from it', async () => {
    let clarified: unknown
    let drafted: unknown
    let generated: { prompt?: string; language?: string } = {}
    const stream = heldStream()
    fakeApi({
      ...session,
      [CLARIFY]: ({ body }) => {
        clarified = body
        return json({ questions: QUESTIONS })
      },
      [DRAFT]: ({ body }) => {
        drafted = body
        return stream.response
      },
      [JOBS]: ({ body }) => {
        generated = body as typeof generated
        return json({ jobId: 'j2' }, 202)
      },
      'GET /api/ai/jobs/j2/events': sseJob,
    })
    const { user } = setup()
    await send(user, 'tạo cho tôi sơ đồ thư viện')

    expect(clarified).toEqual({ projectId: PROJECT_ID, prompt: 'tạo cho tôi sơ đồ thư viện', language: 'vi' })
    const card = await screen.findByTestId('ai-questions')
    // The request is a message of the conversation; the composer is free again.
    expect(screen.getByTestId('ai-input')).toHaveValue('')
    expect(within(screen.getByTestId('ai-writer')).getByTestId('ai-user-message')).toHaveTextContent(
      'tạo cho tôi sơ đồ thư viện',
    )
    expect(card).toContainElement(document.activeElement as HTMLElement)
    const [first, second] = within(card).getAllByTestId('ai-question')
    await user.click(within(first!).getByRole('button', { name: 'Độc giả' }))
    await user.click(within(first!).getByRole('button', { name: 'Thủ thư' }))
    expect(within(first!).getByRole('button', { name: 'Thủ thư' })).toHaveAttribute('aria-pressed', 'true')
    await user.type(within(second!).getByRole('textbox', { name: writer.answerLabel(QUESTIONS[1]!.text) }), 'Gia hạn')
    await user.click(screen.getByTestId('ai-questions-continue'))

    expect(drafted).toEqual({
      projectId: PROJECT_ID,
      prompt: 'tạo cho tôi sơ đồ thư viện',
      language: 'vi',
      // The third question was left blank: it is not sent.
      answers: [
        { questionId: 'q1', question: QUESTIONS[0]!.text, answer: 'Độc giả, Thủ thư' },
        { questionId: 'q2', question: QUESTIONS[1]!.text, answer: 'Gia hạn' },
      ],
    })
    // The questions stay, answered, above the draft.
    expect(within(screen.getByTestId('ai-questions')).getAllByTestId('ai-question-answer')[0]).toHaveTextContent(
      'Độc giả, Thủ thư',
    )

    const draft = await screen.findByTestId('ai-draft')
    expect(draft).toHaveAttribute('data-status', 'streaming')
    expect(screen.getByTestId('ai-cancel')).toHaveAccessibleName(writer.stop)
    stream.send('delta', { text: 'Quy trình của độc giả:\n' })
    await waitFor(() => expect(screen.getByTestId('ai-draft-text')).toHaveTextContent('Quy trình của độc giả:'))
    expect(screen.queryByTestId('ai-draft-use')).toBeNull()
    stream.send('delta', { text: DRAFT_TEXT.slice('Quy trình của độc giả:\n'.length) })
    stream.send('done', doneOf(DRAFT_TEXT))
    stream.close()

    await waitFor(() => expect(screen.getByTestId('ai-draft')).toHaveAttribute('data-status', 'done'))
    expect(screen.getByTestId('ai-draft-text').textContent).toBe(DRAFT_TEXT)
    expect(screen.getByTestId('ai-draft-words')).toHaveTextContent(writer.words(doneOf(DRAFT_TEXT).words))
    expect(screen.queryByTestId('ai-draft-warning')).toBeNull()

    await user.click(screen.getByTestId('ai-draft-use'))
    await waitFor(() => expect(screen.getByTestId('ai-progress')).toHaveAttribute('data-status', 'succeeded'))
    // The generate job gets the approved text, so later edits are answered against the full requirements.
    expect(generated).toMatchObject({ prompt: DRAFT_TEXT, language: 'vi', task: 'generate' })
    expect(screen.queryByTestId('ai-writer')).toBeNull()
    expect(screen.getByTestId('ai-user-message')).toHaveTextContent('Quy trình của độc giả:')
  })

  it('drafts without answers when the questions are skipped, and right away when there are none', async () => {
    const drafted: unknown[] = []
    let questions = QUESTIONS
    fakeApi({
      ...session,
      [CLARIFY]: () => json({ questions }),
      [DRAFT]: ({ body }) => {
        drafted.push(body)
        return draftStream(...events(DRAFT_TEXT))
      },
    })
    const { user } = setup()
    await send(user, 'A library')
    await user.click(await screen.findByTestId('ai-questions-skip'))
    await waitFor(() => expect(screen.getByTestId('ai-draft')).toHaveAttribute('data-status', 'done'))
    expect(drafted[0]).toEqual({ projectId: PROJECT_ID, prompt: 'A library', language: 'en' })

    questions = []
    await send(user, 'A specific library with members and librarians')
    await waitFor(() => expect(drafted).toHaveLength(2))
    expect(screen.queryByTestId('ai-questions')).toBeNull()
    await waitFor(() => expect(screen.getByTestId('ai-draft')).toHaveAttribute('data-status', 'done'))
  })

  it('puts the draft in the composer to edit, and that text then generates directly', async () => {
    let generated: { prompt?: string } = {}
    const api = fakeApi({
      ...session,
      [CLARIFY]: () => json({ questions: [] }),
      [DRAFT]: () => draftStream(...events('Member Workflow:\n* Members borrow books.')),
      [JOBS]: ({ body }) => {
        generated = body as typeof generated
        return json({ jobId: 'j3' }, 202)
      },
      'GET /api/ai/jobs/j3/events': sseJob,
    })
    const { user } = setup()
    await send(user, 'A library')
    await user.click(await screen.findByTestId('ai-draft-edit'))

    const input = screen.getByTestId('ai-input')
    expect(input).toHaveValue('Member Workflow:\n* Members borrow books.')
    expect(input).toHaveFocus()
    expect(screen.queryByTestId('ai-writer')).toBeNull()
    expect(screen.getByTestId('ai-composer')).toHaveAttribute('data-task', 'generate')
    // Short as it is, it is the user's approved draft: no second round of questions.
    expect(screen.queryByTestId('ai-writer-hint')).toBeNull()
    await user.type(input, '\n* Librarians add books.{Enter}')

    await waitFor(() => expect(screen.getByTestId('ai-progress')).toHaveAttribute('data-status', 'succeeded'))
    expect(generated.prompt).toBe('Member Workflow:\n* Members borrow books.\n* Librarians add books.')
    expect(api.calledWith(CLARIFY)).toBe(1)
  })

  it('generates from the original request instead of the draft, or before the questions are answered', async () => {
    const prompts: string[] = []
    fakeApi({
      ...session,
      [CLARIFY]: () => json({ questions: QUESTIONS }),
      [DRAFT]: () => draftStream(...events(DRAFT_TEXT)),
      [JOBS]: ({ body }) => {
        prompts.push((body as { prompt: string }).prompt)
        return json({ jobId: `j${prompts.length + 10}` }, 202)
      },
      'GET /api/ai/jobs/j11/events': sseJob,
      'GET /api/ai/jobs/j12/events': sseJob,
    })
    const { user } = setup()
    await send(user, 'A library')
    await user.click(await screen.findByTestId('ai-questions-skip'))
    await user.click(await screen.findByTestId('ai-draft-original'))
    await waitFor(() => expect(screen.getByTestId('ai-progress')).toHaveAttribute('data-status', 'succeeded'))

    await send(user, 'A cinema')
    const card = await screen.findByTestId('ai-questions')
    await user.click(within(card).getByTestId('ai-writer-direct'))
    await waitFor(() => expect(prompts).toEqual(['A library', 'A cinema']))
    expect(screen.queryByTestId('ai-writer')).toBeNull()
  })

  it('asks before the draft replaces a diagram that has content', async () => {
    const api = fakeApi({
      ...session,
      [CLARIFY]: () => json({ questions: [] }),
      [DRAFT]: () => draftStream(...events(DRAFT_TEXT)),
      [JOBS]: () => json({ jobId: 'j4' }, 202),
      'GET /api/ai/jobs/j4/events': sseJob,
    })
    const { user } = setup({ content: true })
    await user.click(screen.getByTestId('ai-mode-generate'))
    await send(user, 'A library')
    await user.click(await screen.findByTestId('ai-draft-use'))

    expect(screen.getByTestId('ai-confirm-replace-yes')).toHaveFocus()
    expect(api.calledWith(JOBS)).toBe(0)
    expect(screen.getByTestId('ai-writer')).toHaveAttribute('data-phase', 'proposal')
    await user.click(screen.getByTestId('ai-confirm-replace-yes'))
    await waitFor(() => expect(api.calledWith(JOBS)).toBe(1))
  })

  it('shows only the text after a reset, and warns about an unusual length', async () => {
    const stream = heldStream()
    fakeApi({ ...session, [CLARIFY]: () => json({ questions: [] }), [DRAFT]: () => stream.response })
    const { user } = setup()
    await send(user, 'A library')
    stream.send('delta', { text: 'Here you go: {"actors"' })
    await waitFor(() => expect(screen.getByTestId('ai-draft-text')).toHaveTextContent('Here you go'))
    // The writer is asked again: what was shown goes, the new answer streams in its place.
    stream.send('reset', { reason: 'output.json' })
    stream.send('delta', { text: 'Member Workflow:' })
    await waitFor(() => expect(screen.getByTestId('ai-draft-text')).toHaveTextContent(/^Member Workflow:$/))
    stream.send('delta', { text: '\n* Members borrow books.' })
    stream.send(
      'done',
      doneOf('Member Workflow:\n* Members borrow books.', 6, [{ code: 'length', message: 'the text has 6 words' }]),
    )
    stream.close()
    await waitFor(() => expect(screen.getByTestId('ai-draft')).toHaveAttribute('data-status', 'done'))
    expect(screen.getByTestId('ai-draft-text').textContent).toBe('Member Workflow:\n* Members borrow books.')
    expect(screen.getByTestId('ai-draft-warning')).toHaveTextContent(writer.lengthWarning)
    expect(screen.getByTestId('ai-draft-words')).toHaveTextContent(writer.words(6))
  })

  it('says why the draft failed and gives the original request back to the composer', async () => {
    fakeApi({
      ...session,
      [CLARIFY]: () => json({ questions: [] }),
      [DRAFT]: () => draftStream(['error', { code: 'invalid-output', message: 'twice' }]),
    })
    const { user } = setup()
    await send(user, 'A library')

    const problem = await screen.findByTestId('ai-writer-problem-text')
    expect(problem).toHaveTextContent(writer.errors['invalid-output'])
    expect(problem).toHaveAttribute('data-code', 'invalid-output')
    expect(screen.getByTestId('ai-writer-problem')).toHaveTextContent(writer.failed)
    expect(screen.getByTestId('ai-input')).toHaveValue('A library')
    // From there, one click generates it as it is.
    expect(screen.getByTestId('ai-direct')).toBeEnabled()
  })

  it('reports a refusal of the quota with the time it starts over', async () => {
    fakeApi({
      ...session,
      [CLARIFY]: () =>
        new Response(
          JSON.stringify({
            type: 'https://uml-collab.local/problems/quota-exceeded',
            status: 429,
            resetsAt: '2026-09-17T00:00:00+07:00',
          }),
          { status: 429, headers: { 'Content-Type': 'application/problem+json' } },
        ),
    })
    const { user } = setup()
    await send(user, 'A library')
    const problem = await screen.findByTestId('ai-writer-problem-text')
    expect(problem).toHaveTextContent(messages.ai.errors['quota-exceeded'])
    expect(problem).toHaveTextContent(/Hạn mức được làm mới lúc/)
    expect(screen.getByTestId('ai-input')).toHaveValue('A library')
  })

  it('reports a stream that breaks off', async () => {
    fakeApi({
      ...session,
      [CLARIFY]: () => json({ questions: [] }),
      [DRAFT]: () => draftStream(['delta', { text: 'Member Workflow:' }]),
    })
    const { user } = setup()
    await send(user, 'A library')
    expect(await screen.findByTestId('ai-writer-problem-text')).toHaveTextContent(writer.streamLost)
  })

  it('stops the draft: the request is aborted and the original goes back to the composer', async () => {
    let signal: AbortSignal | null | undefined
    const stream = heldStream()
    fakeApi({
      ...session,
      [CLARIFY]: () => json({ questions: [] }),
      [DRAFT]: (request) => {
        signal = request.signal
        return stream.response
      },
    })
    const { user } = setup()
    await send(user, 'A library')
    stream.send('delta', { text: 'Member Workflow:' })
    await waitFor(() => expect(screen.getByTestId('ai-draft-text')).toHaveTextContent('Member Workflow:'))
    expect(screen.getByTestId('ai-input')).toBeDisabled()

    await user.click(screen.getByTestId('ai-cancel'))
    expect(signal?.aborted).toBe(true)
    expect(screen.getByTestId('ai-writer')).toHaveAttribute('data-phase', 'stopped')
    expect(screen.getByTestId('ai-writer-problem')).toHaveTextContent(writer.stopped)
    expect(screen.getByTestId('ai-input')).toHaveValue('A library')
    expect(screen.getByTestId('ai-input')).toBeEnabled()
  })

  it('leaves an open draft behind when the user sends something else', async () => {
    let clarifies = 0
    fakeApi({
      ...session,
      [CLARIFY]: () => {
        clarifies += 1
        return json({ questions: clarifies === 1 ? QUESTIONS : [] })
      },
      [DRAFT]: () => draftStream(...events(DRAFT_TEXT)),
    })
    const { user } = setup()
    await send(user, 'A library')
    await screen.findByTestId('ai-questions')
    await send(user, 'A cinema')
    await waitFor(() => expect(screen.getByTestId('ai-draft')).toHaveAttribute('data-status', 'done'))
    expect(screen.queryByTestId('ai-questions')).toBeNull()
    expect(within(screen.getByTestId('ai-writer')).getByTestId('ai-user-message')).toHaveTextContent('A cinema')
  })
})
