// Two people editing one project, through the whole platform: browser → gateway → collaboration server → browser.
// Everything here is the product as it ships — real accounts, a real share link, real WebSockets.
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

test('two editors see each other, and a reload keeps what they made', async ({ browser }) => {
  const owner = await signUp(browser, 'Chủ dự án')
  const guest = await signUp(browser, 'Cộng tác viên')
  const projectId = await createProject(owner, 'Thư viện trường')
  await redeemShareLink(guest, await createShareLink(owner, projectId, 'editor'), 'editor')

  const ownerPage = await openEditor(owner, projectId)
  const guestPage = await openEditor(guest, projectId)

  await test.step('what one adds appears for the other', async () => {
    await addNamedNode(ownerPage, 'actor', 'Thủ thư')
    await expect(namedNode(guestPage, 'actor', 'Thủ thư')).toBeVisible({ timeout: 5_000 })
  })

  await test.step('and the other way round, on the same document', async () => {
    await addNamedNode(guestPage, 'usecase', 'Mượn sách')
    await expect(namedNode(ownerPage, 'usecase', 'Mượn sách')).toBeVisible({ timeout: 5_000 })
  })

  await test.step('each of them sees the other in the document', async () => {
    await expect(ownerPage.getByTestId(`presence-${guest.id}`)).toBeVisible()
    await expect(guestPage.getByTestId(`presence-${owner.id}`)).toBeVisible()
  })

  await test.step('a reload keeps the session and the diagram', async () => {
    await guestPage.reload()
    await expect(guestPage.getByTestId('diagram-canvas')).toBeVisible()
    await expect(namedNode(guestPage, 'actor', 'Thủ thư')).toBeVisible()
    await expect(namedNode(guestPage, 'usecase', 'Mượn sách')).toBeVisible()
  })

  await test.step('so does closing the project and opening it again', async () => {
    await ownerPage.close()
    await guestPage.close()
    const reopened = await openEditor(owner, projectId)
    await expect(namedNode(reopened, 'actor', 'Thủ thư')).toBeVisible()
    await expect(namedNode(reopened, 'usecase', 'Mượn sách')).toBeVisible()
  })
})

test('a viewer sees the diagram as it changes but cannot change it', async ({ browser }) => {
  const owner = await signUp(browser, 'Chủ dự án')
  const guest = await signUp(browser, 'Người xem')
  const projectId = await createProject(owner, 'Đặt vé xem phim')
  await redeemShareLink(guest, await createShareLink(owner, projectId, 'viewer'), 'viewer')

  const ownerPage = await openEditor(owner, projectId)
  const viewerPage = await openEditor(guest, projectId)

  await test.step('the editor is marked read-only for them', async () => {
    await expect(viewerPage.getByTestId('collab-status')).toContainText('Chỉ xem')
    await expect(viewerPage.getByTestId('palette-actor')).toBeDisabled()
    await expect(viewerPage.getByTestId('palette-usecase')).toBeDisabled()
    await expect(viewerPage.getByRole('button', { name: /Tự động sắp xếp/ })).toBeDisabled()
  })

  await test.step('they still see what the owner draws', async () => {
    await addNamedNode(ownerPage, 'actor', 'Khách hàng')
    await expect(namedNode(viewerPage, 'actor', 'Khách hàng')).toBeVisible({ timeout: 5_000 })
  })

  await test.step('double-clicking a node does not open it for editing', async () => {
    const node = namedNode(viewerPage, 'actor', 'Khách hàng')
    await node.dblclick()
    // The inspector has a name field of its own; what must not appear is the editor inside the node.
    await expect(node.getByLabel('name')).toHaveCount(0)
    await expect(node.getByTestId('node-name')).toHaveText('Khách hàng')
  })

  await test.step('nothing they did reached the document', async () => {
    // The server drops a viewer's updates, and acknowledges only what it applied — so an edit that slipped through
    // the interface would leave this tab reporting unsynced work for good (KI-033).
    await expect(viewerPage.getByTestId('collab-unsynced')).toHaveCount(0)
    await expect(ownerPage.getByTestId('diagram-canvas').getByTestId('node-actor')).toHaveCount(1)
  })
})

test('a boundary resized by one editor has the same custom frame for the other', async ({ browser }) => {
  const owner = await signUp(browser, 'Chủ dự án')
  const guest = await signUp(browser, 'Cộng tác viên')
  const projectId = await createProject(owner, 'Khung hệ thống')
  await redeemShareLink(guest, await createShareLink(owner, projectId, 'editor'), 'editor')
  const ownerPage = await openEditor(owner, projectId)
  const guestPage = await openEditor(guest, projectId)
  for (const page of [ownerPage, guestPage]) await page.locator('[role="tab"][data-diagram-type="usecase"]').click()

  await addNamedNode(ownerPage, 'usecase', 'Mượn sách')
  await expect(namedNode(guestPage, 'usecase', 'Mượn sách')).toBeVisible({ timeout: 5_000 })
  const frameWidth = (page: typeof ownerPage) =>
    page
      .getByTestId('node-system')
      // Unscaled width of the React Flow node wrapper (no DOM types here: the e2e tsconfig is ES only).
      .evaluate((element) => (element.closest('.react-flow__node') as unknown as { offsetWidth: number }).offsetWidth)
  const fitted = await frameWidth(guestPage)

  await test.step('the owner drags a corner of the frame', async () => {
    await ownerPage.getByTestId('node-system').getByTestId('node-name').click()
    const corner = ownerPage.locator('.react-flow__resize-control.handle.bottom.right')
    const box = (await corner.boundingBox())!
    await ownerPage.mouse.move(box.x + box.width / 2, box.y + box.height / 2)
    await ownerPage.mouse.down()
    for (let step = 1; step <= 10; step += 1) {
      await ownerPage.mouse.move(box.x + box.width / 2 + 20 * step, box.y + box.height / 2 + 12 * step)
    }
    await ownerPage.mouse.up()
    await expect(ownerPage.getByTestId('node-system')).toHaveAttribute('data-mode', 'custom')
  })

  await test.step('the guest gets the same custom size, and the use case is not flagged', async () => {
    await expect(guestPage.getByTestId('node-system')).toHaveAttribute('data-mode', 'custom', { timeout: 5_000 })
    await expect.poll(() => frameWidth(guestPage)).toBe(await frameWidth(ownerPage))
    expect(await frameWidth(guestPage)).toBeGreaterThan(fitted + 100)
    await expect(guestPage.getByTestId('usecase-outside-frame')).toHaveCount(0)
  })

  await test.step('back to fitting the use cases, for both of them', async () => {
    await guestPage.getByTestId('node-system').getByTestId('node-name').click()
    await guestPage.getByTestId('boundary-mode').click()
    await expect(ownerPage.getByTestId('node-system')).toHaveAttribute('data-mode', 'fit', { timeout: 5_000 })
    await expect.poll(() => frameWidth(ownerPage)).toBe(fitted)
  })
})
