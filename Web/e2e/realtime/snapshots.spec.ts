// Rolling a project back (F12) through the whole platform: the browser asks the project service, which passes the
// question to the collaboration service, which writes the old state onto the live document — so the other person,
// who asked for nothing, sees the rollback arrive like any other edit.
import { expect, test } from '@playwright/test'
import {
  addNamedNode,
  createProject,
  createShareLink,
  namedNode,
  openEditor,
  redeemShareLink,
  signUp,
} from './support/platform'

test('a snapshot can be taken and restored, and everybody sees the rollback', async ({ browser }) => {
  const owner = await signUp(browser, 'Chủ dự án')
  const guest = await signUp(browser, 'Cộng tác viên')
  const projectId = await createProject(owner, 'Quản lý thư viện')
  await redeemShareLink(guest, await createShareLink(owner, projectId, 'editor'), 'editor')

  const ownerPage = await openEditor(owner, projectId)
  const guestPage = await openEditor(guest, projectId)

  await addNamedNode(ownerPage, 'actor', 'Thủ thư')
  await expect(namedNode(guestPage, 'actor', 'Thủ thư')).toBeVisible({ timeout: 5_000 })

  await test.step('the owner saves the state as it is', async () => {
    await ownerPage.getByTestId('snapshots-open').click()
    await ownerPage.getByTestId('snapshot-create').click()
    await expect(ownerPage.getByTestId('snapshot-row')).toHaveCount(1)
    await ownerPage.keyboard.press('Escape')
  })

  await test.step('work continues afterwards', async () => {
    await addNamedNode(ownerPage, 'usecase', 'Mượn sách')
    await expect(namedNode(guestPage, 'usecase', 'Mượn sách')).toBeVisible({ timeout: 5_000 })
  })

  await test.step('the guest sees the snapshot too, because they may open the project', async () => {
    await guestPage.getByTestId('snapshots-open').click()
    await expect(guestPage.getByTestId('snapshot-row')).toHaveCount(1)
    await guestPage.keyboard.press('Escape')
  })

  await test.step('restoring it takes the later work back', async () => {
    await ownerPage.getByTestId('snapshots-open').click()
    await ownerPage.getByTestId('snapshot-restore').first().click()
    await ownerPage.getByTestId('snapshot-confirm').click()
    // The restore takes a snapshot of what it replaced, so it can itself be undone.
    await expect(ownerPage.getByTestId('snapshot-row')).toHaveCount(2, { timeout: 20_000 })
    await ownerPage.keyboard.press('Escape')

    await expect(namedNode(ownerPage, 'usecase', 'Mượn sách')).toHaveCount(0)
    await expect(namedNode(ownerPage, 'actor', 'Thủ thư')).toBeVisible()
  })

  await test.step('and the other person, who asked for nothing, sees the same document', async () => {
    await expect(namedNode(guestPage, 'usecase', 'Mượn sách')).toHaveCount(0, { timeout: 10_000 })
    await expect(namedNode(guestPage, 'actor', 'Thủ thư')).toBeVisible()
  })
})
