import { describe, expect, it } from 'vitest'
import {
  addActor,
  addAttribute,
  addClassifier,
  addUseCase,
  applyIr,
  boundaryFrame,
  changeRelationType,
  connect,
  createDiagram,
  createUndoManager,
  deleteElements,
  deleteMember,
  dependencyKey,
  exportDiagram,
  normalizeAnchor,
  readDiagramSnapshot,
  replaceAnchors,
  reverseEdge,
  setBoundaryFrame,
  setEdgeAnchors,
  unpinEdge,
  writeAutoLayout,
  writeLayout,
  type ClassDiagram,
} from '../../src'
import { emptyDoc, linkedDocs } from '../helpers/docs'
import { docFromSample, loadSamples } from '../helpers/samples'

const anchorsOf = (doc: Parameters<typeof readDiagramSnapshot>[0], id: string) => readDiagramSnapshot(doc, id).anchors

function classPair() {
  const { doc, id } = emptyDoc('class')
  const book = addClassifier(doc, id, { name: 'Book' })
  const shelf = addClassifier(doc, id, { name: 'Shelf' })
  return { doc, id, book, shelf }
}

describe('edge anchors', () => {
  it('pins at creation, per end, and an unpinned edge has no anchors', () => {
    const { doc, id, book, shelf } = classPair()
    const pinned = connect(doc, id, book, shelf, { type: 'association', fromAnchor: 0.375, toAnchor: 0.125 })
    const floating = connect(doc, id, shelf, book, { type: 'dependency' })
    expect(anchorsOf(doc, id)).toEqual({ [pinned]: { from: 0.375, to: 0.125 } })
    expect(anchorsOf(doc, id)[floating]).toBeUndefined()
  })

  it('follows the nodes when the rule stores the other direction', () => {
    const { doc, id } = emptyDoc('usecase')
    const actor = addActor(doc, id)
    const useCase = addUseCase(doc, id)
    // Drawn from the use case to the actor; an association is always stored actor → use case.
    const edge = connect(doc, id, useCase, actor, { type: 'association', fromAnchor: 0.9, toAnchor: 0.4 })
    const stored = readDiagramSnapshot(doc, id).edges.find((candidate) => candidate.key === edge)!
    expect(stored.from).toBe(actor)
    expect(anchorsOf(doc, id)[edge]).toEqual({ from: 0.4, to: 0.9 })
  })

  it('keeps each anchor on its node when the edge is reversed', () => {
    const { doc, id, book, shelf } = classPair()
    const edge = connect(doc, id, book, shelf, { type: 'inheritance', fromAnchor: 0.1, toAnchor: 0.6 })
    reverseEdge(doc, id, edge)
    expect(anchorsOf(doc, id)[edge]).toEqual({ from: 0.6, to: 0.1 })
  })

  it('changes one end, unpins one end, and unpins both', () => {
    const { doc, id, book, shelf } = classPair()
    const edge = connect(doc, id, book, shelf, { type: 'inheritance' })
    setEdgeAnchors(doc, id, edge, { to: 1.25 })
    expect(anchorsOf(doc, id)[edge]).toEqual({ to: 0.25 })
    setEdgeAnchors(doc, id, edge, { from: -0.25 })
    expect(anchorsOf(doc, id)[edge]).toEqual({ from: 0.75, to: 0.25 })
    setEdgeAnchors(doc, id, edge, { to: null })
    expect(anchorsOf(doc, id)[edge]).toEqual({ from: 0.75 })
    unpinEdge(doc, id, edge)
    expect(anchorsOf(doc, id)).toEqual({})
    // A floating edge leaves nothing behind in the layout map.
    expect(readDiagramSnapshot(doc, id).layout[edge]).toBeUndefined()
  })

  it('normalises into [0, 1) and refuses what is not a number or not an edge', () => {
    expect(normalizeAnchor(1)).toBe(0)
    expect(normalizeAnchor(0.99999)).toBe(0)
    expect(normalizeAnchor(-0.1)).toBeCloseTo(0.9)
    const { doc, id, book } = classPair()
    expect(() => setEdgeAnchors(doc, id, 'ghost', { from: 0.5 })).toThrow('edge ghost not found')
    const edge = connect(doc, id, book, addClassifier(doc, id), { type: 'inheritance' })
    expect(() => setEdgeAnchors(doc, id, edge, { from: Number.NaN })).toThrow(RangeError)
  })

  it('one pin is one undo step, creation with anchors included', () => {
    const { doc, id, book, shelf } = classPair()
    const undo = createUndoManager(doc)
    const edge = connect(doc, id, book, shelf, { type: 'inheritance', fromAnchor: 0.2 })
    setEdgeAnchors(doc, id, edge, { from: 0.4 })
    undo.undo()
    expect(anchorsOf(doc, id)[edge]).toEqual({ from: 0.2 })
    undo.undo()
    expect(readDiagramSnapshot(doc, id).edges).toEqual([])
    expect(readDiagramSnapshot(doc, id).layout[edge]).toBeUndefined()
  })

  it('goes away with the edge, and with a node of the edge', () => {
    const { doc, id, book, shelf } = classPair()
    const first = connect(doc, id, book, shelf, { type: 'inheritance', fromAnchor: 0.2 })
    deleteElements(doc, id, [first])
    expect(readDiagramSnapshot(doc, id).layout[first]).toBeUndefined()
    const second = connect(doc, id, book, shelf, { type: 'association', toAnchor: 0.2 })
    deleteElements(doc, id, [shelf])
    expect(readDiagramSnapshot(doc, id).layout[second]).toBeUndefined()
  })

  it('a derived enum dependency takes its anchors with it when the attribute goes', () => {
    const { doc, id, book } = classPair()
    const status = addClassifier(doc, id, { kind: 'enum', name: 'Status' })
    const attribute = addAttribute(doc, id, book, { name: 'status', type: 'Status' })
    const derived = dependencyKey(book, status)
    setEdgeAnchors(doc, id, derived, { from: 0.3 })
    deleteMember(doc, id, book, 'attributes', attribute)
    expect(readDiagramSnapshot(doc, id).edges).toEqual([])
    expect(readDiagramSnapshot(doc, id).layout[derived]).toBeUndefined()
  })

  it('is not read once its node is no longer an end of the edge (AI edit moved the relation)', () => {
    const { doc, id, book, shelf } = classPair()
    const author = addClassifier(doc, id, { name: 'Author' })
    const edge = connect(doc, id, book, shelf, { type: 'association', fromAnchor: 0.3, toAnchor: 0.7 })
    const { ir, idToKey } = exportDiagram(doc, id)
    const moved = structuredClone(ir) as ClassDiagram
    const authorId = Object.entries(idToKey).find(([, key]) => key === author)![0]
    moved.relations[0]!.to = authorId
    applyIr(doc, id, moved, { mode: 'merge', idToKey })
    expect(anchorsOf(doc, id)[edge]).toEqual({ from: 0.3 })
  })

  it('reaches the other client, and concurrent pins of both ends converge', () => {
    const { a, b, disconnect, reconnect } = linkedDocs()
    const id = createDiagram(a, { type: 'class', name: 'Model' })
    const book = addClassifier(a, id, { name: 'Book' })
    const shelf = addClassifier(a, id, { name: 'Shelf' })
    const edge = connect(a, id, book, shelf, { type: 'inheritance' })
    setEdgeAnchors(a, id, edge, { from: 0.1 })
    expect(anchorsOf(b, id)[edge]).toEqual({ from: 0.1 })

    disconnect()
    setEdgeAnchors(a, id, edge, { from: 0.2 })
    setEdgeAnchors(b, id, edge, { to: 0.8 })
    reconnect()
    expect(anchorsOf(a, id)).toEqual(anchorsOf(b, id))
    expect(anchorsOf(a, id)[edge]).toEqual({ from: 0.2, to: 0.8 })

    unpinEdge(b, id, edge)
    expect(anchorsOf(a, id)).toEqual({})
  })

  it('replaceAnchors sets exactly what it is given (snapshot restore)', () => {
    const { doc, id, book, shelf } = classPair()
    const one = connect(doc, id, book, shelf, { type: 'inheritance', fromAnchor: 0.1 })
    const two = connect(doc, id, shelf, book, { type: 'association', toAnchor: 0.2 })
    replaceAnchors(doc, id, { [two]: { from: 0.5 }, ghost: { from: 0.1 } })
    expect(anchorsOf(doc, id)).toEqual({ [two]: { from: 0.5 } })
    expect(one).toBeTruthy()
  })
})

