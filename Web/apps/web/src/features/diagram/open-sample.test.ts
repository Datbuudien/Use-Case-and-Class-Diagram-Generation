import { createUndoManager, exportDiagram, lintDiagram, listDiagrams, readDiagramSnapshot } from '@uml/diagram-core'
import { describe, expect, it } from 'vitest'
import * as Y from 'yjs'
import { openSample, SampleFileError } from './open-sample'
import { ensureDefaultDiagrams } from './seed'

const sample = {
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

function seededDoc() {
  const doc = new Y.Doc()
  ensureDefaultDiagrams(doc)
  return { doc, undo: createUndoManager(doc) }
}

describe('openSample', () => {
  it('replaces the tabs with the two diagrams, fully laid out and lint-clean', async () => {
    const { doc } = seededDoc()
    const { usecaseId, classId } = await openSample(doc, JSON.stringify(sample))
    expect(listDiagrams(doc).map((d) => [d.id, d.type])).toEqual([
      [usecaseId, 'usecase'],
      [classId, 'class'],
    ])
    for (const id of [usecaseId, classId]) {
      const snapshot = readDiagramSnapshot(doc, id)
      const laidOut = snapshot.nodes.filter((node) => node.nodeType !== 'system')
      expect(laidOut.every((node) => snapshot.layout[node.key] !== undefined)).toBe(true)
      const { type, ir } = exportDiagram(doc, id)
      expect(lintDiagram(type, ir)).toEqual([])
    }
    expect(exportDiagram(doc, usecaseId).ir).toMatchObject({ system: { name: 'Library' } })
  })

  it('is a single undo step', async () => {
    const { doc, undo } = seededDoc()
    const before = listDiagrams(doc)
    await openSample(doc, JSON.stringify(sample))
    expect(undo.undoStack).toHaveLength(1)
    undo.undo()
    expect(listDiagrams(doc)).toEqual(before)
    undo.redo()
    expect(listDiagrams(doc).map((d) => d.type)).toEqual(['usecase', 'class'])
    expect(readDiagramSnapshot(doc, listDiagrams(doc)[1]!.id).nodes).toHaveLength(3)
  })

  it('rejects invalid files without touching the document', async () => {
    const { doc } = seededDoc()
    const state = Y.encodeStateAsUpdate(doc)
    await expect(openSample(doc, '{ not json')).rejects.toThrowError(SampleFileError)
    await expect(openSample(doc, JSON.stringify({ usecase: sample.usecase }))).rejects.toThrowError(/usecase.*class/)
    const dangling = structuredClone(sample)
    dangling.class.relations[0]!.to = 'c404'
    await expect(openSample(doc, JSON.stringify(dangling))).rejects.toThrowError(/Class.*missing-endpoint/)
    expect(Y.encodeStateAsUpdate(doc)).toEqual(state)
  })
})
