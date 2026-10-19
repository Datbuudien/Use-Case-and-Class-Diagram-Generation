import { describe, expect, it } from 'vitest'
import * as Y from 'yjs'
import {
  applyIr,
  createDiagram,
  DiagramError,
  exportDiagram,
  lintDiagram,
  readDiagramSnapshot,
  writeLayout,
  type ClassDiagram,
  type DiagramType,
  type UseCaseDiagram,
} from '../../src'
import { docFromSample, loadSamples, normalizeIds } from '../helpers/samples'

const samples = loadSamples()
const TYPES: DiagramType[] = ['usecase', 'class']

describe('Yjs ⇄ IR round-trip on every distilled sample', () => {
  it('finds the 11 samples', () => {
    expect(samples).toHaveLength(11)
  })

  for (const sample of samples) {
    for (const type of TYPES) {
      it(`${sample.file} ${type}: export equals the source (ids normalised), key order included`, () => {
        const { doc, usecaseId, classId } = docFromSample(sample)
        const exported = exportDiagram(doc, type === 'usecase' ? usecaseId : classId)
        const expected = normalizeIds(type, sample[type])
        expect(exported.type).toBe(type)
        expect(JSON.stringify(exported.ir)).toBe(JSON.stringify(expected))
        expect(lintDiagram(type, exported.ir)).toEqual([])
      })
    }
  }

  it('the id mapping points at the stored elements', () => {
    const { doc, classId } = docFromSample(samples[0]!)
    const { ir, idToKey } = exportDiagram(doc, classId)
    const snapshot = readDiagramSnapshot(doc, classId)
    const c = ir as ClassDiagram
    expect(snapshot.nodes.map((node) => node.key)).toEqual(c.classes.map((k) => idToKey[k.id]))
    expect(snapshot.edges.map((edge) => edge.key)).toEqual(c.relations.map((r) => idToKey[r.id]))
    expect(snapshot.constraints.map((k) => k.key)).toEqual(c.constraints.map((k) => idToKey[k.id]))
  })
})