describe('auto layout and anchors', () => {
  it('unpins the relations of the nodes it moved and keeps the others, in one undo step', () => {
    const { doc, id, book, shelf } = classPair()
    const author = addClassifier(doc, id, { name: 'Author' })
    const shelfNote = addClassifier(doc, id, { name: 'Note' })
    writeLayout(doc, id, { [book]: { x: 0, y: 0 }, [shelf]: { x: 300, y: 0 } })
    const still = connect(doc, id, book, shelf, { type: 'association', fromAnchor: 0.3 })
    const touched = connect(doc, id, author, book, { type: 'association', fromAnchor: 0.3 })
    const undo = createUndoManager(doc)

    writeAutoLayout(doc, id, {
      [book]: { x: 0.4, y: 0 },
      [shelf]: { x: 300, y: 0 },
      [author]: { x: 0, y: 200 },
      [shelfNote]: { x: 300, y: 200 },
    })
    expect(Object.keys(anchorsOf(doc, id))).toEqual([still])
    expect(readDiagramSnapshot(doc, id).layout[author]).toEqual({ x: 0, y: 200 })

    undo.undo()
    expect(Object.keys(anchorsOf(doc, id)).sort()).toEqual([still, touched].sort())
    expect(readDiagramSnapshot(doc, id).layout[author]).toBeUndefined()
  })
})

