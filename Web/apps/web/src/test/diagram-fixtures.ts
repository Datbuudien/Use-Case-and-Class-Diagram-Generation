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
