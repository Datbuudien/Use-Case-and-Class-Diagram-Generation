import { expect, type APIResponse, type Browser, type BrowserContext, type Page } from '@playwright/test'
import { randomUUID } from 'node:crypto'
import { addNamedNode, namedNode, waitForEditor } from '../../support/editor'

// Driving the editor is the same work in every browser suite; the specs here keep importing it from one place.
export { addNamedNode, namedNode, waitForEditor }

const PASSWORD = 'correct horse battery staple'

/** One signed-in person with their own browser context — their own cookie jar, storage and sockets. */
export type Person = {
  context: BrowserContext
  id: string
  email: string
  displayName: string
  /** What the web app keeps in memory and sends on every call; the cookie in this context only refreshes it. */
  accessToken: string
}

/**
 * Everything goes through the web app's own origin rather than the gateway: the refresh cookie is SameSite=Strict,
 * so a call made from anywhere else would not carry it and the reload test would sign the person out for the wrong
 * reason.
 */
async function post(context: BrowserContext, path: string, data?: unknown, accessToken?: string): Promise<APIResponse> {
  for (let attempt = 1; ; attempt++) {
    const response = await context.request.post(path, {
      ...(data === undefined ? {} : { data }),
      ...(accessToken === undefined ? {} : { headers: { Authorization: `Bearer ${accessToken}` } }),
    })
    if (response.status() !== 429 || attempt === 4) return response
    // A suite that registers several accounts from one address trips the login throttle the same way somebody
    // guessing passwords would. Waiting is what a well-behaved client does.
    const retryAfter = Number(response.headers()['retry-after'] ?? 1)
    await new Promise((resume) => setTimeout(resume, Math.max(retryAfter, 1) * 1000))
  }
}

/** Registers and signs in through the API of the running platform, leaving the session in this browser context. */
export async function signUp(browser: Browser, displayName: string): Promise<Person> {
  const context = await browser.newContext()
  const email = `w54-${randomUUID()}@uml.local`

  const created = await post(context, '/api/auth/register', { email, password: PASSWORD, displayName })
  expect(created.status(), await created.text()).toBe(201)
  const { id } = (await created.json()) as { id: string }

  // Registering creates the account; the session, and with it the refresh cookie this context keeps, starts here.
  const signedIn = await post(context, '/api/auth/login', { email, password: PASSWORD })
  expect(signedIn.status(), await signedIn.text()).toBe(200)
  const { accessToken } = (await signedIn.json()) as { accessToken: string }

  return { context, id, email, displayName, accessToken }
}

export async function createProject(person: Person, name: string): Promise<string> {
  const response = await post(person.context, '/api/projects', { name }, person.accessToken)
  expect(response.status(), await response.text()).toBe(201)
  return ((await response.json()) as { id: string }).id
}

export async function createShareLink(person: Person, projectId: string, role: 'editor' | 'viewer'): Promise<string> {
  const response = await post(person.context, `/api/projects/${projectId}/share-links`, { role }, person.accessToken)
  expect(response.status(), await response.text()).toBe(201)
  return ((await response.json()) as { token: string }).token
}

/** How somebody joins a project in the product: they open a link that was shared with them. */
export async function redeemShareLink(person: Person, token: string, expectedRole: string): Promise<string> {
  const response = await post(person.context, `/api/share/${token}/redeem`, undefined, person.accessToken)
  expect(response.status(), await response.text()).toBe(200)
  const redeemed = (await response.json()) as { projectId: string; role: string }
  expect(redeemed.role).toBe(expectedRole)
  return redeemed.projectId
}

/** Opens the editor of a project and waits until the document has arrived from the server. */
export async function openEditor(person: Person, projectId: string): Promise<Page> {
  const page = await person.context.newPage()
  await page.goto(`/p/${projectId}`)
  await waitForEditor(page)
  return page
}
