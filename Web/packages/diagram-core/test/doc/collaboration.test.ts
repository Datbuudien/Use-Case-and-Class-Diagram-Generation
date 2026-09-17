import { describe, expect, it } from 'vitest'
import * as Y from 'yjs'
import {
  addAttribute,
  addClassifier,
  applyIr,
  connect,
  createDiagram,
  createUndoManager,
  deleteElements,
  exportDiagram,
  lintDiagram,
  readDiagramSnapshot,
  renameNode,
  type ClassDiagram,
} from '../../src'
import { edgesOf, linkedDocs } from '../helpers/docs'

const sameExport = (a: Y.Doc, b: Y.Doc, id: string) => {
  expect(JSON.stringify(exportDiagram(a, id))).toBe(JSON.stringify(exportDiagram(b, id)))
  return exportDiagram(a, id)
}

function sharedClassDiagram() {
  const link = linkedDocs()
  const id = createDiagram(link.a, { type: 'class', name: 'Model' })
  const book = addClassifier(link.a, id, { name: 'Book' })
  const status = addClassifier(link.a, id, { kind: 'enum', name: 'Status' })
  return { ...link, id, book, status }
}

describe('two clients editing the same document', () => {
  it('stays in sync while connected', () => {
    const { a, b, id, book } = sharedClassDiagram()
    addAttribute(b, id, book, { name: 'title' })
    renameNode(a, id, book, 'Novel')
    expect(classNames(sameExport(a, b, id).ir)).toEqual(['Novel', 'Status'])
  })

  it('converges after concurrent renames and concurrent creations', () => {
    const { a, b, id, book, disconnect, reconnect } = sharedClassDiagram()
    disconnect()
    renameNode(a, id, book, 'Novel')
    renameNode(b, id, book, 'Manual')
    addClassifier(a, id, { name: 'Author' })
    addClassifier(b, id, { name: 'Publisher' })
    reconnect()
    const { ir } = sameExport(a, b, id)
    expect(classNames(ir)).toHaveLength(4)
    expect(classNames(ir)).toEqual(expect.arrayContaining(['Status', 'Author', 'Publisher']))
  })

  it('concurrent enum attributes produce a single dependency edge', () => {
    const { a, b, id, book, status, disconnect, reconnect } = sharedClassDiagram()
    disconnect()
    addAttribute(a, id, book, { name: 'status', type: 'Status' })
    addAttribute(b, id, book, { name: 'previousStatus', type: 'Status' })
    reconnect()
    const { ir } = sameExport(a, b, id)
    expect(edgesOf(a, id).filter((edge) => edge.type === 'dependency')).toEqual([
      expect.objectContaining({ from: book, to: status }),
    ])
    expect(lintDiagram('class', ir)).toEqual([])
  })

  it('an edge to a node deleted concurrently is kept and reported by lint', () => {
    const { a, b, id, book, disconnect, reconnect } = sharedClassDiagram()
    const author = addClassifier(a, id, { name: 'Author' })
    disconnect()
    deleteElements(a, id, [author])
    connect(b, id, book, author)
    reconnect()
    const { ir } = sameExport(a, b, id)
    const relation = (ir as ClassDiagram).relations[0]!
    expect(relation.to).toBe(`missing:${author}`)
    expect(lintDiagram('class', ir).map((error) => error.code)).toEqual(['missing-endpoint'])
  })
})

describe('undo', () => {
  it('undoes local commands step by step and never remote changes', () => {
    const { a, b, id, book } = sharedClassDiagram()
    const undo = createUndoManager(b)
    renameNode(a, id, book, 'Remote')
    expect(undo.undoStack).toHaveLength(0)

    addClassifier(b, id, { name: 'Local' })
    undo.stopCapturing()
    addAttribute(b, id, book, { name: 'isbn' })
    undo.undo()
    expect(readDiagramSnapshot(b, id).nodes.find((n) => n.key === book)).toMatchObject({ attributes: [] })
    undo.undo()
    expect(classNames(exportDiagram(b, id).ir)).toEqual(['Remote', 'Status'])
    expect(classNames(exportDiagram(a, id).ir)).toEqual(['Remote', 'Status'])
    undo.redo()
    expect(classNames(exportDiagram(a, id).ir)).toEqual(['Remote', 'Status', 'Local'])
  })

  it('keeps commands made in quick succession as separate undo steps', () => {
    const doc = new Y.Doc()
    const id = createDiagram(doc, { type: 'class', name: 'Model' }, 'seed')
    const undo = createUndoManager(doc)
    const book = addClassifier(doc, id, { name: 'Book' })
    renameNode(doc, id, book, 'Novel')
    deleteElements(doc, id, [book])
    expect(undo.undoStack).toHaveLength(3)
    undo.undo()
    expect(classNames(exportDiagram(doc, id).ir)).toEqual(['Novel'])
    undo.undo()
    expect(classNames(exportDiagram(doc, id).ir)).toEqual(['Book'])
  })

  it('does not track changes applied with another origin', () => {
    const doc = new Y.Doc()
    const id = createDiagram(doc, { type: 'class', name: 'Model' }, 'seed')
    const undo = createUndoManager(doc)
    applyIr(
      doc,
      id,
      { schemaVersion: '1.2', classes: [], relations: [], constraints: [] },
      { mode: 'replace', origin: 'collab-apply' },
    )
    addClassifier(doc, id, { name: 'Book' })
    undo.undo()
    expect(classNames(exportDiagram(doc, id).ir)).toEqual([])
    expect(undo.undoStack).toHaveLength(0)
  })
})

function classNames(ir: unknown): string[] {
  return (ir as ClassDiagram).classes.map((k) => k.name)
}
