// The daily AI token quota end to end, on the stack from docker compose: a person runs the AI once and sees it on
// their usage page; an administrator lowers that person's limit below what they already spent, from the admin
// dashboard; back in the editor the AI panel says the quota is used up, and a new request is refused by the platform
// with the time the quota starts over.
import { expect, test } from '@playwright/test'
import { randomUUID } from 'node:crypto'
import { waitForEditor } from '../support/editor'
import { generate, openAiPanel } from './support/ai'
import { createProject, signInAdmin, signUp } from './support/app'

const vi = {
  quotaExceeded: 'Bạn đã dùng hết hạn mức token AI hôm nay.',
  quotaResets: /Hạn mức được làm mới lúc \d{1,2}:\d{2}/,
  saved: 'Đã lưu hạn mức.',
  cleared: 'Đã đưa về hạn mức mặc định.',
  ownLimit: 'đang có hạn mức riêng',
  defaultLimit: 'đang theo mặc định',
} as const

const PROJECT = 'Hạn mức AI'

test('usage page, an administrator lowers the limit, the AI panel and the platform refuse the next run', async ({
  browser,
}) => {
  test.setTimeout(300_000)
  const person = await signUp(browser, 'Người dùng hạn mức')
  const { page } = person
  const projectId = await createProject(person, PROJECT)
  await waitForEditor(page)

  await test.step('the AI panel keeps the quota out of sight while there is room, and the AI runs', async () => {
    const quota = page
      .waitForResponse((r) => r.url().endsWith('/api/stats/me/quota'), { timeout: 15_000 })
      .catch(() => null)
    const panel = await openAiPanel(page)
    await quota
    await expect(panel.getByTestId('quota-banner')).toHaveCount(0)
    // A prompt of its own: a repeated one is answered from LiteLLM's cache, which spends no quota and no tokens.
    await generate(page, `A small library lends books to its members (run ${randomUUID()}).`)
  })

  const email = await test.step('the usage page shows what the run spent and the job itself', async () => {
    await page.getByTestId('back-to-projects').click()
    await page.getByTestId('nav-usage').click()
    await page.waitForURL('**/usage')

    // The quota counter is written by the AI service with every call; the daily totals arrive through RabbitMQ and
    // the stats service a moment later.
    const meter = page.getByRole('meter')
    await expect(meter).toBeVisible()
    expect(Number(await meter.getAttribute('aria-valuenow'))).toBeGreaterThan(0)
    await expect(async () => {
      await page.reload()
      await expect(page.getByTestId('usage-total-tokens-value')).not.toHaveText('0', { timeout: 2_000 })
    }).toPass({ timeout: 30_000 })

    const job = page.getByTestId('recent-job').first()
    await expect(job).toHaveAttribute('data-task', 'generate')
    await expect(job).toHaveAttribute('data-status', 'succeeded')
    await expect(job.getByRole('link', { name: PROJECT })).toHaveAttribute('href', `/p/${projectId}`)

    // The account is shown by its email: that is what the administrator types.
    const shown = (await page.getByTestId('account-email').textContent())?.trim() ?? ''
    expect(shown).toContain('@')
    return shown
  })

  const admin = await signInAdmin(browser)

  await test.step('an administrator gives that account a limit below what it already spent', async () => {
    const { page: adminPage } = admin
    await adminPage.getByTestId('nav-admin').click()
    await adminPage.waitForURL('**/admin')
    await expect(adminPage.getByTestId('admin-kpis')).toBeVisible()
    await expect(adminPage.getByTestId('kpi-tokens-value')).not.toHaveText('0')

    const editor = adminPage.getByTestId('quota-editor')
    // Typed and acted on straight away: no lookup step before the change.
    await editor.getByTestId('quota-email').fill(email)
    await editor.getByTestId('quota-limit').fill('1')
    await editor.getByTestId('quota-save').click()
    await expect(adminPage.getByText(vi.saved)).toBeVisible()
    await expect(editor.getByTestId('quota-current')).toHaveAttribute('data-limit', '1')
    await expect(editor.getByTestId('quota-current')).toContainText(vi.ownLimit)
    await expect(editor.getByTestId('quota-current')).toContainText(email)
  })

  await test.step('back in the editor, the panel says the quota is used up', async () => {
    await page.goto(`/p/${projectId}`)
    await waitForEditor(page)
    const panel = await openAiPanel(page)
    const banner = panel.getByTestId('quota-banner')
    await expect(banner).toHaveAttribute('data-level', 'exceeded')
    await expect(banner).toHaveAttribute('role', 'alert')
    await expect(banner).toContainText(vi.quotaExceeded)
  })

  await test.step('a new run is refused by the platform, with the time the quota starts over', async () => {
    const panel = await openAiPanel(page)
    await panel.getByTestId('ai-mode-generate').click()
    await panel.getByTestId('ai-input').fill('A cinema sells tickets online.')
    const refused = page.waitForResponse((r) => r.request().method() === 'POST' && r.url().endsWith('/api/ai/jobs'))
    // A short request: straight to the job, past the requirements writer.
    await panel.getByTestId('ai-direct').click()
    // The project already holds both diagrams, so the panel first asks before replacing them.
    await panel.getByTestId('ai-confirm-replace-yes').click()

    const response = await refused
    expect(response.status()).toBe(429)
    expect(((await response.json()) as { type?: string }).type).toMatch(/\/quota-exceeded$/)
    const problem = panel.getByTestId('ai-problem')
    await expect(problem).toContainText(vi.quotaExceeded)
    await expect(problem).toContainText(vi.quotaResets)
    await expect(page.getByTestId('ai-progress')).toHaveAttribute('data-status', 'failed')
  })

  await test.step('the administrator puts the account back on the default limit', async () => {
    const editor = admin.page.getByTestId('quota-editor')
    await editor.getByTestId('quota-reset').click()
    await expect(admin.page.getByText(vi.cleared)).toBeVisible()
    await expect(editor.getByTestId('quota-current')).toContainText(vi.defaultLimit)
  })

  await admin.context.close()
  await person.context.close()
})
