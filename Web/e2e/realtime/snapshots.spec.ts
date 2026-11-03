// Rolling a project back (F12) through the whole platform: the browser asks the project service, which passes the
// question to the collaboration service, which writes the old state onto the live document — so the other person,
// who asked for nothing, sees the rollback arrive like any other edit. The snapshots form a tree: restoring an older
// one and saving again opens a branch.
import { expect, test, type Page } from '@playwright/test'
import {
  addNamedNode,
  createProject,
  createShareLink,
  namedNode,
  openEditor,
  redeemShareLink,
  signUp,
} from './support/platform'

const node = (page: Page, name: string) => page.getByTestId('snapshot-node').filter({ hasText: name })

async function saveSnapshot(page: Page, name: string): Promise<string> {
  await page.getByTestId('snapshot-create').click()
  await page.getByTestId('snapshot-name').fill(name)
  await page.getByTestId('snapshot-save-submit').click()
  await expect(node(page, name)).toBeVisible({ timeout: 20_000 })
  const id = await node(page, name).getAttribute('data-snapshot-id')
  expect(id).toBeTruthy()
  return id!
}

test('snapshots branch after a restore, and everybody sees the rollback', async ({ browser }) => {
  const owner = await signUp(browser, 'Chủ dự án')
  const guest = await signUp(browser, 'Cộng tác viên')
  const projectId = await createProject(owner, 'Quản lý thư viện')
  await redeemShareLink(guest, await createShareLink(owner, projectId, 'editor'), 'editor')

  const ownerPage = await openEditor(owner, projectId)
  const guestPage = await openEditor(guest, projectId)

  await addNamedNode(ownerPage, 'actor', 'Thủ thư')
  await expect(namedNode(guestPage, 'actor', 'Thủ thư')).toBeVisible({ timeout: 5_000 })

  let a = ''
  let b = ''
  await test.step('the owner saves A, works on, and saves B', async () => {
    await ownerPage.getByTestId('snapshots-open').click()
    a = await saveSnapshot(ownerPage, 'Bản A')
    await ownerPage.keyboard.press('Escape')

    await addNamedNode(ownerPage, 'usecase', 'Mượn sách')
    await expect(namedNode(guestPage, 'usecase', 'Mượn sách')).toBeVisible({ timeout: 5_000 })

    await ownerPage.getByTestId('snapshots-open').click()
    b = await saveSnapshot(ownerPage, 'Bản B')
    await expect(node(ownerPage, 'Bản B')).toHaveAttribute('data-parent-id', a)
    await expect(node(ownerPage, 'Bản B')).toHaveAttribute('data-head', 'true')
    await ownerPage.keyboard.press('Escape')
  })

  await test.step('restoring A asks first, and keeps the work in progress when told to', async () => {
    await addNamedNode(ownerPage, 'usecase', 'Trả sách')
    await expect(namedNode(guestPage, 'usecase', 'Trả sách')).toBeVisible({ timeout: 5_000 })

    await ownerPage.getByTestId('snapshots-open').click()
    await node(ownerPage, 'Bản A').click()
    await expect(ownerPage.getByTestId('snapshot-preview-name')).toHaveText('Bản A')
    await ownerPage.getByTestId('snapshot-restore').click()
    await expect(ownerPage.getByTestId('restore-discard-warning')).toBeVisible()
    await ownerPage.getByTestId('restore-save-name').fill('Đang làm dở')
    await ownerPage.getByTestId('restore-choice-save').click()

    // The kept state hangs under B, where the document was standing; the document now stands on A.
    await expect(node(ownerPage, 'Đang làm dở')).toHaveAttribute('data-parent-id', b, { timeout: 20_000 })
    await expect(node(ownerPage, 'Bản A')).toHaveAttribute('data-head', 'true')
    await ownerPage.keyboard.press('Escape')

    await expect(namedNode(ownerPage, 'usecase', 'Mượn sách')).toHaveCount(0)
    await expect(namedNode(ownerPage, 'usecase', 'Trả sách')).toHaveCount(0)
    await expect(namedNode(ownerPage, 'actor', 'Thủ thư')).toBeVisible()
  })

  await test.step('the other person, who asked for nothing, sees the same document', async () => {
    await expect(namedNode(guestPage, 'usecase', 'Mượn sách')).toHaveCount(0, { timeout: 10_000 })
    await expect(namedNode(guestPage, 'actor', 'Thủ thư')).toBeVisible()
  })

  await test.step('saving C after the restore opens a branch from A', async () => {
    await addNamedNode(ownerPage, 'actor', 'Độc giả')
    await ownerPage.getByTestId('snapshots-open').click()
    await saveSnapshot(ownerPage, 'Bản C')

    await expect(node(ownerPage, 'Bản C')).toHaveAttribute('data-parent-id', a)
    await expect(node(ownerPage, 'Bản B')).toHaveAttribute('data-parent-id', a)
    await expect(node(ownerPage, 'Bản C')).toHaveAttribute('data-head', 'true')
    // Siblings are drawn in different columns of the graph.
    const lanes = await Promise.all(['Bản C', 'Bản B'].map((name) => node(ownerPage, name).getAttribute('data-lane')))
    expect(lanes[0]).not.toBe(lanes[1])
    await ownerPage.keyboard.press('Escape')
  })

  await test.step('the guest sees the same tree', async () => {
    await guestPage.getByTestId('snapshots-open').click()
    await expect(guestPage.getByTestId('snapshot-node')).toHaveCount(4)
    await expect(node(guestPage, 'Bản C')).toHaveAttribute('data-parent-id', a)
    await guestPage.keyboard.press('Escape')
  })
})
