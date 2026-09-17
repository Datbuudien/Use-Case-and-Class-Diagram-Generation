import { describe, expect, it } from 'vitest'
import {
  addActor,
  addConstraint,
  addUseCase,
  changeRelationType,
  connect,
  createUndoManager,
  deleteElements,
  exportDiagram,
  readDiagramSnapshot,
  relationTypesBetween,
  renameNode,
  reverseEdge,
  updateActor,
  updateConstraint,
  updateEdge,
  updateUseCase,
  writeLayout,
  type UseCaseDiagram,
} from '../../src'
import { codesOf, edge, emptyDoc, errorCode } from '../helpers/docs'

const systemKey = (doc: Parameters<typeof readDiagramSnapshot>[0], id: string) =>
  readDiagramSnapshot(doc, id).nodes.find((node) => node.nodeType === 'system')!.key

describe('use case commands', () => {
  it('creates lint-valid actors and use cases with unique default names', () => {
    const { doc, id } = emptyDoc('usecase')
    const reader = addActor(doc, id)
    const secondActor = addActor(doc, id, { name: 'Librarian', kind: 'secondary' })
    const borrow = addUseCase(doc, id)
    addUseCase(doc, id, { name: 'Return Book', description: 'Member returns a copy.' })
    const ir = exportDiagram(doc, id).ir as UseCaseDiagram
    expect(ir.actors).toEqual([
      { id: 'a1', name: 'Actor 1', kind: 'primary' },
      { id: 'a2', name: 'Librarian', kind: 'secondary' },
    ])
    expect(ir.useCases[0]).toEqual({ id: 'uc1', name: 'Use Case 1', description: 'Use Case 1' })
    // Reachability is a relational rule: new use cases are orphans until connected.
    expect(codesOf(doc, id)).toEqual(['orphan-usecase', 'orphan-usecase'])

    connect(doc, id, reader, borrow)
    const returnKey = readDiagramSnapshot(doc, id).nodes.find((node) => node.name === 'Return Book')!.key
    connect(doc, id, returnKey, secondActor)
    expect(codesOf(doc, id)).toEqual([])
  })

  it('stores use-case associations actor → use case and picks the first legal type', () => {
    const { doc, id } = emptyDoc('usecase')
    const actor = addActor(doc, id)
    const base = addUseCase(doc, id)
    const other = addUseCase(doc, id)
    const association = connect(doc, id, base, actor)
    expect(edge(doc, id, association)).toMatchObject({ type: 'association', from: actor, to: base })
    const include = connect(doc, id, base, other)
    expect(edge(doc, id, include)).toMatchObject({ type: 'include', from: base, to: other })
    expect(relationTypesBetween(doc, id, actor, base)).toEqual(['association'])
    expect(relationTypesBetween(doc, id, base, other)).toEqual(['include', 'extend', 'generalization'])
    expect(relationTypesBetween(doc, id, base, base)).toEqual([])
  })

  it('refuses illegal connections', () => {
    const { doc, id } = emptyDoc('usecase')
    const actor = addActor(doc, id)
    const otherActor = addActor(doc, id)
    const useCase = addUseCase(doc, id)
    expect(errorCode(() => connect(doc, id, actor, actor))).toBe('relation-not-allowed')
    expect(errorCode(() => connect(doc, id, actor, otherActor, { type: 'association' }))).toBe('relation-not-allowed')
    expect(errorCode(() => connect(doc, id, systemKey(doc, id), useCase))).toBe('relation-not-allowed')
    expect(errorCode(() => connect(doc, id, actor, 'ghost'))).toBe('element-not-found')
    expect(errorCode(() => connect(doc, id, useCase, actor, { type: 'dependency' }))).toBe('relation-not-allowed')
    expect(readDiagramSnapshot(doc, id).edges).toEqual([])
  })

  it('requires a condition for extend and removes it from other types', () => {
    const { doc, id } = emptyDoc('usecase')
    const a = addUseCase(doc, id)
    const b = addUseCase(doc, id)
    expect(errorCode(() => connect(doc, id, a, b, { type: 'extend' }))).toBe('condition-required')
    const include = connect(doc, id, a, b)
    expect(errorCode(() => changeRelationType(doc, id, include, 'extend'))).toBe('condition-required')
    changeRelationType(doc, id, include, 'extend', { condition: ' payment fails ' })
    expect(edge(doc, id, include)).toMatchObject({ type: 'extend', condition: 'payment fails' })
    updateEdge(doc, id, include, { condition: 'card declined' })
    expect(edge(doc, id, include).condition).toBe('card declined')
    expect(errorCode(() => updateEdge(doc, id, include, { condition: ' ' }))).toBe('condition-required')
    changeRelationType(doc, id, include, 'generalization')
    expect(edge(doc, id, include).condition).toBeUndefined()
    expect(errorCode(() => updateEdge(doc, id, include, { condition: 'x' }))).toBe('relation-not-allowed')
    expect(changeRelationType(doc, id, include, 'generalization')).toBe(include)
  })

  it('reverses only where lint and the canonical direction allow it', () => {
    const { doc, id } = emptyDoc('usecase')
    const actor = addActor(doc, id)
    const a = addUseCase(doc, id)
    const b = addUseCase(doc, id)
    const include = connect(doc, id, a, b)
    reverseEdge(doc, id, include)
    expect(edge(doc, id, include)).toMatchObject({ from: b, to: a })
    const association = connect(doc, id, actor, a)
    expect(errorCode(() => reverseEdge(doc, id, association))).toBe('relation-not-allowed')
    expect(errorCode(() => changeRelationType(doc, id, association, 'include'))).toBe('relation-not-allowed')
    expect(errorCode(() => reverseEdge(doc, id, 'ghost'))).toBe('element-not-found')
  })

  it('renames nodes and keeps a default description in step with the name', () => {
    const { doc, id } = emptyDoc('usecase')
    const useCase = addUseCase(doc, id)
    renameNode(doc, id, useCase, 'Borrow Book')
    expect(readDiagramSnapshot(doc, id).nodes[1]).toMatchObject({ name: 'Borrow Book', description: 'Borrow Book' })
    updateUseCase(doc, id, useCase, { description: 'Member borrows a copy.' })
    renameNode(doc, id, useCase, 'Borrow Copy')
    renameNode(doc, id, useCase, 'Borrow Copy')
    expect(readDiagramSnapshot(doc, id).nodes[1]).toMatchObject({
      name: 'Borrow Copy',
      description: 'Member borrows a copy.',
    })
    renameNode(doc, id, systemKey(doc, id), 'Library System')
    expect((exportDiagram(doc, id).ir as UseCaseDiagram).system.name).toBe('Library System')
    expect(errorCode(() => renameNode(doc, id, useCase, '  '))).toBe('name-required')
    expect(errorCode(() => updateUseCase(doc, id, useCase, { description: '' }))).toBe('text-required')
    expect(errorCode(() => updateActor(doc, id, useCase, { kind: 'secondary' }))).toBe('element-not-found')
    expect(errorCode(() => addActor(doc, id, { name: ' ' }))).toBe('name-required')
  })

  it('updates actor kind', () => {
    const { doc, id } = emptyDoc('usecase')
    const actor = addActor(doc, id)
    updateActor(doc, id, actor, { kind: 'secondary' })
    expect(readDiagramSnapshot(doc, id).nodes[1]).toMatchObject({ kind: 'secondary' })
  })

  it('deletes nodes with their edges, constraints and layout, never the system boundary', () => {
    const { doc, id } = emptyDoc('usecase')
    const actor = addActor(doc, id)
    const useCase = addUseCase(doc, id)
    const association = connect(doc, id, actor, useCase)
    const onNode = addConstraint(doc, id, { target: useCase, category: 'precondition', text: 'Member is signed in.' })
    const onEdge = addConstraint(doc, id, { target: association, category: 'authorization', text: 'Members only.' })
    const onActor = addConstraint(doc, id, { target: actor, category: 'invariant', text: 'Has a card.' })
    writeLayout(doc, id, { [useCase]: { x: 1, y: 2 } })

    const deleted = deleteElements(doc, id, [useCase, systemKey(doc, id), 'ghost'])
    expect(new Set(deleted)).toEqual(new Set([useCase, association, onNode, onEdge]))
    const snapshot = readDiagramSnapshot(doc, id)
    expect(snapshot.nodes.map((node) => node.nodeType)).toEqual(['system', 'actor'])
    expect(snapshot.constraints.map((constraint) => constraint.key)).toEqual([onActor])
    expect(snapshot.layout).toEqual({})
  })

  it('validates constraint targets and text', () => {
    const { doc, id } = emptyDoc('usecase')
    const actor = addActor(doc, id)
    const other = addActor(doc, id)
    const text = 'Has a card.'
    expect(errorCode(() => addConstraint(doc, id, { target: systemKey(doc, id), category: 'invariant', text }))).toBe(
      'element-not-found',
    )
    expect(errorCode(() => addConstraint(doc, id, { target: actor, category: 'invariant', text: ' ' }))).toBe(
      'text-required',
    )
    const key = addConstraint(doc, id, { target: actor, category: 'invariant', text })
    updateConstraint(doc, id, key, { target: other, category: 'uniqueness', text: 'One card per member.' })
    expect(readDiagramSnapshot(doc, id).constraints[0]).toMatchObject({
      target: other,
      category: 'uniqueness',
      text: 'One card per member.',
    })
    expect(errorCode(() => updateConstraint(doc, id, 'ghost', { text }))).toBe('element-not-found')
    expect(errorCode(() => updateConstraint(doc, id, key, { target: 'ghost' }))).toBe('element-not-found')
  })
})

describe('node placement', () => {
  it('writes the position of a new node in the same undo step', () => {
    const { doc, id } = emptyDoc('usecase')
    const undo = createUndoManager(doc)
    const actor = addActor(doc, id, { at: { x: 10.6, y: -20.2 } })
    const useCase = addUseCase(doc, id, { at: { x: Number.NaN, y: 0 } })
    expect(readDiagramSnapshot(doc, id).layout).toEqual({ [actor]: { x: 11, y: -20 } })
    expect(readDiagramSnapshot(doc, id).layout[useCase]).toBeUndefined()
    undo.stopCapturing()
    undo.undo()
    undo.undo()
    expect(readDiagramSnapshot(doc, id).layout).toEqual({})
  })
})
