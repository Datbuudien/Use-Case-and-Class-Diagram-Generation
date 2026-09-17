import type { DiagramSnapshot } from '@uml/diagram-core'
import { describe, expect, it } from 'vitest'
import type { UmlFlowNode } from './flow-types'
import { mergeEdges, mergeNodes, placeBoundary, toFlowEdges, toFlowNodes } from './to-flow'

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
  it('maps nodes with their stored positions; only editors may drag and connect', () => {
    const readOnly = toFlowNodes(snapshot)
    expect(readOnly.map((node) => [node.id, node.type, node.position])).toEqual([
      ['sys', 'system', { x: 0, y: 0 }],
      ['a1', 'actor', { x: 0, y: 100 }],
      ['u1', 'usecase', { x: 200, y: 50 }],
      ['u2', 'usecase', { x: 200, y: 200 }],
    ])
    expect(readOnly.every((node) => node.draggable === false && node.connectable === false)).toBe(true)

    const editable = toFlowNodes(snapshot, true)
    expect(editable.slice(1).every((node) => node.draggable && node.connectable)).toBe(true)
    // The boundary follows the use cases: selectable to rename it, never dragged, clicks pass through its frame.
    expect(editable[0]).toMatchObject({
      draggable: false,
      connectable: false,
      zIndex: -1,
      style: { pointerEvents: 'none' },
    })
    expect(editable[0]?.selectable).toBeUndefined()
  })

  it('keeps the local position of a node being dragged when the document changes', () => {
    const dragging = toFlowNodes(snapshot, true).map((node) =>
      node.id === 'a1' ? { ...node, position: { x: 999, y: 999 }, dragging: true } : node,
    ) as UmlFlowNode[]
    const merged = mergeNodes(dragging, toFlowNodes(snapshot, true))
    expect(merged[1]).toMatchObject({ position: { x: 999, y: 999 }, dragging: true })
    expect(merged[2]?.position).toEqual({ x: 200, y: 50 })
    const edges = toFlowEdges(snapshot).map((edge) => (edge.id === 'e2' ? { ...edge, selected: true } : edge))
    expect(
      mergeEdges(edges, toFlowEdges(snapshot))
        .filter((edge) => edge.selected)
        .map((edge) => edge.id),
    ).toEqual(['e2'])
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
