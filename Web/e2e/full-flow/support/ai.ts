// The AI panel as a person uses it, against the deterministic model of the e2e stack (infra/mock-llm): it answers a
// generation with ml/schema/samples/sample_011.json and an edit with a fixed change chosen by a marker in the
// instruction — none (create), [mock:rename], [mock:delete], [mock:mixed]. An edit message with several instructions
// (";", lines, bullets) is split by the mock writer at those separators, each step keeping its own marker.
import { readFile } from 'node:fs/promises'
import { expect, type Locator, type Page } from '@playwright/test'
import { lintClass, lintUseCase, type ClassDiagram, type UseCaseDiagram } from '@uml/diagram-core'

export type Change = {
  op: 'added' | 'updated' | 'deleted'
  diagram: 'usecase' | 'class'
  diagramId: string
  kind: string
  ref: string
  name: string
  key?: string
}

/** What the change set looks like in the panel: the sentence the interface builds from each entry. */
const OPS = { added: 'Đã thêm', updated: 'Đã cập nhật', deleted: 'Đã xoá' } as const
const KINDS: Record<string, string> = {
  system: 'hệ thống',
  actor: 'actor',
  usecase: 'use case',
  class: 'class',
  interface: 'interface',
  enum: 'enum',
  relation: 'quan hệ',
  constraint: 'ràng buộc',
  attribute: 'thuộc tính',
  method: 'phương thức',
  literal: 'giá trị enum',
}
export const sentence = (change: Change): string =>
  change.name ? `${OPS[change.op]} ${KINDS[change.kind]} ${change.name}` : `${OPS[change.op]} ${KINDS[change.kind]}`

export async function openAiPanel(page: Page): Promise<Locator> {
  const panel = page.getByTestId('ai-panel')
  if (!(await panel.isVisible())) await page.getByTestId('ai-panel-toggle').click()
  await expect(panel).toBeVisible()
  return panel
}

export async function openTab(page: Page, name: string): Promise<void> {
  await page.getByRole('tab', { name, exact: true }).click()
  await expect(page.getByRole('tab', { name, exact: true })).toHaveAttribute('aria-selected', 'true')
}

/** `steps`: the texts of the numbered steps the review card showed (empty for a one-instruction request). */
export type AiRun = { jobId: string; changeSet: Change[]; steps: string[] }

type JobEvent = {
  stage: string
  changeSet?: Change[]
  error?: unknown
  editSteps?: { index: number; text: string; status: string }[]
}

/** The events of a finished progress stream, in order. */
const eventsOf = (text: string): JobEvent[] =>
  text
    .replace(/\r\n/g, '\n')
    .split('\n\n')
    .map((block) => block.split('\n').find((line) => line.startsWith('data:')))
    .filter((line): line is string => line !== undefined)
    .map((line) => JSON.parse(line.slice(5)) as JobEvent)

/** A change without its document key: a dry run keys what it adds in its own copy, the apply keys it again. */
const withoutKey = (change: Change): Omit<Change, 'key'> => {
  const { key: _key, ...rest } = change
  return rest
}

/**
 * Runs one AI job from the panel and returns what the service reported at the end. The panel stops every run for
 * review: this waits for the proposal, checks that the panel shows exactly what was proposed, and applies it all.
 * The change sets are read from the very progress stream the panel reads (the `review` and `done` events), so the
 * test compares the interface with its own source — and what was written with what was proposed.
 */
export async function runJob(page: Page, submit: () => Promise<void>): Promise<AiRun> {
  const created = page.waitForResponse((r) => r.request().method() === 'POST' && r.url().endsWith('/api/ai/jobs'))
  const stream = page.waitForResponse((r) => /\/api\/ai\/jobs\/[^/]+\/events$/.test(r.url()))
  await submit()
  const { jobId } = (await (await created).json()) as { jobId: string }

  const card = page.getByTestId('ai-review')
  await expect(card).toBeVisible({ timeout: 120_000 })
  const shown = await listRows(card.getByTestId('ai-review-changes'))
  const steps = (await card.getByTestId('ai-review-step').allTextContents()).map((text) => text.trim())
  const approved = page.waitForResponse(
    (r) => r.request().method() === 'POST' && r.url().endsWith(`/api/ai/jobs/${jobId}/approve`),
  )
  await card.getByTestId('ai-review-apply').click()
  expect((await approved).status()).toBe(200)

  const events = eventsOf(await (await stream).text())
  const proposed = events.find((event) => event.stage === 'review')?.changeSet ?? []
  const done = events.find((event) => ['done', 'failed', 'cancelled'].includes(event.stage))
  expect(done, `job ${jobId} ended with ${JSON.stringify(done)}`).toMatchObject({ stage: 'done' })
  await expect(page.getByTestId('ai-progress')).toHaveAttribute('data-status', 'succeeded')
  const changeSet = done!.changeSet ?? []
  expect(shown).toEqual(expectedRows(proposed))
  expect(changeSet.map(withoutKey)).toEqual(proposed.map(withoutKey))
  // The steps on the card are the ones the review event named, in order.
  const named = events.find((event) => event.stage === 'review')?.editSteps ?? []
  expect(steps).toEqual(named.length > 1 ? named.map((step) => step.text) : [])
  return { jobId, changeSet, steps }
}

