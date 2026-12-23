import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { readDiagramSnapshot, listDiagrams } from '@uml/diagram-core'
import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { createMemoryRouter, RouterProvider } from 'react-router'
import { beforeEach, describe, expect, it } from 'vitest'
import * as Y from 'yjs'
import { CollabProvider, useCollab, type CollabState } from '@/features/collab'
import { applyImport, planImport } from '@/features/export'
import { messages } from '@/messages'
import { TooltipProvider } from '@/shared/ui/tooltip'
import { danglingEdgeDoc } from '@/test/diagram-fixtures'
import { DiagramEditor, type DiagramEditorProps } from './DiagramEditor'
import { useEditorStore } from './editor-store'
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

function renderEditor(props: DiagramEditorProps = {}) {
  const captured: { state: CollabState | null } = { state: null }
  function Seeded() {
    captured.state = useCollab()
    ensureDefaultDiagrams(captured.state.doc)
    return <DiagramEditor {...props} />
  }
  // A router, because the editor links back to the dashboard; the editor itself reads nothing from the address.
  // A query client, because a project document also offers its snapshots, and those come from the server.
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  const routes = [
    {
      path: '*',
      element: (
        <QueryClientProvider client={queryClient}>
          <TooltipProvider>
            <CollabProvider projectId="editor-test" mode="local">
              <Seeded />
            </CollabProvider>
          </TooltipProvider>
        </QueryClientProvider>
      ),
    },
  ]
  const router = createMemoryRouter(routes, { initialEntries: ['/p/editor-test'] })
  render(<RouterProvider router={router} />)
  return { captured, router }
}

