// The product as a person meets it: every step below goes through the interface — the sign-up form, the dashboard,
// the palette, the share dialog — and never through the API. Anything these helpers do that a person could not do
// would let the suite pass over a broken product.
import { expect, type Browser, type BrowserContext, type Locator, type Page } from '@playwright/test'
import { randomUUID } from 'node:crypto'

const PASSWORD = 'correct horse battery staple'

/** What the Vietnamese interface says. Reading it here is part of the test: the app ships in Vietnamese. */
export const vi = {
  signUp: 'Tạo tài khoản',
  signIn: 'Đăng nhập',
  emailTaken: 'Email này đã được dùng.',
  backToProjects: 'Về danh sách dự án',
} as const

/** Made an administrator by the e2e overlay of the stack (ADMIN_EMAILS in infra/docker-compose.e2e.yml). */
export const ADMIN_EMAIL = 'e2e-admin@uml.local'

/** One person with their own browser context: their own cookie jar, storage and sockets. */
export type Person = {
  context: BrowserContext
  page: Page
  email: string
  displayName: string
}

/** Creates an account through the sign-up form, which signs the new account in and lands on the dashboard. */
export async function signUp(browser: Browser, displayName: string): Promise<Person> {
  const context = await browser.newContext()
  const page = await context.newPage()
  const email = `w64-${randomUUID()}@uml.local`

  await page.goto('/register')
  await page.locator('#displayName').fill(displayName)
  await page.locator('#email').fill(email)
  await page.locator('#password').fill(PASSWORD)
  await page.getByRole('button', { name: vi.signUp }).click()

  // Registering only creates the account; the web app signs it in straight after, and that is what has to be
  // visible here — a new account left on the sign-in form is the regression this guards (KI-031).
  await expect(page.getByTestId('project-create')).toBeVisible()
  await expect(page.getByText(displayName)).toBeVisible()
  return { context, page, email, displayName }
}

/**
 * Signs the administrator of the suite in, creating the account on the first run against a fresh stack: the account
 * outlives the run in the auth database, so later runs find its email taken and sign in instead.
 */
export async function signInAdmin(browser: Browser): Promise<Person> {
  const context = await browser.newContext()
  const page = await context.newPage()
  const displayName = 'Quản trị e2e'

  await page.goto('/register')
  await page.locator('#displayName').fill(displayName)
  await page.locator('#email').fill(ADMIN_EMAIL)
  await page.locator('#password').fill(PASSWORD)
  await page.getByRole('button', { name: vi.signUp }).click()

  const signedIn = page.getByTestId('project-create')
  const taken = page.getByText(vi.emailTaken)
  await expect(signedIn.or(taken)).toBeVisible()
  if (await taken.isVisible()) {
    await page.goto('/login')
    await page.locator('#email').fill(ADMIN_EMAIL)
    await page.locator('#password').fill(PASSWORD)
    await page.getByRole('button', { name: vi.signIn, exact: true }).click()
    await expect(signedIn).toBeVisible()
  }
  // Only an account holding the ADMIN role is offered the administration page.
  await expect(page.getByTestId('nav-admin')).toBeVisible()
  return { context, page, email: ADMIN_EMAIL, displayName }
}

/** Creates a project from the dashboard. It opens straight away, so the caller lands in the editor. */
export async function createProject(person: Person, name: string): Promise<string> {
  const { page } = person
  await page.getByTestId('project-create').click()
  await page.locator('#create-project-name').fill(name)
  await page.getByTestId('create-project-submit').click()

  await page.waitForURL(/\/p\/[0-9a-f-]+$/)
  const projectId = new URL(page.url()).pathname.split('/').pop()
  if (!projectId) throw new Error(`no project id in ${page.url()}`)
  return projectId
}

/** The card of one project on the dashboard. */
export const projectCard = (page: Page, projectId: string) => page.locator(`[data-project-id="${projectId}"]`)

/** Opens a project from the dashboard by clicking its name, as a person would. */
export async function openProject(person: Person, projectId: string): Promise<void> {
  await projectCard(person.page, projectId).getByRole('link').click()
  await person.page.waitForURL(`**/p/${projectId}`)
}

/**
 * Creates an invitation link for a project and returns its address. The raw token only exists in the answer that
 * created it — it is stored hashed — so the dialog shows the address once, which is where this reads it.
 */
export async function createShareLink(person: Person, projectId: string, role: 'editor' | 'viewer'): Promise<string> {
  const { page } = person
  await projectCard(page, projectId).getByTestId('project-share').click()
  await page.locator('#share-role').selectOption(role)
  await page.getByTestId('share-create').click()

  await expect(page.getByTestId('share-new-link')).toBeVisible()
  const url = await page.locator('#share-new-url').inputValue()
  expect(url).toContain('/share/')
  await page.keyboard.press('Escape')
  await expect(page.getByTestId('share-new-link')).toBeHidden()
  return url
}

/** Picks the kind of relation the next connection will make. */
export async function chooseRelation(page: Page, relation: string): Promise<void> {
  await page.locator('#relation-tool').click()
  await page.getByRole('option', { name: relation, exact: true }).click()
}

/**
 * Draws a relation between two nodes by dragging from one connection point to another, which is the only way to
 * make one in the product. Connection points appear on hover and the drag reveals them.
 */
export async function drawRelation(page: Page, from: Locator, to: Locator): Promise<void> {
  const edges = page.getByTestId('diagram-canvas').locator('.react-flow__edge')
  const before = await edges.count()
  // Everything in view first: a connection point outside the viewport cannot be dragged to.
  await page.locator('.react-flow__controls-fitview').click()
  await from.locator('.react-flow__handle-bottom.source').dragTo(to.locator('.react-flow__handle-top.source'))
  await expect(edges).toHaveCount(before + 1)
}

/** Fills a field of the inspector for the element that is selected, and commits it the way Enter does. */
export async function setInspectorField(page: Page, label: string, value: string): Promise<void> {
  const field = page.getByTestId('inspector').getByLabel(label, { exact: true })
  await field.fill(value)
  await field.press('Enter')
}
