// What a viewer may do in the editor. The collaboration server is the real gate — it drops a viewer's updates — but
// it only acknowledges what it applied, so an edit made here anyway would leave the tab reporting unsynced work for
// good (KI-033). The UI therefore has to refuse the edit itself.
import { addClassifier, createUndoManager, initDoc, listDiagrams, readDiagramSnapshot } from '@uml/diagram-core'
import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it } from 'vitest'
import * as Y from 'yjs'
import { CollabContext, type CollabRole, type CollabState } from '@/features/collab'
import { messages } from '@/messages/vi'
import { TooltipProvider } from '@/shared/ui/tooltip'
import { DiagramEditor } from './DiagramEditor'
import { useEditorStore } from './editor-store'
import { ensureDefaultDiagrams } from './seed'

function renderEditorAs(role: CollabRole) {
  const doc = new Y.Doc({ guid: 'p-1' })
  initDoc(doc, 'init')
  ensureDefaultDiagrams(doc)
  const classDiagram = listDiagrams(doc).find((diagram) => diagram.type === 'class')!
  const book = addClassifier(doc, classDiagram.id, { name: 'Book' })
  useEditorStore.setState({ activeDiagramId: classDiagram.id })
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
  return { doc, classDiagramId: classDiagram.id, book }
}

const toolbar = () => screen.getByRole('toolbar')
const button = (name: string) => within(toolbar()).getByRole('button', { name: new RegExp(name) })

beforeEach(() =>
  useEditorStore.setState({
    activeDiagramId: null,
    tool: 'auto',
    editingKey: null,
    selection: { nodes: [], edges: [] },
    conditionRequest: null,
  }),
)

describe('a viewer', () => {
  it('is told that the project is read-only', () => {
    renderEditorAs('viewer')
    expect(screen.getByText(messages.collab.viewer)).toBeInTheDocument()
  })

  it('cannot reach any action that would write to the document', () => {
    renderEditorAs('viewer')
    expect(button(messages.diagram.openSample)).toBeDisabled()
    expect(button(messages.diagram.autoLayout)).toBeDisabled()
    expect(button(messages.diagram.undo)).toBeDisabled()
    expect(button(messages.diagram.redo)).toBeDisabled()
  })

  it('has no enabled element in the palette', () => {
    renderEditorAs('viewer')
    const palette = screen.getByRole('complementary', { name: messages.palette.title })
    for (const item of within(palette).getAllByRole('button')) expect(item).toBeDisabled()
  })

  it('cannot edit the properties of an element', async () => {
    const { book } = renderEditorAs('viewer')
    useEditorStore.setState({ selection: { nodes: [book], edges: [] } })
    const name = await screen.findByLabelText('name')
    expect(name).toBeDisabled()
    expect(screen.getByRole('button', { name: messages.inspector.deleteElement })).toBeDisabled()
  })

  it('cannot drag a node', () => {
    const { book } = renderEditorAs('viewer')
    expect(screen.getByTestId(`rf__node-${book}`)).not.toHaveClass('draggable')
  })

  it('leaves the document untouched when the palette is clicked anyway', async () => {
    const { doc, classDiagramId } = renderEditorAs('viewer')
    const before = readDiagramSnapshot(doc, classDiagramId).nodes.length
    const palette = screen.getByRole('complementary', { name: messages.palette.title })
    await userEvent.click(within(palette).getAllByRole('button')[0]!, { pointerEventsCheck: 0 })
    expect(readDiagramSnapshot(doc, classDiagramId).nodes).toHaveLength(before)
  })
})

describe('an editor', () => {
  it('keeps the actions a viewer does not get', () => {
    renderEditorAs('editor')
    expect(screen.queryByText(messages.collab.viewer)).not.toBeInTheDocument()
    expect(button(messages.diagram.openSample)).toBeEnabled()
    expect(button(messages.diagram.autoLayout)).toBeEnabled()
    const palette = screen.getByRole('complementary', { name: messages.palette.title })
    expect(
      within(palette)
        .getAllByRole('button')
        .some((item) => !item.hasAttribute('disabled')),
    ).toBe(true)
  })
})
