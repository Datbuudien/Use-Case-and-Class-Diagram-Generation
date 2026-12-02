// AI generation and AI edits on the stack from docker compose, with the deterministic model of the e2e overlay behind
// LiteLLM. One person generates both diagrams and edits them (create, update, delete, mixed — on both kinds); the
// other, who joined through a share link, sees the same diagrams and the same change messages; the messages are
// exactly the change set the collaboration service computed; every run stops for review and writes exactly what it
// proposed, a discarded proposal writes nothing; a message with two instructions runs as two steps under one review;
// every diagram stays lint-clean; and "Hoàn tác lần AI" puts the project back as it was before the last run.
import { expect, test } from '@playwright/test'
import type { ClassDiagram, UseCaseDiagram } from '@uml/diagram-core'
import { waitForEditor } from '../support/editor'
import {
  batchRows,
  discardJob,
  edit,
  expectedRows,
  exportIr,
  generate,
  lintOf,
  openAiPanel,
  openTab,
  type AiRun,
} from './support/ai'
import { createProject, createShareLink, openProject, signUp, type Person } from './support/app'

const USECASE_TAB = 'Use Case'
const CLASS_TAB = 'Class'

test('generate both diagrams, edit them with the AI, see it all from a second browser, undo the AI', async ({
  browser,
}) => {
  test.setTimeout(420_000)
  const owner = await signUp(browser, 'Người chạy AI')
  const guest = await signUp(browser, 'Người xem cùng')
  const projectId = await createProject(owner, 'Thuê xe đạp (AI)')
  await waitForEditor(owner.page)

  // Sharing is done from the dashboard; then back into the project.
  await owner.page.getByTestId('back-to-projects').click()
  await owner.page.waitForURL(/\/$/)
  const invitation = await createShareLink(owner, projectId, 'editor')
  await openProject(owner, projectId)
  await waitForEditor(owner.page)
  await guest.page.goto(invitation)
  await guest.page.waitForURL(`**/p/${projectId}`)
  await waitForEditor(guest.page)

  /** Both people see exactly the sentences of the change set, in its order, for the given run. */
  const bothSee = async (run: AiRun) => {
    const expected = expectedRows(run.changeSet)
    expect(await batchRows(owner.page, run.jobId)).toEqual(expected)
    expect(await batchRows(guest.page, run.jobId)).toEqual(expected)
  }

  const cleanBothSides = async (tab: string) => {
    for (const person of [owner, guest] as Person[]) {
      await openTab(person.page, tab)
      expect(lintOf(await exportIr(person.page))).toEqual([])
    }
  }

  const generated = await test.step('generate both diagrams from requirements', async () => {
    const run = await generate(owner.page, 'A city runs self-service bike rental stations for riders.')
    expect(run.changeSet.length).toBeGreaterThan(10)
    expect(new Set(run.changeSet.map((c) => c.diagram))).toEqual(new Set(['usecase', 'class']))
    expect(run.changeSet.every((c) => c.op === 'added' || (c.kind === 'system' && c.op === 'updated'))).toBe(true)
    return run
  })

  await test.step('the second person sees the same diagrams and the same change messages', async () => {
    await bothSee(generated)
    await openTab(guest.page, USECASE_TAB)
    await openTab(owner.page, USECASE_TAB)
    const mine = (await exportIr<UseCaseDiagram>(owner.page)).actors.map((a) => a.name)
    const theirs = (await exportIr<UseCaseDiagram>(guest.page)).actors.map((a) => a.name)
    expect(theirs).toEqual(mine)
    expect(mine).toEqual(['Rider', 'Station Operator', 'Card Processor'])
    await cleanBothSides(USECASE_TAB)
    await cleanBothSides(CLASS_TAB)
  })

  for (const tab of [USECASE_TAB, CLASS_TAB]) {
    const kind = tab === USECASE_TAB ? 'usecase' : 'class'
    const node = kind === 'usecase' ? 'actor' : 'class'

    await test.step(`${kind}: create`, async () => {
      await openTab(owner.page, tab)
      const run = await edit(owner.page, 'Thêm một phần tử mới cho người duyệt.')
      expect(run.changeSet.filter((c) => c.op === 'added' && c.kind === node)).toHaveLength(1)
      expect(run.changeSet.every((c) => c.op === 'added' && c.diagram === kind)).toBe(true)
      await bothSee(run)
      await cleanBothSides(tab)
    })

    await test.step(`${kind}: update`, async () => {
      await openTab(owner.page, tab)
      const run = await edit(owner.page, '[mock:rename] Đổi tên một phần tử.')
      expect(run.changeSet.length).toBeGreaterThan(0)
      expect(run.changeSet.every((c) => c.op === 'updated')).toBe(true)
      expect(run.changeSet.some((c) => c.name.includes('Renamed'))).toBe(true)
      await bothSee(run)
      await cleanBothSides(tab)
    })

    await test.step(`${kind}: mixed — delete, update and create in one edit`, async () => {
      await openTab(owner.page, tab)
      const run = await edit(owner.page, '[mock:mixed] Thêm, đổi tên và xoá cùng lúc.')
      expect(new Set(run.changeSet.map((c) => c.op))).toEqual(new Set(['added', 'updated', 'deleted']))
      // The new element never takes the id of the one deleted in the same edit.
      const added = run.changeSet.filter((c) => c.op === 'added').map((c) => c.key)
      const deleted = run.changeSet.filter((c) => c.op === 'deleted').map((c) => c.key)
      expect(added.some((key) => deleted.includes(key))).toBe(false)
      await bothSee(run)
      await cleanBothSides(tab)
    })
    await test.step(`${kind}: delete, with the dangling relation cascaded`, async () => {
      await openTab(owner.page, tab)
      const run = await edit(owner.page, '[mock:delete] Xoá phần tử AI vừa thêm.')
      expect(run.changeSet.find((c) => c.op === 'deleted' && c.kind === node)).toBeDefined()
      expect(run.changeSet.find((c) => c.op === 'deleted' && c.kind === 'relation')).toBeDefined()
      expect(run.changeSet.every((c) => c.op === 'deleted')).toBe(true)
      await bothSee(run)
      await cleanBothSides(tab)
    })
  }

  await test.step('use case: two instructions in one message — two steps, one review, both changes for both', async () => {
    await openTab(owner.page, USECASE_TAB)
    const before = await exportIr<UseCaseDiagram>(owner.page)
    const steps = ['Thêm một người duyệt mới', '[mock:rename] đổi tên use case đầu tiên.']
    const run = await edit(owner.page, steps.join('; '))
    expect(run.steps).toEqual(steps)
    // One proposal holding what both steps did: the actor step 1 added and the use case step 2 renamed.
    expect(run.changeSet.filter((c) => c.op === 'added' && c.kind === 'actor')).toHaveLength(1)
    expect(run.changeSet.some((c) => c.op === 'updated' && c.kind === 'usecase' && c.name.includes('Renamed'))).toBe(
      true,
    )
    await bothSee(run)
    for (const person of [owner, guest] as Person[]) {
      await openTab(person.page, USECASE_TAB)
      const ir = await exportIr<UseCaseDiagram>(person.page)
      expect(ir.actors.map((a) => a.name)).toContain('Mock Reviewer')
      expect(ir.useCases[0]!.name).toBe(`${before.useCases[0]!.name} Renamed`)
    }
    await cleanBothSides(USECASE_TAB)
  })

  await test.step('a discarded proposal writes nothing, for either person', async () => {
    await openTab(owner.page, CLASS_TAB)
    const before = await exportIr<ClassDiagram>(owner.page)
    const panel = await openAiPanel(owner.page)
    const batches = await panel.getByTestId('ai-batch').count()
    await panel.getByTestId('ai-mode-edit').click()
    await panel.getByTestId('ai-input').fill('Thêm một lớp không ai cần.')
    const jobId = await discardJob(owner.page, () => panel.getByTestId('ai-send').click())
    for (const person of [owner, guest] as Person[]) {
      await openTab(person.page, CLASS_TAB)
      expect(await exportIr<ClassDiagram>(person.page)).toEqual(before)
      const thread = await openAiPanel(person.page)
      await expect(thread.locator(`[data-testid="ai-batch"][data-job-id="${jobId}"]`)).toHaveCount(0)
    }
    await expect(panel.getByTestId('ai-batch')).toHaveCount(batches)
  })

  await test.step('"Hoàn tác lần AI" restores the project as it was before the last run, for both', async () => {
    await openTab(owner.page, CLASS_TAB)
    const before = await exportIr<ClassDiagram>(owner.page)
    const last = await edit(owner.page, 'Thêm một lớp ghi chú.')
    const after = await exportIr<ClassDiagram>(owner.page)
    expect(after.classes.length).toBe(before.classes.length + 1)
    await bothSee(last)

    const panel = await openAiPanel(owner.page)
    // The thread reads top to bottom, oldest first: the newest batch is the last one.
    const newest = panel.getByTestId('ai-batch').last()
    await expect(newest).toHaveAttribute('data-job-id', last.jobId)
    await newest.getByTestId('ai-undo').click()
    // Like any restore, undoing asks whether to keep the current state first; this run keeps nothing.
    await owner.page.getByTestId('restore-choice-discard').click()

    for (const person of [owner, guest] as Person[]) {
      await openTab(person.page, CLASS_TAB)
      await expect
        .poll(async () => (await exportIr<ClassDiagram>(person.page)).classes.map((c) => c.name), { timeout: 15_000 })
        .toEqual(before.classes.map((c) => c.name))
    }
  })
})
