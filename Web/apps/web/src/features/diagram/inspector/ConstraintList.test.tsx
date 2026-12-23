import {
  addClassifier,
  addConstraint,
  addUseCase,
  connect,
  CONSTRAINT_CATEGORIES,
  createDiagram,
  deleteElements,
  readDiagramSnapshot,
  type DiagramSnapshot,
} from '@uml/diagram-core'
import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'
import * as Y from 'yjs'
import { messages } from '@/messages'
import { DiagramContext } from '../canvas/diagram-context'
import { ConstraintList } from './ConstraintList'

/** A class diagram with two classes and the association between them. */
function classDiagram() {
  const doc = new Y.Doc()
  const diagramId = createDiagram(doc, { type: 'class', name: 'Model' })
  const book = addClassifier(doc, diagramId, { name: 'Book' })
  const loan = addClassifier(doc, diagramId, { name: 'Loan' })
  const edge = connect(doc, diagramId, book, loan)
  return { doc, diagramId, book, loan, edge }
}

function renderList(
  doc: Y.Doc,
  diagramId: string,
  { target, canEdit = true }: { target?: string; canEdit?: boolean } = {},
) {
  const snapshot: DiagramSnapshot = readDiagramSnapshot(doc, diagramId)
  const view = render(
    <DiagramContext.Provider value={{ doc, diagramId, snapshot, canEdit }}>
      <ConstraintList target={target} />
    </DiagramContext.Provider>,
  )
  const rerender = () =>
    view.rerender(
      <DiagramContext.Provider value={{ doc, diagramId, snapshot: readDiagramSnapshot(doc, diagramId), canEdit }}>
        <ConstraintList target={target} />
      </DiagramContext.Provider>,
    )
  return { ...view, rerender, user: userEvent.setup() }
}

/** A use case diagram with one use case. */
function useCaseDiagram() {
  const doc = new Y.Doc()
  const diagramId = createDiagram(doc, { type: 'usecase', name: 'Library', systemName: 'Library' })
  return { doc, diagramId, borrow: addUseCase(doc, diagramId, { name: 'Borrow Book' }) }
}

const categoriesIn = (container: HTMLElement) =>
  within(within(container).getByLabelText(messages.inspector.fields.category))
    .getAllByRole('option')
    .map((option) => (option as HTMLOptionElement).value)

const constraintsOf = (doc: Y.Doc, diagramId: string) => readDiagramSnapshot(doc, diagramId).constraints

