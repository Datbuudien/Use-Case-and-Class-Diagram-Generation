import { afterEach, describe, expect, it, vi } from 'vitest'
import { resetAccessTokenForTests, setAccessToken } from '@/shared/api/access-token'
import { ApiError } from '@/shared/api/problem'
import { fakeApi, json, problem } from '@/test/fake-api'
import { clarifyRequirements, DraftFailed, DraftStreamLost, streamDraft } from './requirements-api'

const DRAFT = 'POST /api/ai/requirements/draft'
const REQUEST = { projectId: 'p1', prompt: 'A library', language: 'en' as const }
const DONE = { text: 'Member Workflow:\n* x', words: 3, model: 'uml-writer-ollama', tokensIn: 9, tokensOut: 4 }

/** The stream as the network may cut it: in pieces that split events, lines and even multi-byte letters. */
function chunked(text: string, size: number) {
  const bytes = new TextEncoder().encode(text)
  return new Response(
    new ReadableStream({
      start(controller) {
        for (let i = 0; i < bytes.length; i += size) controller.enqueue(bytes.slice(i, i + size))
        controller.close()
      },
    }),
    { headers: { 'Content-Type': 'text/event-stream' } },
  )
}

const event = (name: string, data: object) => `event: ${name}\ndata: ${JSON.stringify(data)}\n\n`

afterEach(() => {
  vi.unstubAllGlobals()
  resetAccessTokenForTests()
})

describe('streamDraft', () => {
  it('passes the pieces on in order, across any chunking, and resolves with the done event', async () => {
    const body =
      ': ping\n\n' +
      event('delta', { text: 'Quy trình của ' }) +
      event('delta', { text: 'độc giả:\n' }) +
      event('surprise', { ignored: true }) +
      event('reset', { reason: 'output.json' }) +
      event('delta', { text: 'Member' }) +
      event('done', { ...DONE, warnings: 'not a list' })
    for (const size of [1, 7, 4096]) {
      fakeApi({ [DRAFT]: () => chunked(body, size) })
      const seen: string[] = []
      const done = await streamDraft(REQUEST, {
        onDelta: (text) => seen.push(text),
        onReset: () => seen.push('<reset>'),
      })
      expect(seen).toEqual(['Quy trình của ', 'độc giả:\n', '<reset>', 'Member'])
      // An unreadable warnings list is no reason to lose the draft.
      expect(done).toEqual({ ...DONE, warnings: [] })
    }
  })

  it('sends the request with the token and refreshes it once on 401', async () => {
    setAccessToken('old')
    const headers: string[] = []
    let calls = 0
    vi.stubGlobal(
      'fetch',
      vi.fn<typeof fetch>((input, init) => {
        const url = String(input)
        if (url === '/api/auth/refresh') return Promise.resolve(json({ accessToken: 'new', expiresIn: 900 }))
        calls += 1
        headers.push(new Headers(init?.headers).get('Authorization') ?? '')
        expect(JSON.parse(String(init?.body))).toEqual(REQUEST)
        return Promise.resolve(calls === 1 ? problem(401, 'unauthorized') : chunked(event('done', DONE), 64))
      }),
    )
    await expect(streamDraft(REQUEST, { onDelta: () => {}, onReset: () => {} })).resolves.toMatchObject(DONE)
    expect(headers).toEqual(['Bearer old', 'Bearer new'])
  })

  it('rejects a refused request with its problem, an error event with its code, a cut stream as lost', async () => {
    fakeApi({ [DRAFT]: () => problem(403, 'forbidden') })
    const refused = streamDraft(REQUEST, { onDelta: () => {}, onReset: () => {} })
    await expect(refused).rejects.toBeInstanceOf(ApiError)
    await expect(refused).rejects.toMatchObject({ status: 403, code: 'forbidden' })

    fakeApi({ [DRAFT]: () => chunked(event('error', { code: 'model-timeout', message: 'slow' }), 16) })
    await expect(streamDraft(REQUEST, { onDelta: () => {}, onReset: () => {} })).rejects.toEqual(
      new DraftFailed('model-timeout'),
    )

    fakeApi({ [DRAFT]: () => chunked(event('delta', { text: 'Member' }), 16) })
    await expect(streamDraft(REQUEST, { onDelta: () => {}, onReset: () => {} })).rejects.toBeInstanceOf(DraftStreamLost)
  })
})

describe('clarifyRequirements', () => {
  it('returns the questions, and refuses an answer with more than three', async () => {
    const questions = [{ id: 'q1', text: 'Who?', suggestions: ['Members'] }]
    fakeApi({ 'POST /api/ai/requirements/clarify': () => json({ questions }) })
    await expect(clarifyRequirements(REQUEST)).resolves.toEqual(questions)

    fakeApi({
      'POST /api/ai/requirements/clarify': () =>
        json({ questions: [...questions, ...questions, ...questions, ...questions] }),
    })
    await expect(clarifyRequirements(REQUEST)).rejects.toThrow()
  })
})
