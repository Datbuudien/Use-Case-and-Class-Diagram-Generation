import { afterEach, describe, expect, it, vi } from 'vitest'
import { resetAccessTokenForTests, setAccessToken } from '@/shared/api/access-token'
import { parseSse, StreamLost, streamJobEvents, type JobEvent } from './job-events'

const encoder = new TextEncoder()

/** A text/event-stream response delivering the given chunks, then closing. */
const sse = (...chunks: string[]) =>
  new Response(
    new ReadableStream({
      start(controller) {
        for (const chunk of chunks) controller.enqueue(encoder.encode(chunk))
        controller.close()
      },
    }),
    { status: 200, headers: { 'Content-Type': 'text/event-stream' } },
  )

const event = (id: number, stage: string, extra: object = {}) =>
  `id: ${id}\r\nevent: ${stage}\r\ndata: ${JSON.stringify({ jobId: 'j1', stage, ...extra })}\r\n\r\n`

afterEach(() => {
  vi.unstubAllGlobals()
  resetAccessTokenForTests()
})

describe('parseSse', () => {
  it('returns complete events and keeps the unfinished tail', () => {
    const { events, rest } = parseSse(`${event(1, 'queued')}: ping\n\nid: 2\nevent: applying\ndata: {"sta`)
    expect(events).toEqual([{ id: '1', event: 'queued', data: '{"jobId":"j1","stage":"queued"}' }])
    expect(rest).toBe('id: 2\nevent: applying\ndata: {"sta')
  })

  it('joins multi-line data and skips comments', () => {
    expect(parseSse(': keep-alive\n\ndata: a\ndata: b\n\n').events).toEqual([
      { id: null, event: 'message', data: 'a\nb' },
    ])
  })
})

describe('streamJobEvents', () => {
  it('delivers events split anywhere across chunks, ending with the terminal one', async () => {
    const whole =
      event(1, 'queued') + event(2, 'generating_usecase') + event(3, 'done', { changeSet: [], snapshotId: 's' })
    const fetchMock = vi.fn<typeof fetch>(() =>
      Promise.resolve(sse(whole.slice(0, 37), whole.slice(37, 90), whole.slice(90))),
    )
    vi.stubGlobal('fetch', fetchMock)
    setAccessToken('token-1')

    const seen: JobEvent[] = []
    await streamJobEvents('j1', { onEvent: (e) => seen.push(e) })

    expect(seen.map((e) => e.stage)).toEqual(['queued', 'generating_usecase', 'done'])
    expect(seen[2]?.snapshotId).toBe('s')
    const [url, init] = fetchMock.mock.calls[0]!
    expect(url).toBe('/api/ai/jobs/j1/events')
    expect(new Headers(init?.headers).get('Authorization')).toBe('Bearer token-1')
  })

  it('resumes a dropped stream after the last event it received', async () => {
    const responses = [
      sse(event(1, 'queued'), event(2, 'generating_usecase')),
      sse(event(3, 'failed', { error: { code: 'model-timeout', message: 'x' } })),
    ]
    const fetchMock = vi.fn<typeof fetch>(() => Promise.resolve(responses.shift()!))
    vi.stubGlobal('fetch', fetchMock)

    const seen: string[] = []
    await streamJobEvents('j1', { onEvent: (e) => seen.push(e.stage), retryDelayMs: 1 })

    expect(seen).toEqual(['queued', 'generating_usecase', 'failed'])
    expect(new Headers(fetchMock.mock.calls[1]![1]?.headers).get('Last-Event-ID')).toBe('2')
  })

  it('refreshes an expired token once', async () => {
    let streams = 0
    const fetchMock = vi.fn<typeof fetch>((input) => {
      if (String(input) === '/api/auth/refresh') {
        return Promise.resolve(new Response(JSON.stringify({ accessToken: 'fresh', expiresIn: 900 }), { status: 200 }))
      }
      streams += 1
      return Promise.resolve(streams === 1 ? new Response('{}', { status: 401 }) : sse(event(1, 'cancelled')))
    })
    vi.stubGlobal('fetch', fetchMock)

    const seen: string[] = []
    await streamJobEvents('j1', { onEvent: (e) => seen.push(e.stage) })

    expect(seen).toEqual(['cancelled'])
    expect(new Headers(fetchMock.mock.calls[2]![1]?.headers).get('Authorization')).toBe('Bearer fresh')
  })

  it('gives up on a refusal instead of retrying it', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn<typeof fetch>(() =>
        Promise.resolve(
          new Response(JSON.stringify({ type: 'https://x/problems/not-found', status: 404 }), { status: 404 }),
        ),
      ),
    )
    await expect(streamJobEvents('j1', { onEvent: () => {} })).rejects.toMatchObject({ status: 404 })
  })

  it('stops reconnecting to a stream that keeps ending before the job does', async () => {
    const fetchMock = vi.fn<typeof fetch>(() => Promise.resolve(sse(event(1, 'queued'))))
    vi.stubGlobal('fetch', fetchMock)
    const seen: string[] = []
    await expect(
      streamJobEvents('j1', { onEvent: (e) => seen.push(e.stage), retries: 2, retryDelayMs: 1 }),
    ).rejects.toThrow(StreamLost)
    // The first stream brought `queued`; the replays after Last-Event-ID 1 brought nothing new.
    expect(seen).toEqual(['queued'])
    expect(fetchMock).toHaveBeenCalledTimes(3)
  })
})