describe('the constraint editor', () => {
  it('offers the elements and the relations of the diagram as targets, in two groups', () => {
    const { doc, diagramId, book, loan, edge } = classDiagram()
    renderList(doc, diagramId)

    const picker = screen.getByLabelText(messages.inspector.fields.target)
    expect(
      within(picker)
        .getAllByRole('group')
        .map((group) => group.getAttribute('label')),
    ).toEqual([messages.inspector.constraintTargets, messages.inspector.constraintRelationTargets])
    expect(
      within(picker)
        .getAllByRole('option')
        .map((option) => (option as HTMLOptionElement).value),
    ).toEqual([book, loan, edge])
    expect(within(picker).getByText('Book → Loan (association)')).toBeInTheDocument()
  })

  it('leaves out the system boundary, which has no id of its own in the IR', () => {
    const doc = new Y.Doc()
    const diagramId = createDiagram(doc, { type: 'usecase', name: 'Library', systemName: 'Library' })
    const snapshot = readDiagramSnapshot(doc, diagramId)
    expect(snapshot.nodes.some((node) => node.nodeType === 'system')).toBe(true)
    renderList(doc, diagramId)

    expect(screen.queryByLabelText(messages.inspector.fields.target)).toBeNull()
    expect(screen.getByText(messages.inspector.constraintNoTarget)).toBeInTheDocument()
  })

  it('writes the chosen category and explains what it means', async () => {
    const { doc, diagramId, book } = classDiagram()
    addConstraint(doc, diagramId, { target: book, category: 'invariant', text: 'copies >= 0' })
    const { user, rerender } = renderList(doc, diagramId, { target: book })

    const row = screen.getByTestId('constraint-row')
    expect(within(row).getByText(messages.inspector.constraintCategories.invariant)).toBeInTheDocument()

    await user.selectOptions(within(row).getByLabelText(messages.inspector.fields.category), 'derivation')
    expect(constraintsOf(doc, diagramId)[0]?.category).toBe('derivation')
    rerender()
    expect(
      within(screen.getByTestId('constraint-row')).getByText(messages.inspector.constraintCategories.derivation),
    ).toBeInTheDocument()
  })

  it('offers every category in a class diagram', () => {
    const { doc, diagramId, book } = classDiagram()
    renderList(doc, diagramId, { target: book })

    const form = screen.getByText(messages.inspector.addConstraint).closest('div')!
    expect(categoriesIn(form)).toEqual([...CONSTRAINT_CATEGORIES])
  })

  it('leaves derivation out in a use case diagram, which has no derived attribute', () => {
    const { doc, diagramId, borrow } = useCaseDiagram()
    addConstraint(doc, diagramId, { target: borrow, category: 'precondition', text: 'member is signed in' })
    renderList(doc, diagramId, { target: borrow })

    const others = CONSTRAINT_CATEGORIES.filter((category) => category !== 'derivation')
    const form = screen.getByText(messages.inspector.addConstraint).closest('div')!
    expect(categoriesIn(form)).toEqual(others)
    expect(categoriesIn(screen.getByTestId('constraint-row'))).toEqual(others)
  })

  it('still shows a derivation that a use case diagram already holds, and lets it be changed', async () => {
    const { doc, diagramId, borrow } = useCaseDiagram()
    addConstraint(doc, diagramId, { target: borrow, category: 'derivation', text: 'fine = days late * rate' })
    const { user } = renderList(doc, diagramId, { target: borrow })

    const picker = within(screen.getByTestId('constraint-row')).getByLabelText(messages.inspector.fields.category)
    expect(picker).toHaveValue('derivation')
    expect(constraintsOf(doc, diagramId)[0]?.category).toBe('derivation')

    await user.selectOptions(picker, 'postcondition')
    expect(constraintsOf(doc, diagramId)[0]?.category).toBe('postcondition')
  })

  it('moves a constraint to another element through the target picker', async () => {
    const { doc, diagramId, book, edge } = classDiagram()
    addConstraint(doc, diagramId, { target: book, category: 'invariant', text: 'copies >= 0' })
    const { user } = renderList(doc, diagramId)

    await user.selectOptions(
      within(screen.getByTestId('constraint-row')).getByLabelText(messages.inspector.fields.target),
      edge,
    )
    expect(constraintsOf(doc, diagramId)[0]?.target).toBe(edge)
  })

  it('keeps a target deleted by someone else visible instead of showing another element as the chosen one', () => {
    // Deleting an element takes its constraints with it, so a constraint can only outlive its target when the two
    // happened in different browsers at the same time and the documents then merged.
    const { doc, diagramId, loan } = classDiagram()
    const other = new Y.Doc()
    Y.applyUpdate(other, Y.encodeStateAsUpdate(doc))
    addConstraint(other, diagramId, { target: loan, category: 'invariant', text: 'dueDate is set' })
    deleteElements(doc, diagramId, [loan])
    Y.applyUpdate(doc, Y.encodeStateAsUpdate(other))
    other.destroy()
    renderList(doc, diagramId)

    const picker = screen.getByTestId('constraint-row').querySelector('select')!
    expect(picker).toHaveValue(loan)
    expect(within(picker).getByText(messages.inspector.constraintTargetMissing(loan))).toBeDisabled()
    // The remaining class is offered, but nothing was silently written over the constraint.
    expect(within(picker).getByText('Book')).toBeEnabled()
    expect(constraintsOf(doc, diagramId)[0]?.target).toBe(loan)
  })

  it('adds a constraint for the element being inspected without asking for a target', async () => {
    const { doc, diagramId, book } = classDiagram()
    const { user } = renderList(doc, diagramId, { target: book })

    const form = screen.getByText(messages.inspector.addConstraint).closest('div')!
    await user.selectOptions(within(form).getByLabelText(messages.inspector.fields.category), 'precondition')
    await user.type(within(form).getByLabelText(messages.inspector.newConstraintText), 'member is signed in')
    await user.click(within(form).getByRole('button', { name: new RegExp(messages.inspector.addConstraint) }))

    expect(constraintsOf(doc, diagramId)).toEqual([
      expect.objectContaining({ target: book, category: 'precondition', text: 'member is signed in' }),
    ])
  })

  it('offers a viewer no way to add, change or remove one', () => {
    const { doc, diagramId, book } = classDiagram()
    addConstraint(doc, diagramId, { target: book, category: 'invariant', text: 'copies >= 0' })
    renderList(doc, diagramId, { canEdit: false })

    expect(screen.queryByText(messages.inspector.addConstraint)).toBeNull()
    expect(screen.getByRole('button', { name: messages.inspector.remove })).toBeDisabled()
    // Refused by the component itself, not only by the disabled fieldset the inspector puts around it: a write a
    // viewer gets through would be dropped by the server and leave this tab unsynced for good (KI-033).
    const row = screen.getByTestId('constraint-row')
    expect(within(row).getByLabelText(messages.inspector.fields.target)).toBeDisabled()
    expect(within(row).getByLabelText(messages.inspector.fields.category)).toBeDisabled()
    expect(within(row).getByLabelText(messages.inspector.fields.text)).toBeDisabled()
  })
})