describe('DiagramEditor', () => {
  beforeEach(() =>
    useEditorStore.setState({
      activeDiagramId: null,
      tool: 'auto',
      editingKey: null,
      selection: { nodes: [], edges: [] },
      conditionRequest: null,
      shortcutsOpen: false,
      tutorialDismissed: false,
      selectMode: false,
      minimapOpen: false,
    }),
  )

  it('shows the default tabs of an empty document', async () => {
    renderEditor()
    const tabs = await screen.findAllByRole('tab')
    expect(tabs.map((tab) => tab.textContent)).toEqual([
      messages.diagram.defaultUseCaseName,
      messages.diagram.defaultClassName,
    ])
    expect(screen.getByTestId('empty-diagram')).toHaveTextContent(messages.diagram.onboardingTitle)
    expect(screen.getByRole('button', { name: messages.diagram.undo })).toBeDisabled()
  })

  it('switches between diagrams of the same document without any save step', async () => {
    const { captured } = renderEditor()
    await screen.findAllByRole('tab')
    await act(async () => {
      const { activeId } = applyImport(captured.state!.doc, await planImport(JSON.stringify(sample)))
      useEditorStore.getState().setActiveDiagram(activeId)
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

  it('adds from the palette, edits in the inspector, and keeps shortcuts away from focused fields', async () => {
    const { captured } = renderEditor()
    await screen.findAllByRole('tab')
    const doc = captured.state!.doc
    const usecaseId = listDiagrams(doc)[0]!.id
    const actors = () => readDiagramSnapshot(doc, usecaseId).nodes.filter((node) => node.nodeType === 'actor')

    await userEvent.click(screen.getByTestId('palette-actor'))
    expect(actors()).toHaveLength(1)
    const key = actors()[0]!.key
    act(() => useEditorStore.getState().setSelection({ nodes: [key], edges: [] }))

    const inspector = screen.getByTestId('inspector')
    const name = within(inspector).getByLabelText(messages.inspector.fields.name)
    await userEvent.clear(name)
    await userEvent.type(name, 'Librarian{Enter}')
    expect(actors()[0]).toMatchObject({ name: 'Librarian' })
    expect(within(screen.getByTestId('diagram-canvas')).getByText('Librarian')).toBeInTheDocument()

    // Backspace while typing edits the field, it never deletes the selected element.
    await userEvent.click(name)
    await userEvent.keyboard('{Backspace}')
    expect(actors()).toHaveLength(1)
    await userEvent.keyboard('{Escape}')

    fireEvent.keyDown(document.body, { key: 'Delete' })
    expect(actors()).toHaveLength(0)
    fireEvent.keyDown(document.body, { key: 'z', ctrlKey: true })
    expect(actors()).toHaveLength(1)
  })

  it('renames inline: Enter commits, an empty name is refused, Esc cancels', async () => {
    const { captured } = renderEditor()
    await screen.findAllByRole('tab')
    const doc = captured.state!.doc
    await userEvent.click(screen.getByTestId('palette-usecase'))
    const usecaseId = listDiagrams(doc)[0]!.id
    const useCase = () => readDiagramSnapshot(doc, usecaseId).nodes.find((node) => node.nodeType === 'usecase')!
    act(() => useEditorStore.getState().startEditing(useCase().key))

    const canvas = screen.getByTestId('diagram-canvas')
    const input = within(canvas).getByLabelText('name')
    await userEvent.clear(input)
    await userEvent.keyboard('{Enter}')
    expect(within(canvas).getByText(messages.inline.blank)).toBeInTheDocument()
    expect(useCase().name).toBe('Use Case 1')

    await userEvent.type(input, 'Borrow Book{Enter}')
    expect(useCase().name).toBe('Borrow Book')
    expect(useEditorStore.getState().editingKey).toBeNull()

    act(() => useEditorStore.getState().startEditing(useCase().key))
    await userEvent.type(within(canvas).getByLabelText('name'), ' Copy{Escape}')
    expect(useCase().name).toBe('Borrow Book')
  })

  it('creates an extend relation only after its condition is given', async () => {
    const { captured } = renderEditor()
    await screen.findAllByRole('tab')
    const doc = captured.state!.doc
    const usecaseId = listDiagrams(doc)[0]!.id
    await userEvent.click(screen.getByTestId('palette-usecase'))
    await userEvent.click(screen.getByTestId('palette-usecase'))
    const [base, extension] = readDiagramSnapshot(doc, usecaseId).nodes.filter((node) => node.nodeType === 'usecase')
    act(() =>
      useEditorStore
        .getState()
        .requestCondition({ kind: 'connect', diagramId: usecaseId, source: extension!.key, target: base!.key }),
    )
    const dialog = await screen.findByRole('dialog')
    await userEvent.type(within(dialog).getByLabelText('condition'), 'late return')
    await userEvent.click(within(dialog).getByRole('button', { name: messages.condition.confirm }))
    expect(readDiagramSnapshot(doc, usecaseId).edges).toEqual([
      expect.objectContaining({ type: 'extend', from: extension!.key, to: base!.key, condition: 'late return' }),
    ])
  })

  it('lists lint problems, marks the element and selects it from the problems panel', async () => {
    const { captured } = renderEditor()
    await screen.findAllByRole('tab')
    const doc = captured.state!.doc
    const panel = screen.getByTestId('problems-panel')
    expect(panel).toHaveTextContent(messages.lint.summary(0))

    await userEvent.click(screen.getByTestId('palette-usecase'))
    const usecaseId = listDiagrams(doc)[0]!.id
    const useCase = readDiagramSnapshot(doc, usecaseId).nodes.find((node) => node.nodeType === 'usecase')!
    const row = await within(panel).findByTestId('problem-row')
    expect(row).toHaveAttribute('data-code', 'orphan-usecase')
    expect(row).toHaveTextContent(`usecase.useCases[uc1]`)
    expect(row).toHaveTextContent(messages.lint.hints['orphan-usecase'])
    const node = within(screen.getByTestId('diagram-canvas')).getByTestId('node-usecase')
    expect(node).toHaveAttribute('data-lint', 'error')
    // React Flow keeps unmeasured nodes hidden in jsdom, so query by test id rather than by role.
    expect(within(node.parentElement!).getByTestId('lint-badge')).toHaveAttribute('aria-label', messages.lint.badge(1))

    await userEvent.click(within(row).getByRole('button'))
    await waitFor(() => expect(useEditorStore.getState().selection).toEqual({ nodes: [useCase.key], edges: [] }))
    expect(
      within(screen.getByTestId('inspector')).getByLabelText(messages.inspector.fields.description),
    ).toBeInTheDocument()
  })

  it('deletes a relation whose endpoint was deleted concurrently from the problems panel', async () => {
    const { captured } = renderEditor()
    await screen.findAllByRole('tab')
    const doc = captured.state!.doc
    const fixture = danglingEdgeDoc()
    act(() => {
      Y.applyUpdate(doc, Y.encodeStateAsUpdate(fixture.doc))
      useEditorStore.getState().setActiveDiagram(fixture.diagramId)
    })

    const panel = screen.getByTestId('problems-panel')
    const row = await within(panel).findByTestId('problem-row')
    expect(row).toHaveAttribute('data-code', 'missing-endpoint')
    // Not drawn on the canvas, so the row cannot focus it.
    expect(
      within(row)
        .getAllByRole('button')
        .map((button) => button.textContent?.trim()),
    ).toEqual([messages.lint.deleteDangling])
    expect(within(screen.getByTestId('diagram-canvas')).getAllByTestId('node-classifier')).toHaveLength(1)

    await userEvent.click(within(row).getByRole('button', { name: messages.lint.deleteDangling }))
    expect(readDiagramSnapshot(doc, fixture.diagramId).edges).toEqual([])
    await waitFor(() => expect(panel).toHaveTextContent(messages.lint.summary(0)))
  })

  it('opens the keyboard map from the toolbar and from the keyboard', async () => {
    renderEditor()
    await screen.findAllByRole('tab')

    await userEvent.click(screen.getByTestId('open-shortcuts'))
    expect(await screen.findByTestId('shortcuts-dialog')).toHaveTextContent(messages.shortcuts.keys.undo)

    await userEvent.click(screen.getByRole('button', { name: messages.shortcuts.close }))
    await waitFor(() => expect(screen.queryByTestId('shortcuts-dialog')).toBeNull())

    fireEvent.keyDown(document.body, { key: '?', shiftKey: true })
    expect(await screen.findByTestId('shortcuts-dialog')).toBeInTheDocument()
  })

  it('leads back to the project list, but only from a project', async () => {
    const { router } = renderEditor({ projectId: 'p-1', title: 'Thư viện' })
    await screen.findAllByRole('tab')

    const back = screen.getByTestId('back-to-projects')
    expect(back).toHaveAccessibleName(messages.collab.backToProjects)
    expect(back).toHaveAttribute('href', '/')

    await userEvent.click(back)
    await waitFor(() => expect(router.state.location.pathname).toBe('/'))
  })

  it('offers no way back from the playground, which has no dashboard behind it', async () => {
    renderEditor()
    await screen.findAllByRole('tab')
    expect(screen.queryByTestId('back-to-projects')).toBeNull()
  })

  it('shows what to do on an empty diagram', async () => {
    renderEditor()
    await screen.findAllByRole('tab')

    const onboarding = screen.getByTestId('empty-diagram')
    for (const step of messages.diagram.onboardingSteps.usecase) expect(onboarding).toHaveTextContent(step)

    await userEvent.click(screen.getByTestId('palette-actor'))
    expect(screen.queryByTestId('empty-diagram')).toBeNull()
  })

  it('toggles area selection from the canvas controls and deletes a selected group in one go', async () => {
    const { captured } = renderEditor()
    await screen.findAllByRole('tab')
    const doc = captured.state!.doc
    const usecaseId = listDiagrams(doc)[0]!.id
    const elements = () => readDiagramSnapshot(doc, usecaseId).nodes.filter((node) => node.nodeType !== 'system')

    const toggle = screen.getByTestId('toggle-select-mode')
    expect(toggle).toHaveAttribute('aria-pressed', 'false')
    await userEvent.click(toggle)
    expect(toggle).toHaveAttribute('aria-pressed', 'true')
    fireEvent.keyDown(document.body, { key: 'v' })
    expect(toggle).toHaveAttribute('aria-pressed', 'false')

    expect(screen.queryByTestId('delete-selected')).toBeNull()
    await userEvent.click(screen.getByTestId('palette-actor'))
    await userEvent.click(screen.getByTestId('palette-usecase'))
    act(() => useEditorStore.getState().setSelection({ nodes: elements().map((node) => node.key), edges: [] }))

    await userEvent.click(screen.getByRole('button', { name: messages.canvas.deleteSelected(2) }))
    expect(elements()).toHaveLength(0)
  })

  it('keeps the chrome quiet: icon buttons, a check when nothing is wrong, constraints folded, no minimap', async () => {
    renderEditor()
    await screen.findAllByRole('tab')

    // Toolbar buttons are icons: their name is for assistive technology and the tooltip, not printed beside them.
    for (const name of [
      messages.diagram.autoLayout,
      messages.diagram.undo,
      messages.diagram.redo,
      messages.export.menu,
    ]) {
      expect(screen.getByRole('button', { name }).textContent).toBe('')
    }

    const problems = screen.getByTestId('problems-panel')
    expect(problems).toHaveAttribute('data-count', '0')
    expect(problems).toHaveAttribute('title', messages.lint.empty)
    expect(within(problems).queryByRole('button')).toBeNull()

    const constraints = screen.getByTestId('diagram-constraints') as HTMLDetailsElement
    expect(constraints.open).toBe(false)
    expect(within(constraints).getByText(messages.inspector.diagramConstraints(0))).toBeInTheDocument()
    await userEvent.click(within(constraints).getByText(messages.inspector.diagramConstraints(0)))
    expect(constraints.open).toBe(true)

    const canvas = screen.getByTestId('diagram-canvas')
    expect(canvas.querySelector('.react-flow__minimap')).toBeNull()
    const minimap = screen.getByTestId('toggle-minimap')
    expect(minimap).toHaveAttribute('aria-pressed', 'false')
    await userEvent.click(minimap)
    expect(minimap).toHaveAttribute('aria-pressed', 'true')
    expect(canvas.querySelector('.react-flow__minimap')).not.toBeNull()
    await userEvent.click(minimap)
    expect(canvas.querySelector('.react-flow__minimap')).toBeNull()
  })

  it('closes the getting-started guide with its X and brings it back on request', async () => {
    renderEditor()
    await screen.findAllByRole('tab')

    expect(screen.getByRole('dialog', { name: messages.diagram.onboardingTitle })).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: messages.diagram.onboardingClose }))
    expect(screen.queryByRole('dialog', { name: messages.diagram.onboardingTitle })).toBeNull()
    expect(screen.getByTestId('empty-diagram')).toHaveTextContent(messages.diagram.emptyCanvas)

    await userEvent.click(screen.getByTestId('reopen-tutorial'))
    expect(screen.getByRole('dialog', { name: messages.diagram.onboardingTitle })).toBeInTheDocument()
  })

  it('opens and hides the AI panel from the toolbar; the playground has no AI', async () => {
    renderEditor()
    await screen.findAllByRole('tab')
    expect(screen.getByTestId('ai-panel')).not.toBeVisible()

    await userEvent.click(screen.getByTestId('ai-panel-toggle'))
    const ai = screen.getByTestId('ai-panel')
    expect(ai).toHaveTextContent(messages.ai.projectOnly)

    await userEvent.click(within(ai).getByRole('button', { name: messages.ai.closePanel }))
    expect(screen.getByTestId('ai-panel')).not.toBeVisible()
  })
})
