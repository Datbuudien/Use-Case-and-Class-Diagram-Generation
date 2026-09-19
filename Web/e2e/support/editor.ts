// What a person does inside the editor, written once for every suite that drives a real browser.
import { expect, type Page } from '@playwright/test'

export type NodeKind = 'actor' | 'usecase'

/** Waits until the editor is on screen and the shared document has arrived from the server. */
export async function waitForEditor(page: Page): Promise<void> {
  await expect(page.getByTestId('diagram-canvas')).toBeVisible()
  await expect(page.getByTestId('collab-status').locator('[data-status]')).toHaveAttribute('data-status', 'connected')
}

/** Adds a node from the palette and gives it a name, the way a person does: double-click, type, Enter. */
export async function addNamedNode(page: Page, kind: NodeKind, name: string): Promise<void> {
  const canvas = page.getByTestId('diagram-canvas')
  const before = await canvas.getByTestId(`node-${kind}`).count()
  await page.getByTestId(`palette-${kind}`).click()
  await expect(canvas.getByTestId(`node-${kind}`)).toHaveCount(before + 1)

  // Double-clicking a node opens its name for editing; the inspector has a field of the same name, so the input is
  // looked for inside the node.
  const added = canvas.getByTestId(`node-${kind}`).nth(before)
  await added.getByTestId('node-name').dblclick()
  const field = added.getByLabel('name')
  await field.fill(name)
  await field.press('Enter')
  await expect(added.getByTestId('node-name')).toHaveText(name)
}

/** The node of a diagram that carries this name, whoever put it there. */
export const namedNode = (page: Page, kind: NodeKind, name: string) =>
  page.getByTestId('diagram-canvas').getByTestId(`node-${kind}`).filter({ hasText: name })
