import {
  addClassifier,
  connect,
  createUndoManager,
  initDoc,
  listDiagrams,
  readDiagramSnapshot,
} from '@uml/diagram-core'
import { act, render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it } from 'vitest'
import * as Y from 'yjs'
import { CollabContext, type CollabRole, type CollabState } from '@/features/collab'
import { messages } from '@/messages'
import { TooltipProvider } from '@/shared/ui/tooltip'
import { DiagramEditor } from './DiagramEditor'
import { useEditorStore } from './editor-store'
import { ensureDefaultDiagrams } from './seed'

const { defaultUseCaseName, defaultClassName } = messages.diagram

function setup(role: CollabRole = 'editor') {
  const doc = new Y.Doc({ guid: 'p-1' })
  initDoc(doc, 'init')
  ensureDefaultDiagrams(doc)
  const classId = listDiagrams(doc).find((diagram) => diagram.type === 'class')!.id
  const state: CollabState = {
    doc,
    provider: null,
    role,
    status: 'connected',
    synced: true,
    unsynced: 0,
    authError: null,
    undo: createUndoManager(doc),
  }
  render(
    <TooltipProvider>
      <CollabContext.Provider value={state}>
        <DiagramEditor title="Thư viện" />
      </CollabContext.Provider>
    </TooltipProvider>,
  )
  return { doc, classId, undo: state.undo, user: userEvent.setup() }
}

const tabNames = () => screen.getAllByRole('tab').map((tab) => tab.textContent)
const activeTab = () => screen.getByRole('tab', { selected: true })

beforeEach(() =>
  useEditorStore.setState({ activeDiagramId: null, selection: { nodes: [], edges: [] }, editingKey: null }),
)

describe('the diagram tabs', () => {
  it('adds a diagram of the chosen kind, opens it, and takes it back with one undo', async () => {
    const { doc, undo, user } = setup()

    await user.click(screen.getByTestId('diagram-create'))
    await user.click(await screen.findByTestId('diagram-create-class'))

    expect(tabNames()).toEqual([defaultUseCaseName, defaultClassName, `${defaultClassName} 2`])
    expect(activeTab()).toHaveTextContent(`${defaultClassName} 2`)
    expect(listDiagrams(doc).at(-1)).toMatchObject({ type: 'class', name: `${defaultClassName} 2` })
    expect(screen.getByTestId('diagram-canvas')).toHaveAttribute('data-diagram-type', 'class')

    act(() => void undo.undo())
    expect(tabNames()).toEqual([defaultUseCaseName, defaultClassName])
  })

  it('renames a diagram for everybody, but never to an empty name', async () => {
    const { doc, undo, user } = setup()

    await user.click(screen.getByTestId('diagram-menu'))
    await user.click(await screen.findByTestId('diagram-rename'))
    const dialog = await screen.findByTestId('diagram-rename-dialog')
    const field = within(dialog).getByLabelText(messages.diagram.name)
    expect(field).toHaveValue(defaultUseCaseName)

    await user.clear(field)
    expect(within(dialog).getByRole('alert')).toHaveTextContent(messages.diagram.nameRequired)
    expect(within(dialog).getByTestId('diagram-rename-submit')).toBeDisabled()

    await user.type(field, 'Mượn trả sách{Enter}')
    expect(screen.queryByTestId('diagram-rename-dialog')).toBeNull()
    expect(listDiagrams(doc)[0]!.name).toBe('Mượn trả sách')
    expect(tabNames()).toEqual(['Mượn trả sách', defaultClassName])

    act(() => void undo.undo())
    expect(tabNames()).toEqual([defaultUseCaseName, defaultClassName])
  })

  it('deletes a diagram only after asking, and undo brings back everything that was in it', async () => {
    const { doc, classId, undo, user } = setup()
    act(() => {
      const book = addClassifier(doc, classId, { name: 'Book' })
      const author = addClassifier(doc, classId, { name: 'Author' })
      connect(doc, classId, book, author)
    })
    const before = readDiagramSnapshot(doc, classId)
    await user.click(screen.getByRole('tab', { name: defaultClassName }))

    await user.click(screen.getByTestId('diagram-menu'))
    await user.click(await screen.findByTestId('diagram-delete'))
    const question = await screen.findByRole('alertdialog')
    expect(question).toHaveTextContent(messages.diagram.deleteDescription(defaultClassName))
    await user.click(within(question).getByRole('button', { name: messages.app.cancel }))
    expect(tabNames()).toEqual([defaultUseCaseName, defaultClassName])

    await user.click(screen.getByTestId('diagram-menu'))
    await user.click(await screen.findByTestId('diagram-delete'))
    await user.click(await screen.findByTestId('diagram-delete-confirm'))
    expect(tabNames()).toEqual([defaultUseCaseName])
    expect(activeTab()).toHaveTextContent(defaultUseCaseName)

    act(() => void undo.undo())
    expect(tabNames()).toEqual([defaultUseCaseName, defaultClassName])
    expect(readDiagramSnapshot(doc, classId)).toEqual(before)
  })

  it('keeps the last diagram of a project', async () => {
    const { doc, user } = setup()
    await user.click(screen.getByTestId('diagram-menu'))
    await user.click(await screen.findByTestId('diagram-delete'))
    await user.click(await screen.findByTestId('diagram-delete-confirm'))
    expect(listDiagrams(doc)).toHaveLength(1)

    await user.click(screen.getByTestId('diagram-menu'))
    expect(await screen.findByTestId('diagram-delete')).toHaveAttribute('aria-disabled', 'true')
  })

  it('shows a viewer the tabs and nothing that writes', () => {
    setup('viewer')
    expect(tabNames()).toEqual([defaultUseCaseName, defaultClassName])
    expect(screen.queryByTestId('diagram-create')).toBeNull()
    expect(screen.queryByTestId('diagram-menu')).toBeNull()
  })
})
