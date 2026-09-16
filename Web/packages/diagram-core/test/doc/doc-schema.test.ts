import { describe, expect, it } from 'vitest'
import * as Y from 'yjs'
import {
  comparePositioned,
  createDiagram,
  deleteDiagram,
  findDiagram,
  getAiBatches,
  getDiagram,
  getDiagrams,
  getDocMeta,
  initDoc,
  listDiagrams,
  lowerFirst,
  orderedPositions,
  positionAfter,
  positionsAfterMove,
  readDiagramSnapshot,
  renameDiagram,
  renameTypeReference,
  uniqueName,
  uniqueWithSuffix,
  writeLayout,
  addActor,
  type YRecord,
} from '../../src'
import { emptyDoc, errorCode } from '../helpers/docs'

describe('document structure', () => {
  it('initialises the document meta once', () => {
    const doc = new Y.Doc()
    initDoc(doc)
    const createdAt = getDocMeta(doc).get('createdAt')
    initDoc(doc)
    expect(getDocMeta(doc).toJSON()).toEqual({ schemaVersion: '1.2', createdAt })
    expect(getAiBatches(doc).size).toBe(0)
  })

  it('creates tabs in order; a use case diagram starts with its system boundary', () => {
    const doc = new Y.Doc()
    const usecase = createDiagram(doc, { type: 'usecase', name: ' Library ', systemName: 'Library System' })
    const model = createDiagram(doc, { type: 'class', name: 'Model' })
    expect(listDiagrams(doc).map(({ id, type, name }) => ({ id, type, name }))).toEqual([
      { id: usecase, type: 'usecase', name: 'Library' },
      { id: model, type: 'class', name: 'Model' },
    ])
    expect(readDiagramSnapshot(doc, usecase).nodes).toEqual([
      expect.objectContaining({ nodeType: 'system', name: 'Library System' }),
    ])
    expect(readDiagramSnapshot(doc, model).nodes).toEqual([])

    renameDiagram(doc, model, 'Domain')
    expect(listDiagrams(doc)[1]?.name).toBe('Domain')
    deleteDiagram(doc, usecase)
    expect(listDiagrams(doc).map((diagram) => diagram.id)).toEqual([model])
  })

  it('reports missing diagrams, wrong types and blank names', () => {
    const { doc, id } = emptyDoc('class')
    expect(errorCode(() => getDiagram(doc, 'nope'))).toBe('diagram-not-found')
    expect(errorCode(() => getDiagram(doc, id, 'usecase'))).toBe('wrong-diagram-type')
    expect(errorCode(() => addActor(doc, id))).toBe('wrong-diagram-type')
    expect(errorCode(() => createDiagram(doc, { type: 'class', name: '  ' }))).toBe('name-required')
    expect(errorCode(() => renameDiagram(doc, id, ''))).toBe('name-required')
  })

  it('ignores malformed diagram entries', () => {
    const doc = new Y.Doc()
    doc.transact(() => getDiagrams(doc).set('broken', new Y.Map<unknown>() as YRecord))
    expect(findDiagram(doc, 'broken')).toBeUndefined()
    expect(listDiagrams(doc)).toEqual([])
  })

  it('snapshots skip malformed elements', () => {
    const { doc, id } = emptyDoc('usecase')
    const parts = getDiagram(doc, id)
    doc.transact(() => {
      const bad = new Y.Map<unknown>()
      parts.nodes.set('no-name', bad)
      bad.set('nodeType', 'actor')
      const unknown = new Y.Map<unknown>()
      parts.nodes.set('unknown', unknown)
      unknown.set('nodeType', 'widget')
      unknown.set('name', 'x')
      const edge = new Y.Map<unknown>()
      parts.edges.set('bad-edge', edge)
      edge.set('type', 'inheritance')
      edge.set('from', 'a')
      edge.set('to', 'b')
      const layout = new Y.Map<unknown>()
      parts.layout.set('no-x', layout)
      layout.set('y', 1)
    })
    const snapshot = readDiagramSnapshot(doc, id)
    expect(snapshot.nodes.map((node) => node.nodeType)).toEqual(['system'])
    expect(snapshot.edges).toEqual([])
    expect(snapshot.layout).toEqual({})
  })

  it('writes rounded layout for existing nodes only', () => {
    const { doc, id } = emptyDoc('usecase')
    const actor = addActor(doc, id)
    writeLayout(doc, id, { [actor]: { x: 10.4, y: 20.6, w: Number.NaN }, ghost: { x: 1, y: 1 } })
    expect(readDiagramSnapshot(doc, id).layout).toEqual({ [actor]: { x: 10, y: 21 } })
    writeLayout(doc, id, { [actor]: { x: 10, y: 21, w: 80, h: 110 } })
    expect(readDiagramSnapshot(doc, id).layout).toEqual({ [actor]: { x: 10, y: 21, w: 80, h: 110 } })
  })
})

