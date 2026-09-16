// Documents can contain data written by another client version or lint-dirty IR from the AI track.
import { describe, expect, it } from 'vitest'
import type * as Y from 'yjs'
import {
  addAttribute,
  addClassifier,
  addConstraint,
  addLiteral,
  applyIr,
  attachMap,
  changeRelationType,
  exportDiagram,
  getDiagram,
  readDiagramSnapshot,
  updateClassifier,
  updateConstraint,
  type ClassDiagram,
  type UseCaseDiagram,
} from '../../src'
import { classifier, edgesOf, emptyDoc, errorCode } from '../helpers/docs'

describe('reading malformed document data', () => {
  it('skips members, params, literals and constraints that do not have the expected shape', () => {
    const { doc, id } = emptyDoc('class')
    const key = addClassifier(doc, id, { name: 'Book' })
    const good = addAttribute(doc, id, key, { name: 'title' })
    const parts = getDiagram(doc, id)
    doc.transact(() => {
      const node = parts.nodes.get(key)!
      const attributes = node.get('attributes') as Y.Map<Y.Map<unknown>>
      attachMap(attributes, 'no-type').set('name', 'orphan')
      const badVisibility = attachMap(attributes, 'bad-visibility')
      badVisibility.set('name', 'x')
      badVisibility.set('type', 'String')
      badVisibility.set('visibility', 'secret')
      const methods = node.get('methods') as Y.Map<Y.Map<unknown>>
      const method = attachMap(methods, 'method')
      method.set('name', 'find')
      method.set('returnType', 'void')
      method.set('visibility', 'public')
      method.set('params', [{ name: 'q', type: 'String' }, null, { name: 1 }, 'junk'])
      const noParams = attachMap(methods, 'no-params')
      noParams.set('name', 'close')
      noParams.set('returnType', 'void')
      noParams.set('visibility', 'public')
      noParams.set('params', 'not-an-array')
      attachMap(methods, 'nameless').set('returnType', 'void')
      ;(node.get('literals') as Y.Array<unknown>).push([42, 'OK'])
      const weird = attachMap(parts.nodes, 'weird-kind')
      weird.set('nodeType', 'classifier')
      weird.set('name', 'Thing')
      weird.set('kind', 'struct')
      const constraint = attachMap(parts.constraints, 'bad-constraint')
      constraint.set('target', key)
      constraint.set('category', 'wish')
      constraint.set('text', 'Never.')
    })
    const node = classifier(doc, id, key)
    expect(node.attributes.map((a) => a.key)).toEqual([good])
    expect(node.methods.map((m) => [m.name, m.params])).toEqual(
      expect.arrayContaining([
        ['find', [{ name: 'q', type: 'String', isNullable: false }]],
        ['close', []],
      ]),
    )
    expect(node.methods).toHaveLength(2)
    expect(node.literals).toEqual(['OK'])
    const snapshot = readDiagramSnapshot(doc, id)
    expect(snapshot.nodes.map((n) => n.key)).toEqual([key])
    expect(snapshot.constraints).toEqual([])
  })

  it('recreates missing member collections and literal arrays when they are needed', () => {
    const { doc, id } = emptyDoc('class')
    const key = addClassifier(doc, id, { kind: 'enum', name: 'Status' })
    const parts = getDiagram(doc, id)
    doc.transact(() => {
      const node = parts.nodes.get(key)!
      node.delete('literals')
      node.delete('attributes')
    })
    expect(addLiteral(doc, id, key)).toBe('VALUE')
    updateClassifier(doc, id, key, { kind: 'class' })
    addAttribute(doc, id, key, { name: 'code' })
    expect(classifier(doc, id, key)).toMatchObject({ kind: 'class', literals: [], attributes: [{ name: 'code' }] })

    doc.transact(() => {
      const actorLike = attachMap(parts.nodes, 'not-a-classifier')
      actorLike.set('nodeType', 'actor')
      actorLike.set('name', 'Visitor')
    })
    expect(errorCode(() => addAttribute(doc, id, 'not-a-classifier'))).toBe('element-not-found')
  })

  it('adds the system boundary back when applying IR to a diagram that lost it', () => {
    const { doc, id } = emptyDoc('usecase')
    const parts = getDiagram(doc, id)
    doc.transact(() => parts.nodes.forEach((_, key) => parts.nodes.delete(key)))
    const result = applyIr(
      doc,
      id,
      { schemaVersion: '1.2', system: { name: 'Clinic' }, actors: [], useCases: [], relations: [], constraints: [] },
      { mode: 'merge' },
    )
    expect(result.createdKeys).toHaveLength(1)
    expect((exportDiagram(doc, id).ir as UseCaseDiagram).system.name).toBe('Clinic')
    expect(readDiagramSnapshot(doc, id).nodes).toEqual([expect.objectContaining({ nodeType: 'system' })])
  })
})

describe('repairing lint-dirty IR with commands', () => {
  it('turning a stray class → enum edge into a dependency merges it with the existing one', () => {
    const { doc: target, id: diagramId } = emptyDoc('class')
    const ir: ClassDiagram = {
      schemaVersion: '1.2',
      classes: [
        {
          id: 'c1',
          name: 'Book',
          kind: 'class',
          isAbstract: false,
          attributes: [{ name: 'status', type: 'Status', visibility: 'private' }],
          methods: [],
        },
        { id: 'c2', name: 'Status', kind: 'enum', isAbstract: false, attributes: [], methods: [], literals: ['OK'] },
      ],
      relations: [
        { id: 'e1', type: 'dependency', from: 'c1', to: 'c2' },
        { id: 'e2', type: 'association', from: 'c1', to: 'c2', fromMultiplicity: '1', toMultiplicity: '1' },
      ],
      constraints: [],
    }
    const { idToKey } = applyIr(target, diagramId, ir, { mode: 'replace' })
    expect(changeRelationType(target, diagramId, idToKey.e2!, 'dependency')).toBe(idToKey.e1)
    expect(edgesOf(target, diagramId).map((edge) => edge.key)).toEqual([idToKey.e1])
  })

  it('updates constraints field by field', () => {
    const { doc, id } = emptyDoc('class')
    const key = addClassifier(doc, id)
    const constraint = addConstraint(doc, id, { target: key, category: 'invariant', text: 'Valid.' })
    updateConstraint(doc, id, constraint, { category: 'uniqueness' })
    updateConstraint(doc, id, constraint, { text: 'Unique code.' })
    expect(readDiagramSnapshot(doc, id).constraints[0]).toMatchObject({
      target: key,
      category: 'uniqueness',
      text: 'Unique code.',
    })
  })
})