describe('boundary frame', () => {
  it('fits the use cases until a size is given, and fits again when it is cleared', () => {
    const { doc, id } = emptyDoc('usecase')
    expect(boundaryFrame(readDiagramSnapshot(doc, id))).toBeUndefined()
    setBoundaryFrame(doc, id, { x: 10.4, y: 20, w: 400, h: 300 })
    expect(boundaryFrame(readDiagramSnapshot(doc, id))).toEqual({ x: 10, y: 20, w: 400, h: 300 })
    setBoundaryFrame(doc, id, { x: 0, y: 0, w: 5, h: 5 })
    expect(boundaryFrame(readDiagramSnapshot(doc, id))).toEqual({ x: 0, y: 0, w: 120, h: 80 })
    setBoundaryFrame(doc, id, null)
    expect(boundaryFrame(readDiagramSnapshot(doc, id))).toBeUndefined()
  })

  it('exists only in use case diagrams and needs finite numbers', () => {
    const { doc, id } = emptyDoc('class')
    expect(() => setBoundaryFrame(doc, id, null)).toThrow('not usecase')
    const usecase = emptyDoc('usecase')
    expect(() => setBoundaryFrame(usecase.doc, usecase.id, { x: 0, y: 0, w: Infinity, h: 1 })).toThrow(RangeError)
  })

  it('reaches the other client and one resize is one undo step', () => {
    const { a, b } = linkedDocs()
    const id = createDiagram(a, { type: 'usecase', name: 'Library' })
    const undo = createUndoManager(b)
    setBoundaryFrame(b, id, { x: 0, y: 0, w: 500, h: 400 })
    setBoundaryFrame(b, id, { x: -20, y: 0, w: 520, h: 400 })
    expect(boundaryFrame(readDiagramSnapshot(a, id))).toEqual({ x: -20, y: 0, w: 520, h: 400 })
    undo.undo()
    expect(boundaryFrame(readDiagramSnapshot(a, id))).toEqual({ x: 0, y: 0, w: 500, h: 400 })
  })
})

describe('anchors and frame stay out of the IR', () => {
  const sample = loadSamples().find((s) => s.file === 'sample_007.json')!

  it('export is byte-identical with anchors and a custom frame, and re-applying keeps them', () => {
    const { doc, usecaseId, classId } = docFromSample(sample)
    const before = { usecase: exportDiagram(doc, usecaseId), class: exportDiagram(doc, classId) }
    for (const diagramId of [usecaseId, classId]) {
      for (const [index, edge] of readDiagramSnapshot(doc, diagramId).edges.entries()) {
        setEdgeAnchors(doc, diagramId, edge.key, { from: index / 10, to: 0.5 })
      }
    }
    setBoundaryFrame(doc, usecaseId, { x: -50, y: -50, w: 900, h: 700 })

    expect(JSON.stringify(exportDiagram(doc, usecaseId))).toBe(JSON.stringify(before.usecase))
    expect(JSON.stringify(exportDiagram(doc, classId))).toBe(JSON.stringify(before.class))

    const anchors = anchorsOf(doc, classId)
    const result = applyIr(doc, classId, before.class.ir, { mode: 'replace', idToKey: before.class.idToKey })
    expect(result).toMatchObject({ createdKeys: [], updatedKeys: [], deletedKeys: [] })
    expect(anchorsOf(doc, classId)).toEqual(anchors)
    expect(boundaryFrame(readDiagramSnapshot(doc, usecaseId))).toEqual({ x: -50, y: -50, w: 900, h: 700 })
  })

  it('a relation the IR drops loses its anchors', () => {
    const { doc, classId } = docFromSample(sample)
    const { ir, idToKey } = exportDiagram(doc, classId)
    const dropped = (ir as ClassDiagram).relations.at(-1)!
    setEdgeAnchors(doc, classId, idToKey[dropped.id]!, { from: 0.5 })
    const next = structuredClone(ir) as ClassDiagram
    next.relations.pop()
    applyIr(doc, classId, next, { mode: 'replace', idToKey })
    expect(readDiagramSnapshot(doc, classId).layout[idToKey[dropped.id]!]).toBeUndefined()
  })

  it('changing a relation type keeps its anchors', () => {
    const { doc, id, book, shelf } = classPair()
    const edge = connect(doc, id, book, shelf, { type: 'association', fromAnchor: 0.3 })
    changeRelationType(doc, id, edge, 'aggregation')
    expect(anchorsOf(doc, id)[edge]).toEqual({ from: 0.3 })
  })
})
