import { describe, expect, it } from 'vitest'
import { readDiagramSnapshot, type DiagramSnapshot } from '../../src'
import {
  estimateSize,
  layoutClass,
  layoutDiagram,
  layoutUseCase,
  type LayoutBox,
  type LayoutResult,
} from '../../src/layout'
import { docFromSample, loadSamples } from '../helpers/samples'

const samples = loadSamples().map((sample) => {
  const { doc, usecaseId, classId } = docFromSample(sample)
  return {
    file: sample.file,
    usecase: readDiagramSnapshot(doc, usecaseId),
    class: readDiagramSnapshot(doc, classId),
  }
})

const overlaps = (a: LayoutBox, b: LayoutBox) =>
  a.x < b.x + b.w && b.x < a.x + a.w && a.y < b.y + b.h && b.y < a.y + a.h

function expectSaneBoxes(layout: LayoutResult, keys: readonly string[]) {
  expect(Object.keys(layout).sort()).toEqual([...keys].sort())
  const boxes = Object.entries(layout)
  for (const [, box] of boxes) {
    for (const value of [box.x, box.y, box.w, box.h]) expect(Number.isFinite(value)).toBe(true)
  }
  const collisions = boxes.flatMap(([keyA, a], index) =>
    boxes.slice(index + 1).flatMap(([keyB, b]) => (overlaps(a, b) ? [`${keyA} × ${keyB}`] : [])),
  )
  expect(collisions).toEqual([])
}

const keysOf = (snapshot: DiagramSnapshot, nodeTypes: readonly string[]) =>
  snapshot.nodes.filter((node) => nodeTypes.includes(node.nodeType)).map((node) => node.key)

describe('use case layout', () => {
  for (const sample of samples) {
    it(`${sample.file}: primary actors left of every use case, secondary actors right, no overlap`, async () => {
      const layout = await layoutUseCase(sample.usecase)
      expectSaneBoxes(layout, keysOf(sample.usecase, ['actor', 'usecase']))
      const useCaseX = keysOf(sample.usecase, ['usecase']).map((key) => layout[key]!.x)
      for (const node of sample.usecase.nodes) {
        if (node.nodeType !== 'actor') continue
        if (node.kind === 'primary') expect(layout[node.key]!.x).toBeLessThan(Math.min(...useCaseX))
        else expect(layout[node.key]!.x).toBeGreaterThan(Math.max(...useCaseX))
      }
    })
  }
})

describe('class layout', () => {
  for (const sample of samples) {
    it(`${sample.file}: parents and interfaces above, no overlap`, async () => {
      const layout = await layoutClass(sample.class)
      expectSaneBoxes(layout, keysOf(sample.class, ['classifier']))
      for (const edge of sample.class.edges) {
        if (edge.type !== 'inheritance' && edge.type !== 'realization') continue
        expect(layout[edge.to]!.y, `${edge.type} ${edge.from} → ${edge.to}`).toBeLessThan(layout[edge.from]!.y)
      }
    })
  }

  it('skips dangling edges and uses the given sizes', async () => {
    const snapshot = structuredClone(samples[0]!.class)
    snapshot.edges.push({ key: 'dangling', pos: 'z0', type: 'association', from: snapshot.nodes[0]!.key, to: 'gone' })
    const layout = await layoutDiagram(snapshot, () => ({ w: 50, h: 30 }))
    expect(Object.values(layout).every((box) => box.w === 50 && box.h === 30)).toBe(true)
    expect(Object.keys(await layoutDiagram(samples[0]!.usecase))).toHaveLength(
      keysOf(samples[0]!.usecase, ['actor', 'usecase']).length,
    )
  })
})

describe('size estimation', () => {
  it('grows with content and stays within bounds', () => {
    const node = samples
      .flatMap((s) => s.class.nodes)
      .find((n) => n.nodeType === 'classifier' && n.attributes.length > 5)!
    const size = estimateSize(node)
    expect(size.w).toBeGreaterThanOrEqual(160)
    expect(size.w).toBeLessThanOrEqual(420)
    expect(size.h).toBeGreaterThan(5 * 18)
    expect(estimateSize({ key: 'a', pos: 'a0', nodeType: 'actor', name: 'A', kind: 'primary' })).toEqual({
      w: 80,
      h: 110,
    })
    expect(estimateSize({ key: 'u', pos: 'a0', nodeType: 'usecase', name: 'x'.repeat(80), description: 'd' }).w).toBe(
      260,
    )
    expect(estimateSize({ key: 's', pos: 'a0', nodeType: 'system', name: 'System' })).toEqual({ w: 160, h: 60 })
    const enumSize = estimateSize({
      key: 'e',
      pos: 'a0',
      nodeType: 'classifier',
      name: 'Status',
      kind: 'enum',
      isAbstract: false,
      attributes: [],
      methods: [],
      literals: ['OPEN', 'CLOSED'],
    })
    expect(enumSize).toEqual({ w: 160, h: 4 * 18 + 2 * 12 + 8 })
  })
})