describe('positions', () => {
  it('orders by position then key', () => {
    expect(comparePositioned({ key: 'b', pos: 'a0' }, { key: 'a', pos: 'a1' })).toBe(-1)
    expect(comparePositioned({ key: 'b', pos: 'a1' }, { key: 'a', pos: 'a1' })).toBe(1)
    expect(comparePositioned({ key: 'a', pos: 'a1' }, { key: 'a', pos: 'a1' })).toBe(0)
  })

  it('keeps positions that are already in order and slots new or out-of-order items between', () => {
    const [p1, p2, p3] = orderedPositions([null, null, null]) as [string, string, string]
    expect(p1 < p2 && p2 < p3).toBe(true)
    const kept = orderedPositions([p1, null, p3])
    expect(kept[0]).toBe(p1)
    expect(kept[2]).toBe(p3)
    expect(kept[1]! > p1 && kept[1]! < p3).toBe(true)
    const reordered = orderedPositions([p3, p1, p2])
    expect(reordered[0]).toBe(p3)
    expect(reordered[0]! < reordered[1]! && reordered[1]! < reordered[2]!).toBe(true)
    expect(positionAfter([p1, p3, p2]) > p3).toBe(true)
  })

  it('moves an item between its neighbours, renumbering when neighbours share a position', () => {
    const items = [
      { key: 'a', pos: 'a0' },
      { key: 'b', pos: 'a1' },
      { key: 'c', pos: 'a2' },
    ]
    const moved = positionsAfterMove(items, 2, 0)
    expect(moved.size).toBe(1)
    expect(moved.get('c')! < 'a0').toBe(true)
    expect(positionsAfterMove(items, 0, -1).size).toBe(0)
    expect(positionsAfterMove(items, 0, 0).size).toBe(0)
    const tied = [
      { key: 'a', pos: 'a0' },
      { key: 'b', pos: 'a0' },
      { key: 'c', pos: 'a1' },
    ]
    const renumbered = positionsAfterMove(tied, 2, 1)
    expect(renumbered.size).toBe(3)
    expect(renumbered.get('a')! < renumbered.get('c')! && renumbered.get('c')! < renumbered.get('b')!).toBe(true)
  })
})

describe('naming helpers', () => {
  it('generates unique names case-insensitively', () => {
    expect(uniqueName(['Class1', 'class2'], (n) => `Class${n}`)).toBe('Class3')
    expect(uniqueWithSuffix(['role', 'Role2'], 'role')).toBe('role3')
    expect(uniqueWithSuffix([], 'VALUE')).toBe('VALUE')
    expect(lowerFirst('UserRole')).toBe('userRole')
  })

  it('renames exact and List<> type references only', () => {
    expect(renameTypeReference('Book', 'Book', 'Title')).toBe('Title')
    expect(renameTypeReference('List<Book>', 'Book', 'Title')).toBe('List<Title>')
    expect(renameTypeReference('Bookmark', 'Book', 'Title')).toBe('Bookmark')
  })
})
