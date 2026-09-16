import { act, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it } from 'vitest'
import { CollabProvider, useCollab, type CollabState } from '@/features/collab'
import { messages } from '@/messages/vi'
import { TooltipProvider } from '@/shared/ui/tooltip'
import { DiagramEditor } from './DiagramEditor'
import { useEditorStore } from './editor-store'
import { openSample } from './open-sample'
import { ensureDefaultDiagrams } from './seed'

const sample = {
  usecase: {
    schemaVersion: '1.2',
    system: { name: 'Library' },
    actors: [
      { id: 'a1', name: 'Member', kind: 'primary' },
      { id: 'a2', name: 'Bank', kind: 'secondary' },
    ],
    useCases: [{ id: 'uc1', name: 'Pay Fine', description: 'Member pays a late fee.' }],
    relations: [
      { id: 'r1', type: 'association', from: 'a1', to: 'uc1' },
      { id: 'r2', type: 'association', from: 'a2', to: 'uc1' },
    ],
    constraints: [],
  },
  class: {
    schemaVersion: '1.2',
    classes: [
      { id: 'c1', name: 'Loan', kind: 'class', isAbstract: false, attributes: [], methods: [] },
      { id: 'c2', name: 'Fine', kind: 'class', isAbstract: false, attributes: [], methods: [] },
    ],
    relations: [
      {
        id: 'e1',
        type: 'association',
        from: 'c1',
        to: 'c2',
        fromMultiplicity: '1',
        toMultiplicity: '0..*',
        label: 'fines',
      },
    ],
    constraints: [],
  },
}

function renderEditor() {
  const captured: { state: CollabState | null } = { state: null }
  function Seeded() {
    captured.state = useCollab()
    ensureDefaultDiagrams(captured.state.doc)
    return <DiagramEditor />
  }
  render(
    <TooltipProvider>
      <CollabProvider projectId="editor-test" mode="local">
        <Seeded />
      </CollabProvider>
    </TooltipProvider>,
  )
  return captured
}

describe('DiagramEditor', () => {
  beforeEach(() => useEditorStore.setState({ activeDiagramId: null }))

  it('shows the default tabs of an empty document', async () => {
    renderEditor()
    const tabs = await screen.findAllByRole('tab')
    expect(tabs.map((tab) => tab.textContent)).toEqual([
      messages.diagram.defaultUseCaseName,
      messages.diagram.defaultClassName,
    ])
    expect(screen.getByText(messages.diagram.emptyCanvas)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: messages.diagram.undo })).toBeDisabled()
  })

  it('switches between diagrams of the same document without any save step', async () => {
    const captured = renderEditor()
    await screen.findAllByRole('tab')
    await act(async () => {
      const { usecaseId } = await openSample(captured.state!.doc, JSON.stringify(sample))
      useEditorStore.getState().setActiveDiagram(usecaseId)
    })

    const canvas = await screen.findByTestId('diagram-canvas')
    expect(canvas).toHaveAttribute('data-diagram-type', 'usecase')
    expect(within(canvas).getAllByTestId('node-actor')).toHaveLength(2)
    expect(within(canvas).getByText(messages.diagram.secondaryActor)).toBeInTheDocument()
    expect(within(canvas).getByTestId('node-system')).toHaveTextContent('Library')
    expect(screen.getByRole('button', { name: messages.diagram.undo })).toBeEnabled()

    await userEvent.click(screen.getByRole('tab', { name: messages.diagram.defaultClassName }))
    await waitFor(() => expect(screen.getByTestId('diagram-canvas')).toHaveAttribute('data-diagram-type', 'class'))
    const classCanvas = screen.getByTestId('diagram-canvas')
    expect(
      within(classCanvas)
        .getAllByTestId('class-name')
        .map((name) => name.textContent),
    ).toEqual(['Loan', 'Fine'])

    await userEvent.click(screen.getByRole('tab', { name: messages.diagram.defaultUseCaseName }))
    await waitFor(() => expect(screen.getByTestId('diagram-canvas')).toHaveAttribute('data-diagram-type', 'usecase'))
    expect(within(screen.getByTestId('diagram-canvas')).getAllByTestId('node-usecase')).toHaveLength(1)
  })
})
