// A short request on the stack from docker compose: the requirements writer of the e2e overlay (infra/mock-llm,
// alias uml-writer) asks its three fixed questions, drafts its fixed bike-rental requirements, and the approved draft
// — not the six-word request — becomes the prompt of the generate job, which writes both diagrams.
import { expect, test } from '@playwright/test'
import type { ClassDiagram, UseCaseDiagram } from '@uml/diagram-core'
import { waitForEditor } from '../support/editor'
import { exportIr, lintOf, openAiPanel, openTab, runJob } from './support/ai'
import { createProject, signUp } from './support/app'

const REQUEST = 'tạo cho tôi sơ đồ thuê xe đạp'

test('a short request: questions, a streamed draft, then both diagrams from the approved draft', async ({
  browser,
}) => {
  test.setTimeout(240_000)
  const person = await signUp(browser, 'Người nhắn ngắn')
  await createProject(person, 'Thuê xe đạp (câu ngắn)')
  const { page } = person
  await waitForEditor(page)
  const panel = await openAiPanel(page)

  await test.step('the short request goes to the writer, which asks three questions', async () => {
    await panel.getByTestId('ai-mode-generate').click()
    await panel.getByTestId('ai-input').fill(REQUEST)
    await expect(panel.getByTestId('ai-writer-hint')).toBeVisible()
    const clarify = page.waitForResponse((r) => r.url().endsWith('/api/ai/requirements/clarify'))
    await panel.getByTestId('ai-send').click()
    expect((await clarify).status()).toBe(200)

    const card = panel.getByTestId('ai-questions')
    await expect(card.getByTestId('ai-question')).toHaveCount(3)
    await expect(card.getByTestId('ai-question').first()).toContainText('Ai sử dụng hệ thống?')
    await expect(panel.getByTestId('ai-input')).toHaveValue('')
  })

  const draft = await test.step('the answers go with the draft request, and the draft streams in', async () => {
    const card = panel.getByTestId('ai-questions')
    const [who, , rules] = await card.getByTestId('ai-question').all()
    await who!.getByRole('button', { name: 'Người thuê xe' }).click()
    await rules!.getByTestId('ai-answer').fill('Tính phí theo mỗi 30 phút')
    const requested = page.waitForRequest((r) => r.url().endsWith('/api/ai/requirements/draft'))
    await card.getByTestId('ai-questions-continue').click()

    const body = (await requested).postDataJSON() as { prompt: string; language: string; answers: unknown[] }
    expect(body).toMatchObject({ prompt: REQUEST, language: 'vi' })
    expect(body.answers).toEqual([
      { questionId: 'q1', question: 'Ai sử dụng hệ thống?', answer: 'Người thuê xe' },
      { questionId: 'q3', question: 'Hệ thống cần tuân theo quy định nào?', answer: 'Tính phí theo mỗi 30 phút' },
    ])

    const proposal = panel.getByTestId('ai-draft')
    await expect(proposal).toHaveAttribute('data-status', 'done', { timeout: 60_000 })
    const text = (await panel.getByTestId('ai-draft-text').textContent()) ?? ''
    // The mock thinks aloud unless thinking is off: the draft must start with its first section, nothing before.
    expect(text.startsWith('Quy trình của người thuê xe:')).toBe(true)
    expect(text).toContain('Quy tắc nghiệp vụ:')
    await expect(panel.getByTestId('ai-draft-words')).toContainText('từ')
    return text
  })

  const run = await test.step('the approved draft is the prompt of the generate job', async () => {
    const created = page.waitForRequest((r) => r.method() === 'POST' && r.url().endsWith('/api/ai/jobs'))
    const result = await runJob(page, async () => {
      await panel.getByTestId('ai-draft-use').click()
      const confirm = panel.getByTestId('ai-confirm-replace-yes')
      if (await confirm.isVisible().catch(() => false)) await confirm.click()
    })
    expect((await created).postDataJSON()).toMatchObject({ task: 'generate', prompt: draft, language: 'vi' })
    await expect(panel.getByTestId('ai-writer')).toHaveCount(0)
    return result
  })

  await test.step('both diagrams appear, lint-clean', async () => {
    expect(new Set(run.changeSet.map((change) => change.diagram))).toEqual(new Set(['usecase', 'class']))
    await openTab(page, 'Use Case')
    const usecase = await exportIr<UseCaseDiagram>(page)
    expect(usecase.actors.map((actor) => actor.name)).toEqual(['Rider', 'Station Operator', 'Card Processor'])
    expect(lintOf(usecase)).toEqual([])
    await openTab(page, 'Class')
    const classes = await exportIr<ClassDiagram>(page)
    expect(classes.classes.length).toBeGreaterThan(3)
    expect(lintOf(classes)).toEqual([])
  })

  await person.context.close()
})

// writer-1.1 (W15.1): when the writer's self-check changes the draft, the stream says `reset` and sends the corrected
// text; the panel shows only the corrected text. The mock asks nothing for `[mock:no-questions]` and its check adds
// one bullet for `[mock:check-changes]` (infra/mock-llm WRITER_CHECKED); without the marker it returns the same text.
test('a self-check that corrects the draft replaces the streamed text', async ({ browser }) => {
  test.setTimeout(120_000)
  const person = await signUp(browser, 'Người soát bản đề')
  await createProject(person, 'Thuê xe đạp (tự soát)')
  const { page } = person
  await waitForEditor(page)
  const panel = await openAiPanel(page)
  await panel.getByTestId('ai-mode-generate').click()
  await panel.getByTestId('ai-input').fill(`${REQUEST} [mock:no-questions] [mock:check-changes]`)
  const streamed = page.waitForResponse((r) => r.url().endsWith('/api/ai/requirements/draft'))
  await panel.getByTestId('ai-send').click()

  const body = await (await streamed).text()
  const names = [...body.matchAll(/^event: (\w+)$/gm)].map((match) => match[1])
  expect(names.filter((name) => name !== 'delta')).toEqual(['reset', 'done'])
  const done = JSON.parse(body.slice(body.indexOf('event: done')).split('\ndata: ')[1]!.split('\n')[0]!) as {
    promptVersion: string
    check: { outcome: string }
  }
  expect(done).toMatchObject({ promptVersion: 'writer-1.1', check: { outcome: 'changed' } })

  await expect(panel.getByTestId('ai-draft')).toHaveAttribute('data-status', 'done', { timeout: 60_000 })
  const text = (await panel.getByTestId('ai-draft-text').textContent()) ?? ''
  expect(text.startsWith('Quy trình của người thuê xe:')).toBe(true)
  expect(text).toContain('Nhân viên trạm xác nhận từng báo hỏng của xe.')
  // The first draft was cleared by the reset, not left in front of the corrected one.
  expect(text.match(/Quy trình của người thuê xe:/g)).toHaveLength(1)
  await person.context.close()
})
