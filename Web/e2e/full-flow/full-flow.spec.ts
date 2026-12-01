// The whole product in one go, on the stack from docker compose: two people sign up, one draws a diagram, shares
// it, the other joins through the link and adds to it, and what comes out of the export is valid IR.
//
// Nothing here is mocked and nothing takes a shortcut through the API: if a step could not be done by hand in the
// browser, it is not done here either. The pieces each have their own tests; what this one checks is that they
// still fit together once the app is a production bundle behind nginx and every call has crossed the gateway.
import { readFile } from 'node:fs/promises'
import { expect, test } from '@playwright/test'
import { lintUseCase, type UseCaseDiagram } from '@uml/diagram-core'
import { addNamedNode, namedNode, waitForEditor } from '../support/editor'
import {
  chooseRelation,
  createProject,
  createShareLink,
  drawRelation,
  openProject,
  projectCard,
  setInspectorField,
  signUp,
  vi,
} from './support/app'

const PROJECT = 'Quản lý thư viện'
const READER = 'Độc giả'
const BORROW = 'Mượn sách'
const RETURN = 'Trả sách'

test('two people sign up, draw a diagram together and export it', async ({ browser }) => {
  const owner = await signUp(browser, 'Chủ dự án')
  const guest = await signUp(browser, 'Cộng tác viên')

  const projectId = await createProject(owner, PROJECT)

  await test.step('the new project opens on its own editor, connected', async () => {
    await waitForEditor(owner.page)
    await expect(owner.page.getByRole('heading', { name: PROJECT })).toBeVisible()
    // An empty diagram says what to do rather than showing a blank sheet.
    await expect(owner.page.getByTestId('empty-diagram')).toBeVisible()
  })

  await test.step('the owner draws an actor, a use case and the association between them', async () => {
    await addNamedNode(owner.page, 'actor', READER)
    await addNamedNode(owner.page, 'usecase', BORROW)

    // A use case without a description is not valid IR, and the editor says so before the export does.
    await namedNode(owner.page, 'usecase', BORROW).click()
    await setInspectorField(owner.page, 'description', 'Độc giả mượn một cuốn sách của thư viện.')

    await chooseRelation(owner.page, 'association')
    await drawRelation(owner.page, namedNode(owner.page, 'actor', READER), namedNode(owner.page, 'usecase', BORROW))
    await expect(owner.page.getByTestId('problems-panel')).toHaveAttribute('data-count', '0')
  })

  await test.step('the button in the editor leads back to the project list', async () => {
    // An icon: its name is for assistive technology and the tooltip.
    const back = owner.page.getByTestId('back-to-projects')
    await expect(back).toHaveAccessibleName(vi.backToProjects)
    await back.click()
    await owner.page.waitForURL(/\/$/)
    await expect(projectCard(owner.page, projectId)).toContainText(PROJECT)
  })

  const invitation = await test.step('the owner invites somebody who may edit', () =>
    createShareLink(owner, projectId, 'editor'))

  await test.step('the invitation takes the second person straight into the project', async () => {
    await guest.page.goto(invitation)
    await guest.page.waitForURL(`**/p/${projectId}`)
    await waitForEditor(guest.page)
    // What the owner drew before the invitation existed is there for them.
    await expect(namedNode(guest.page, 'actor', READER)).toBeVisible()
    await expect(namedNode(guest.page, 'usecase', BORROW)).toBeVisible()
  })

  await openProject(owner, projectId)
  await waitForEditor(owner.page)

  await test.step('what the second person adds shows up for the owner', async () => {
    await addNamedNode(guest.page, 'usecase', RETURN)
    await namedNode(guest.page, 'usecase', RETURN).click()
    await setInspectorField(guest.page, 'description', 'Độc giả trả lại cuốn sách đã mượn.')
    await chooseRelation(guest.page, 'association')
    await drawRelation(guest.page, namedNode(guest.page, 'actor', READER), namedNode(guest.page, 'usecase', RETURN))

    await expect(namedNode(owner.page, 'usecase', RETURN)).toBeVisible({ timeout: 10_000 })
    // And each of them can see who the other is, by name.
    await expect(owner.page.getByTitle(guest.displayName)).toBeVisible()
    await expect(guest.page.getByTitle(owner.displayName)).toBeVisible()
  })

  await test.step('and the diagram both of them made exports as valid IR', async () => {
    await owner.page.getByTestId('export-menu').click()
    const download = owner.page.waitForEvent('download')
    await owner.page.getByTestId('export-json').click()
    const file = await download

    const ir = JSON.parse(await readFile(await file.path(), 'utf8')) as UseCaseDiagram
    expect(lintUseCase(ir)).toEqual([])
    expect(ir.actors.map((actor) => actor.name)).toEqual([READER])
    expect(ir.useCases.map((useCase) => useCase.name).sort()).toEqual([BORROW, RETURN].sort())
    // Both relations point from the actor to a use case, whichever direction they were drawn in.
    expect(ir.relations).toHaveLength(2)
    for (const relation of ir.relations) {
      expect(relation.type).toBe('association')
      expect(relation.from).toBe(ir.actors[0]?.id)
    }
  })

  await test.step('a reload keeps the session and everything that was drawn', async () => {
    await owner.page.reload()
    await waitForEditor(owner.page)
    await expect(namedNode(owner.page, 'usecase', BORROW)).toBeVisible()
    await expect(namedNode(owner.page, 'usecase', RETURN)).toBeVisible()
  })
})
