import type { DiagramSnapshot } from '@uml/diagram-core'
import { describe, expect, it } from 'vitest'
import type { UmlFlowNode } from './flow-types'
import { mergeNodes, placeBoundary, toFlowEdges, toFlowNodes } from './to-flow'

const snapshot: DiagramSnapshot = {
  id: 'd',
  type: 'usecase',
  name: 'Use Case',
  pos: 'a0',
  nodes: [
    { key: 'sys', pos: 'a0', nodeType: 'system', name: 'Library' },
    { key: 'a1', pos: 'a1', nodeType: 'actor', name: 'Member', kind: 'primary' },
    { key: 'u1', pos: 'a2', nodeType: 'usecase', name: 'Borrow', description: 'Borrows a copy.' },
    { key: 'u2', pos: 'a3', nodeType: 'usecase', name: 'Return', description: 'Returns a copy.' },
  ],
  edges: [
    { key: 'e1', pos: 'a0', type: 'include', from: 'u1', to: 'u2' },
    { key: 'e2', pos: 'a1', type: 'extend', from: 'u2', to: 'u1', condition: 'late' },
    { key: 'e3', pos: 'a2', type: 'association', from: 'a1', to: 'u1' },
    { key: 'dangling', pos: 'a3', type: 'association', from: 'a1', to: 'gone' },
  ],
  constraints: [],
  layout: {
    a1: { x: 0, y: 100 },
    u1: { x: 200, y: 50, w: 160, h: 64 },
    u2: { x: 200, y: 200, w: 180, h: 64 },
  },
}

describe('snapshot → React Flow', () => {
  it('maps nodes with their stored positions and read-only flags', () => {
    const nodes = toFlowNodes(snapshot)
    expect(nodes.map((node) => [node.id, node.type, node.position])).toEqual([
      ['sys', 'system', { x: 0, y: 0 }],
      ['a1', 'actor', { x: 0, y: 100 }],
      ['u1', 'usecase', { x: 200, y: 50 }],
      ['u2', 'usecase', { x: 200, y: 200 }],
    ])
    expect(nodes.every((node) => node.draggable === false && node.connectable === false)).toBe(true)
    expect(nodes[0]).toMatchObject({ selectable: false, zIndex: -1 })
  })

  it('places nodes without layout on a grid', () => {
    const nodes = toFlowNodes({ ...snapshot, layout: {} })
    expect(nodes.map((node) => node.position)).toEqual([
      { x: 0, y: 0 },
      { x: 240, y: 0 },
      { x: 480, y: 0 },
      { x: 720, y: 0 },
    ])
  })

  it('skips dangling edges and bends opposite edges of a pair apart', () => {
    const edges = toFlowEdges(snapshot)
    expect(edges.map((edge) => edge.id)).toEqual(['e1', 'e2', 'e3'])
    const [include, extend, association] = edges
    expect(include?.data?.offset).toBe(-0.5)
    // A reversed edge has a flipped normal: the same sign puts it on the other side of the pair.
    expect(extend?.data).toMatchObject({ offset: -0.5, relation: 'extend', condition: 'late', diagram: 'usecase' })
    expect(association?.data?.offset).toBe(0)
  })

  it('frames the use cases with the system boundary', () => {
    const [boundary] = placeBoundary(toFlowNodes(snapshot), snapshot)
    expect(boundary).toMatchObject({ position: { x: 168, y: 18 }, width: 244, height: 278 })
  })

  it('prefers measured sizes and keeps measurements across updates', () => {
    const measured = toFlowNodes(snapshot).map((node) =>
      node.id === 'u2' ? { ...node, measured: { width: 300, height: 80 }, selected: true } : node,
    ) as UmlFlowNode[]
    const [boundary] = placeBoundary(measured, snapshot)
    expect(boundary).toMatchObject({ width: 364, height: 294 })
    const merged = mergeNodes(measured, toFlowNodes(snapshot))
    expect(merged[3]).toMatchObject({ measured: { width: 300, height: 80 }, selected: true })
    const same = placeBoundary(merged, snapshot)
    expect(placeBoundary(same, snapshot)[0]).toBe(same[0])
  })
})
