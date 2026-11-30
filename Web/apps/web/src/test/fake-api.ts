import { vi } from 'vitest'

/** One canned answer per path, in place of the platform behind the gateway. */
export type Route = (request: { url: string; method: string; body: unknown; signal?: AbortSignal | null }) => Response

export const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })

export const problem = (status: number, code: string) =>
  new Response(JSON.stringify({ type: `https://uml-collab.local/problems/${code}`, status, detail: code }), {
    status,
    headers: { 'Content-Type': 'application/problem+json' },
  })

/**
 * Installs a fetch that answers from a table of `METHOD /path` handlers and records what was asked. An unlisted path
 * fails the test loudly rather than quietly returning something plausible.
 */
export function fakeApi(routes: Record<string, Route>) {
  const seen: string[] = []
  const fetchMock = vi.fn<typeof fetch>((input, init) => {
    const url = String(input)
    const method = init?.method ?? 'GET'
    const key = `${method} ${url}`
    seen.push(key)
    const route = routes[key]
    if (!route) return Promise.reject(new Error(`the app called ${key}, which this test did not expect`))
    const body = typeof init?.body === 'string' ? (JSON.parse(init.body) as unknown) : undefined
    return Promise.resolve(route({ url, method, body, signal: init?.signal }))
  })
  vi.stubGlobal('fetch', fetchMock)
  return { seen, calledWith: (key: string) => seen.filter((call) => call === key).length }
}
