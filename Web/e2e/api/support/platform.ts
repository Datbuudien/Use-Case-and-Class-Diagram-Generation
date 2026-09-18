import { expect, request, type APIRequestContext, type APIResponse } from '@playwright/test'
import { randomUUID } from 'node:crypto'
import { gatewayUrl } from '../../playwright.api.config'

const PASSWORD = 'correct horse battery staple'

/** One signed-in account with its own cookie jar, exactly like one browser. */
export type Account = {
  api: APIRequestContext
  id: string
  email: string
  displayName: string
  accessToken: string
}

/**
 * Posts to one of the rate limited auth endpoints, and does what any well-behaved client does when it is told to
 * slow down: waits the `Retry-After` it was given and tries again. A whole suite signing in from one machine
 * legitimately trips that limit; raising the limit to make the suite pass would throw away the protection instead.
 */
export async function postAuth(
  api: APIRequestContext,
  path: string,
  options: { data?: unknown; headers?: Record<string, string> } = {},
  attempts = 3,
): Promise<APIResponse> {
  for (let attempt = 1; ; attempt++) {
    const response = await api.post(path, options)
    if (response.status() !== 429 || attempt === attempts) return response
    const retryAfter = Number(response.headers()['retry-after'] ?? 1)
    await new Promise((resume) => setTimeout(resume, Math.max(retryAfter, 1) * 1000))
  }
}

/** A fresh context, so each account keeps its own refresh cookie. */
export const newContext = (): Promise<APIRequestContext> => request.newContext({ baseURL: gatewayUrl })

export async function registerAccount(displayName: string): Promise<Account> {
  const api = await newContext()
  const email = `w44-${randomUUID()}@uml.local`

  const created = await postAuth(api, '/api/auth/register', { data: { email, password: PASSWORD, displayName } })
  expect(created.status(), await created.text()).toBe(201)
  const { id } = (await created.json()) as { id: string }

  // Registering creates the account; the session (and the refresh cookie) starts with the sign-in that follows.
  const accessToken = await signIn(api, email)
  return { api, id, email, displayName, accessToken }
}

export async function signIn(api: APIRequestContext, email: string): Promise<string> {
  const response = await postAuth(api, '/api/auth/login', { data: { email, password: PASSWORD } })
  expect(response.status(), await response.text()).toBe(200)
  return ((await response.json()) as { accessToken: string }).accessToken
}

export const bearer = (accessToken: string) => ({ Authorization: `Bearer ${accessToken}` })

export async function createProject(account: Account, name: string): Promise<string> {
  const response = await account.api.post('/api/projects', {
    headers: bearer(account.accessToken),
    data: { name },
  })
  expect(response.status(), await response.text()).toBe(201)
  return ((await response.json()) as { id: string }).id
}

export async function createShareLink(account: Account, projectId: string, role: 'editor' | 'viewer'): Promise<string> {
  const response = await account.api.post(`/api/projects/${projectId}/share-links`, {
    headers: bearer(account.accessToken),
    data: { role },
  })
  expect(response.status(), await response.text()).toBe(201)
  return ((await response.json()) as { token: string }).token
}

/** The refresh cookie of a context, which is what a reload would send. */
export async function refreshCookie(api: APIRequestContext): Promise<string> {
  const { cookies } = await api.storageState()
  const cookie = cookies.find((candidate) => candidate.name === 'refresh_token')
  expect(cookie, 'the refresh cookie should have been set').toBeDefined()
  return cookie!.value
}

/** Reads the claims of a JWT without verifying it — the services do the verifying; a test only inspects. */
export function claimsOf(token: string): Record<string, unknown> {
  const payload = token.split('.')[1]
  expect(payload, 'a JWT has three parts').toBeDefined()
  return JSON.parse(Buffer.from(payload!, 'base64url').toString('utf8')) as Record<string, unknown>
}