/** Starts a job from the panel and throws its proposal away; returns the job id once the run reads cancelled. */
export async function discardJob(page: Page, submit: () => Promise<void>): Promise<string> {
  const created = page.waitForResponse((r) => r.request().method() === 'POST' && r.url().endsWith('/api/ai/jobs'))
  await submit()
  const { jobId } = (await (await created).json()) as { jobId: string }
  const card = page.getByTestId('ai-review')
  await expect(card).toBeVisible({ timeout: 120_000 })
  await card.getByTestId('ai-review-discard').click()
  await expect(page.getByTestId('ai-progress')).toHaveAttribute('data-status', 'cancelled')
  await expect(card).toHaveCount(0)
  return jobId
}

/**
 * Generates from `requirements` as they are. A short text would first go through the requirements writer (questions,
 * then a draft — see writer.spec.ts); this takes the panel's "generate directly" link instead.
 */
export async function generate(page: Page, requirements: string): Promise<AiRun> {
  const panel = await openAiPanel(page)
  await panel.getByTestId('ai-mode-generate').click()
  await panel.getByTestId('ai-input').fill(requirements)
  return runJob(page, async () => {
    const direct = panel.getByTestId('ai-direct')
    await ((await direct.isVisible()) ? direct : panel.getByTestId('ai-send')).click()
    const confirm = panel.getByTestId('ai-confirm-replace-yes')
    if (await confirm.isVisible().catch(() => false)) await confirm.click()
  })
}

export async function edit(page: Page, instruction: string): Promise<AiRun> {
  const panel = await openAiPanel(page)
  await panel.getByTestId('ai-mode-edit').click()
  await panel.getByTestId('ai-input').fill(instruction)
  return runJob(page, () => panel.getByTestId('ai-send').click())
}

/** The rows of one AI batch in the activity list, expanded: [op, kind, refs, text] each. */
export async function batchRows(page: Page, jobId: string): Promise<string[][]> {
  const panel = await openAiPanel(page)
  const batch = panel.locator(`[data-testid="ai-batch"][data-job-id="${jobId}"]`)
  await expect(batch).toBeVisible({ timeout: 15_000 })
  return listRows(batch)
}

/** The rows of a change list, expanded: [op, kind, refs, text] each. */
async function listRows(list: Locator): Promise<string[][]> {
  const toggle = list.getByTestId('ai-changes-toggle')
  if ((await toggle.count()) > 0 && (await toggle.textContent())?.startsWith('Xem thêm')) await toggle.click()
  const rows = list.getByTestId('ai-change')
  const count = await rows.count()
  const result: string[][] = []
  for (let i = 0; i < count; i++) {
    const row = rows.nth(i)
    result.push([
      (await row.getAttribute('data-op')) ?? '',
      (await row.getAttribute('data-kind')) ?? '',
      (await row.getAttribute('data-ref')) ?? '',
      ((await row.textContent()) ?? '').trim(),
    ])
  }
  return result
}

/**
 * The rows the panel shows for a change set: one per change, except that a run of relation changes with the same
 * operation on the same diagram is one row — "Đã thêm 3 quan hệ" — standing for all their refs.
 */
export const expectedRows = (changeSet: Change[]): string[][] => {
  const rows: { change: Change; refs: string[] }[] = []
  for (const change of changeSet) {
    const last = rows.at(-1)
    if (
      change.kind === 'relation' &&
      last?.change.kind === 'relation' &&
      last.change.op === change.op &&
      last.change.diagram === change.diagram
    ) {
      last.refs.push(change.ref)
    } else {
      rows.push({ change, refs: [change.ref] })
    }
  }
  return rows.map(({ change, refs }) => [
    change.op,
    change.kind,
    refs.join(' '),
    refs.length > 1 ? `${OPS[change.op]} ${refs.length} quan hệ` : sentence(change),
  ])
}

/** The open diagram as IR, through the export menu. */
export async function exportIr<T = UseCaseDiagram | ClassDiagram>(page: Page): Promise<T> {
  await page.getByTestId('export-menu').click()
  const download = page.waitForEvent('download')
  await page.getByTestId('export-json').click()
  return JSON.parse(await readFile(await (await download).path(), 'utf8')) as T
}

export const lintOf = (ir: UseCaseDiagram | ClassDiagram) =>
  'useCases' in ir ? lintUseCase(ir) : lintClass(ir as ClassDiagram)
