import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { z } from 'zod'
import { getAccessToken, resetAccessTokenForTests, setAccessToken } from './access-token'
import { api } from './http'
import { ApiError } from './problem'

const Project = z.object({ id: z.string(), name: z.string() })

const json = (status: number, body: unknown) =>
  new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })

const problem = (status: number, code: string) =>
  new Response(JSON.stringify({ type: `https://uml-collab.local/problems/${code}`, status, detail: 'nope' }), {
    status,
    headers: { 'Content-Type': 'application/problem+json' },
  })

const fetchMock = vi.fn<typeof fetch>()

/** Every request the app made, as `METHOD /path`. */
const calls = () => fetchMock.mock.calls.map(([input, init]) => `${init?.method ?? 'GET'} ${String(input)}`)

/** The nth request, with a useful message when it was never made. */
const callAt = (index: number) => {
  const call = fetchMock.mock.calls[index]
  if (call === undefined) throw new Error(`fetch was called ${fetchMock.mock.calls.length} times, wanted ${index + 1}`)
  return { url: String(call[0]), headers: new Headers(call[1]?.headers), init: call[1] }
}

beforeEach(() => {
  resetAccessTokenForTests()
  fetchMock.mockReset()
  vi.stubGlobal('fetch', fetchMock)
})

afterEach(() => vi.unstubAllGlobals())

describe('api', () => {
  it('calls the gateway through this origin and validates the answer', async () => {
    setAccessToken('token-1')
    fetchMock.mockResolvedValueOnce(json(200, { id: 'p1', name: 'Hệ thống bán vé' }))

    await expect(api('/projects/p1', Project)).resolves.toEqual({ id: 'p1', name: 'Hệ thống bán vé' })

    const call = callAt(0)
    expect(call.url).toBe('/api/projects/p1')
    expect(call.headers.get('Authorization')).toBe('Bearer token-1')
    expect(call.init?.credentials).toBe('include')
  })

  it('sends no authorization header before anybody has signed in', async () => {
    fetchMock.mockResolvedValueOnce(json(200, { id: 'p1', name: 'x' }))

    await api('/projects/p1', Project)

    expect(callAt(0).headers.has('Authorization')).toBe(false)
  })

  it('refuses an answer that does not match the schema', async () => {
    fetchMock.mockResolvedValueOnce(json(200, { id: 'p1' }))

    await expect(api('/projects/p1', Project)).rejects.toThrow()
  })

  it('reads the problem code of a failure', async () => {
    fetchMock.mockResolvedValueOnce(problem(403, 'forbidden'))

    const failure = await api('/projects/p1', Project).catch((error: unknown) => error)

    expect(failure).toBeInstanceOf(ApiError)
    expect((failure as ApiError).status).toBe(403)
    expect((failure as ApiError).code).toBe('forbidden')
  })

  it('survives a failure that is not a problem document', async () => {
    fetchMock.mockResolvedValueOnce(new Response('<html>502</html>', { status: 502 }))

    const failure = (await api('/projects/p1', Project).catch((error: unknown) => error)) as ApiError

    expect(failure.status).toBe(502)
    expect(failure.problem).toBeNull()
  })

  it('expects no body from a 204', async () => {
    fetchMock.mockResolvedValueOnce(new Response(null, { status: 204 }))

    await expect(api('/projects/p1', z.undefined(), { method: 'DELETE' })).resolves.toBeUndefined()
  })
})

describe('api when the access token has expired', () => {
  it('refreshes once, then repeats the call with the new token', async () => {
    setAccessToken('expired')
    fetchMock
      .mockResolvedValueOnce(problem(401, 'unauthorized'))
      .mockResolvedValueOnce(json(200, { accessToken: 'fresh', expiresIn: 900 }))
      .mockResolvedValueOnce(json(200, { id: 'p1', name: 'again' }))

    await expect(api('/projects/p1', Project)).resolves.toEqual({ id: 'p1', name: 'again' })

    expect(calls()).toEqual(['GET /api/projects/p1', 'POST /api/auth/refresh', 'GET /api/projects/p1'])
    expect(callAt(2).headers.get('Authorization')).toBe('Bearer fresh')
    expect(getAccessToken()).toBe('fresh')
  })

  /** The loop this guards against would hammer the gateway and keep rotating the refresh token away from us. */
  it('gives up after one refresh instead of looping', async () => {
    setAccessToken('expired')
    fetchMock
      .mockResolvedValueOnce(problem(401, 'unauthorized'))
      .mockResolvedValueOnce(json(200, { accessToken: 'fresh', expiresIn: 900 }))
      .mockResolvedValueOnce(problem(401, 'unauthorized'))

    await expect(api('/projects/p1', Project)).rejects.toBeInstanceOf(ApiError)

    expect(calls()).toEqual(['GET /api/projects/p1', 'POST /api/auth/refresh', 'GET /api/projects/p1'])
  })

  it('does not retry when the session is gone', async () => {
    setAccessToken('expired')
    fetchMock.mockResolvedValueOnce(problem(401, 'unauthorized')).mockResolvedValueOnce(problem(401, 'invalid-refresh'))

    await expect(api('/projects/p1', Project)).rejects.toBeInstanceOf(ApiError)

    expect(calls()).toEqual(['GET /api/projects/p1', 'POST /api/auth/refresh'])
    expect(getAccessToken()).toBeNull()
  })

  /**
   * Refresh tokens rotate and a reused one revokes the whole family, so three pages loading at once must not send
   * three refreshes: two of them would arrive with a token that has already been spent.
   */
  it('refreshes once for several calls that expire together', async () => {
    setAccessToken('expired')
    fetchMock.mockImplementation((input, init) => {
      const url = String(input)
      if (url === '/api/auth/refresh') return Promise.resolve(json(200, { accessToken: 'fresh', expiresIn: 900 }))
      const authorized = new Headers(init?.headers).get('Authorization') === 'Bearer fresh'
      return Promise.resolve(authorized ? json(200, { id: 'p1', name: url }) : problem(401, 'unauthorized'))
    })

    await Promise.all([api('/projects/a', Project), api('/projects/b', Project), api('/projects/c', Project)])

    expect(calls().filter((call) => call === 'POST /api/auth/refresh')).toHaveLength(1)
  })
})
