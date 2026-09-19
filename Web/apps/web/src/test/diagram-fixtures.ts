import { addClassifier, applyIr, connect, createDiagram, deleteElements, type DiagramType } from '@uml/diagram-core'
import * as Y from 'yjs'

/** A document holding one diagram filled from an IR (lint problems allowed, broken references are not). */
export function docFromIr(type: DiagramType, ir: unknown) {
  const doc = new Y.Doc()
  const diagramId = createDiagram(doc, { type, name: type === 'usecase' ? 'Library' : 'Model' })
  const { idToKey } = applyIr(doc, diagramId, ir, { mode: 'replace' })
  return { doc, diagramId, idToKey }
}

/**
 * A class diagram whose relation points at a class deleted by someone else at the same time: one client deletes
 * `Author` while another connects `Book` to it, then both documents merge.
 */
export function danglingEdgeDoc() {
  const doc = new Y.Doc()
  const diagramId = createDiagram(doc, { type: 'class', name: 'Model' })
  const book = addClassifier(doc, diagramId, { name: 'Book' })
  const author = addClassifier(doc, diagramId, { name: 'Author' })
  const other = new Y.Doc()
  Y.applyUpdate(other, Y.encodeStateAsUpdate(doc))
  deleteElements(doc, diagramId, [author])
  const edge = connect(other, diagramId, book, author)
  Y.applyUpdate(doc, Y.encodeStateAsUpdate(other))
  other.destroy()
  return { doc, diagramId, book, edge }
}

/** A dataset sample file (usecase + class), the shape of `ml/schema/samples/sample_*.json`. Lint-clean. */
export const sampleFile = {
  schemaVersion: '1.2',
  id: 'sample_test',
  usecase: {
    schemaVersion: '1.2',
    system: { name: 'Library' },
    actors: [
      { id: 'a1', name: 'Member', kind: 'primary' },
      { id: 'a2', name: 'Payment Gateway', kind: 'secondary' },
    ],
    useCases: [
      { id: 'uc1', name: 'Borrow Book', description: 'Member borrows a copy.' },
      { id: 'uc2', name: 'Pay Fine', description: 'Member pays a late fee.' },
    ],
    relations: [
      { id: 'r1', type: 'association', from: 'a1', to: 'uc1' },
      { id: 'r2', type: 'extend', from: 'uc2', to: 'uc1', condition: 'book returned late' },
      { id: 'r3', type: 'association', from: 'a2', to: 'uc2' },
    ],
    constraints: [],
  },
  class: {
    schemaVersion: '1.2',
    classes: [
      { id: 'c1', name: 'Item', kind: 'class', isAbstract: true, attributes: [], methods: [] },
      {
        id: 'c2',
        name: 'Book',
        kind: 'class',
        isAbstract: false,
        attributes: [{ name: 'status', type: 'Status', visibility: 'private' }],
        methods: [],
      },
      { id: 'c3', name: 'Status', kind: 'enum', isAbstract: false, attributes: [], methods: [], literals: ['OK'] },
    ],
    relations: [
      { id: 'e1', type: 'inheritance', from: 'c2', to: 'c1' },
      { id: 'e2', type: 'dependency', from: 'c2', to: 'c3' },
    ],
    constraints: [],
  },
}
