import { expect, test } from '@playwright/test'
import {
  addNamedNode,
  createProject,
  createShareLink,
  namedNode,
  openEditor,
  redeemShareLink,
  signUp,
  waitForEditor,
} from './support/platform'

test('a live editor follows role changes from the dashboard without reloading', async ({ browser }) => {
  const owner = await signUp(browser, 'Owner')
  const guest = await signUp(browser, 'Member')
  try {
    const id = await createProject(owner, 'Role change test')
    await redeemShareLink(guest, await createShareLink(owner, id, 'viewer'), 'viewer')
    const observer = await owner.context.newPage()
    let connections = 0
    observer.on('websocket', (socket) => {
      if (new URL(socket.url()).pathname.startsWith('/ws')) connections++
    })
    await observer.goto('/p/' + id)
    await waitForEditor(observer)
    const initialConnections = connections
    expect(initialConnections).toBeGreaterThan(0)
    const editor = await openEditor(guest, id)
    await editor.setViewportSize({ width: 950, height: 850 })
    const status = editor.getByTestId('collab-status')
    const tool = editor.getByTestId('palette-actor')
    await expect(tool).toBeDisabled()
    const dashboard = await owner.context.newPage()
    await dashboard.goto('/')
    await dashboard.getByTestId('project-share').click()
    const select = dashboard.getByTestId('member-role')
    await expect(select).toHaveValue('viewer')
    let count = 0
    for (const role of ['editor', 'viewer', 'editor'] as const) {
      const response = dashboard.waitForResponse(
        (r) => r.request().method() === 'PATCH' && r.url().endsWith('/members/' + guest.id),
      )
      const start = Date.now()
      await select.selectOption(role)
      expect((await response).status()).toBe(200)
      await expect(tool).toBeEnabled({ enabled: role === 'editor', timeout: 8000 })
      await expect(status.locator('[data-status]')).toHaveAttribute('data-status', 'connected')
      await expect(status.getByText('Chỉ xem')).toHaveCount(role === 'viewer' ? 1 : 0)
      console.info('Dashboard to editor', role, Date.now() - start, 'ms')
      if (role === 'editor') {
        const name = 'Reader ' + ++count
        await addNamedNode(editor, 'actor', name)
        await expect(namedNode(observer, 'actor', name)).toBeVisible()
      }
      await expect(namedNode(editor, 'actor', 'Reader 1')).toBeVisible()
      expect(connections).toBe(initialConnections)
    }
  } finally {
    await guest.context.close()
    await owner.context.close()
  }
})