describe('applyIr', () => {
  const sample = samples.find((s) => s.file === 'sample_007.json')!

  it('re-applying with idToKey keeps every key and the layout, and reports no change', () => {
    const { doc, classId } = docFromSample(sample)
    const first = exportDiagram(doc, classId)
    const [firstKey] = Object.values(first.idToKey)
    writeLayout(doc, classId, { [firstKey!]: { x: 10, y: 20, w: 100, h: 50 } })
    const result = applyIr(doc, classId, first.ir, { mode: 'replace', idToKey: first.idToKey })
    expect(result).toMatchObject({ createdKeys: [], updatedKeys: [], deletedKeys: [] })
    expect(result.idToKey).toEqual(first.idToKey)
    expect(exportDiagram(doc, classId)).toEqual(first)
    expect(readDiagramSnapshot(doc, classId).layout[firstKey!]).toEqual({ x: 10, y: 20, w: 100, h: 50 })
  })

  it('updates matched elements in place, creates new ones and deletes the rest in replace mode', () => {
    const { doc, classId } = docFromSample(sample)
    const { ir, idToKey } = exportDiagram(doc, classId)
    const c = structuredClone(ir) as ClassDiagram
    c.classes[0]!.name = 'Member'
    c.classes[0]!.attributes = c.classes[0]!.attributes.filter((a) => a.name !== 'email')
    const removedRelation = c.relations.pop()!
    c.constraints = []
    c.classes.push({ id: 'c99', name: 'AuditLog', kind: 'class', isAbstract: false, attributes: [], methods: [] })

    const before = readDiagramSnapshot(doc, classId)
    const keptAttributeKeys = before.nodes[0]!.nodeType === 'classifier' ? before.nodes[0]!.attributes : []
    const result = applyIr(doc, classId, c, { mode: 'replace', idToKey })
    expect(result.updatedKeys).toEqual([idToKey.c1])
    expect(result.createdKeys).toHaveLength(1)
    expect(result.deletedKeys).toEqual(
      expect.arrayContaining([idToKey[removedRelation.id], ...ir.constraints.map((k) => idToKey[k.id])]),
    )

    const after = readDiagramSnapshot(doc, classId)
    const first = after.nodes[0]!
    expect(first.key).toBe(idToKey.c1)
    expect(first.nodeType === 'classifier' && first.attributes.map((a) => a.key)).toEqual(
      keptAttributeKeys.filter((a) => a.name !== 'email').map((a) => a.key),
    )
    expect(JSON.stringify(exportDiagram(doc, classId).ir)).toBe(JSON.stringify(normalizeIds('class', c)))
  })

  it('merge mode keeps elements the export behind idToKey did not contain', () => {
    const { doc, usecaseId } = docFromSample(sample)
    const { idToKey } = exportDiagram(doc, usecaseId)
    const partial: UseCaseDiagram = {
      schemaVersion: '1.2',
      system: { name: 'Renamed platform' },
      actors: [{ id: 'a1', name: 'Guest', kind: 'primary' }],
      useCases: [],
      relations: [],
      constraints: [],
    }
    const result = applyIr(doc, usecaseId, partial, { mode: 'merge', idToKey: { a1: idToKey.a1! } })
    expect(result.deletedKeys).toEqual([])
    const exported = exportDiagram(doc, usecaseId).ir as UseCaseDiagram
    expect(exported.system.name).toBe('Renamed platform')
    expect(exported.actors).toHaveLength(sample.usecase.actors.length)
    expect(exported.actors[0]!.name).toBe('Guest')
    expect(exported.useCases).toHaveLength(sample.usecase.useCases.length)
  })

  it('follows a new IR order while keeping keys', () => {
    const { doc, classId } = docFromSample(sample)
    const { ir, idToKey } = exportDiagram(doc, classId)
    const reversed = { ...(ir as ClassDiagram), classes: [...(ir as ClassDiagram).classes].reverse() }
    const result = applyIr(doc, classId, reversed, { mode: 'replace', idToKey })
    // Only the order moved: nothing is reported as updated, nothing is highlighted.
    expect(result.updatedKeys).toEqual([])
    expect(result.highlight).toEqual({ nodeKeys: [], edgeKeys: [], constraintKeys: [] })
    const again = exportDiagram(doc, classId)
    expect((again.ir as ClassDiagram).classes.map((k) => k.name)).toEqual(reversed.classes.map((k) => k.name))
    expect(new Set(Object.values(again.idToKey))).toEqual(new Set(Object.values(idToKey)))
  })

  it('rejects invalid IR without writing anything', () => {
    const { doc, classId, usecaseId } = docFromSample(sample)
    const state = Y.encodeStateAsUpdate(doc)
    const dangling = structuredClone(sample.class)
    dangling.relations[0]!.to = 'c404'
    expect(() => applyIr(doc, classId, dangling, { mode: 'replace' })).toThrowError(DiagramError)
    try {
      applyIr(doc, classId, { schemaVersion: '1.2', classes: 'nope' }, { mode: 'replace' })
    } catch (error) {
      expect(error).toBeInstanceOf(DiagramError)
      expect((error as DiagramError).code).toBe('invalid-ir')
      expect((error as DiagramError).errors[0]?.code).toBe('schema')
    }
    expect(() => applyIr(doc, usecaseId, sample.class, { mode: 'replace' })).toThrowError(/IR rejected/)
    expect(Y.encodeStateAsUpdate(doc)).toEqual(state)
  })

  it('canonicalises nulls, false flags and reversed use-case associations on export', () => {
    const doc = new Y.Doc()
    const id = createDiagram(doc, { type: 'usecase', name: 'Shop' })
    applyIr(
      doc,
      id,
      {
        schemaVersion: '1.2',
        system: { name: 'Shop' },
        actors: [{ id: 'a1', name: 'Buyer', kind: 'primary' }],
        useCases: [{ id: 'uc1', name: 'Pay', description: 'Pays an order.' }],
        relations: [{ id: 'r1', type: 'association', from: 'uc1', to: 'a1', condition: null }],
        constraints: [],
      },
      { mode: 'replace' },
    )
    const { ir } = exportDiagram(doc, id)
    expect((ir as UseCaseDiagram).relations).toEqual([{ id: 'r1', type: 'association', from: 'a1', to: 'uc1' }])
  })
})
