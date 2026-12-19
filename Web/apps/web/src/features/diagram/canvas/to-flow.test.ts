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
  anchors: {},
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
    expect(boundary).toMatchObject({ position: { x: 168, y: -10 }, width: 244, height: 306 })
  })

  it('prefers measured sizes and keeps measurements across updates', () => {
    const measured = toFlowNodes(snapshot).map((node) =>
      node.id === 'u2' ? { ...node, measured: { width: 300, height: 80 }, selected: true } : node,
    ) as UmlFlowNode[]
    const [boundary] = placeBoundary(measured, snapshot)
    expect(boundary).toMatchObject({ width: 364, height: 322 })
    const merged = mergeNodes(measured, toFlowNodes(snapshot))
    expect(merged[3]).toMatchObject({ measured: { width: 300, height: 80 }, selected: true })
    const same = placeBoundary(merged, snapshot)
    expect(placeBoundary(same, snapshot)[0]).toBe(same[0])
  })

  it('passes the anchors of pinned edges to the edge data', () => {
    const edges = toFlowEdges({ ...snapshot, anchors: { e1: { from: 0.375 }, e3: { from: 0.1, to: 0.6 } } })
    expect(edges[0]?.data).toMatchObject({ fromAnchor: 0.375 })
    expect(edges[0]?.data).not.toHaveProperty('toAnchor')
    expect(edges[1]?.data).not.toHaveProperty('fromAnchor')
    expect(edges[2]?.data).toMatchObject({ fromAnchor: 0.1, toAnchor: 0.6 })
  })
})

describe('custom boundary frame', () => {
  const custom: DiagramSnapshot = { ...snapshot, layout: { ...snapshot.layout, sys: { x: 150, y: 0, w: 300, h: 200 } } }
  const outsideFlags = (nodes: readonly UmlFlowNode[]) =>
    nodes.flatMap((node) => (node.type === 'usecase' ? [[node.id, node.data.outsideFrame ?? false]] : []))

  it('sits on the stored frame, never on the use cases, and flags those not inside it', () => {
    const placed = placeBoundary(toFlowNodes(custom), custom)
    expect(placed[0]).toMatchObject({ position: { x: 150, y: 0 }, width: 300, height: 200 })
    expect(placed[0]?.data).toMatchObject({ custom: true, outside: 1 })
    // u1 (200,50 160×64) is inside; u2 (200,200) hangs below the frame.
    expect(outsideFlags(placed)).toEqual([
      ['u1', false],
      ['u2', true],
    ])
  })

  it('flags a use case dragged under the title of the frame', () => {
    const underTitle = { ...custom, layout: { ...custom.layout, u1: { x: 200, y: 10, w: 160, h: 64 } } }
    const placed = placeBoundary(toFlowNodes(underTitle), underTitle)
    expect(outsideFlags(placed)).toContainEqual(['u1', true])
  })

  it('flags nothing while the frame fits the use cases', () => {
    const placed = placeBoundary(toFlowNodes(snapshot), snapshot)
    expect(placed[0]?.data).toMatchObject({ custom: false, outside: 0 })
    expect(outsideFlags(placed)).toEqual([
      ['u1', false],
      ['u2', false],
    ])
  })

  it('follows the local box while it is being resized, then the document', () => {
    const resizing = toFlowNodes(snapshot, true).map((node) =>
      node.id === 'sys' ? { ...node, position: { x: 0, y: 0 }, width: 900, height: 900, resizing: true } : node,
    ) as UmlFlowNode[]
    const live = placeBoundary(resizing, snapshot)
    expect(live[0]).toMatchObject({ position: { x: 0, y: 0 }, width: 900, height: 900 })
    // A resize is a custom frame already: what falls outside it is flagged at once.
    expect(live[0]?.data).toMatchObject({ custom: true, outside: 0 })
    // A document update in the middle of the resize does not make the frame jump back.
    expect(mergeNodes(resizing, toFlowNodes(custom, true))[0]).toMatchObject({
      resizing: true,
      position: { x: 0, y: 0 },
    })

    const ended = live.map((node) => ({ ...node, resizing: false })) as UmlFlowNode[]
    const done = placeBoundary(mergeNodes(ended, toFlowNodes(custom, true)), custom)
    expect(done[0]).toMatchObject({ position: { x: 150, y: 0 }, width: 300, height: 200 })
  })

  it('keeps node identity when nothing changed', () => {
    const once = placeBoundary(toFlowNodes(custom), custom)
    placeBoundary(once, custom).forEach((node, index) => expect(node).toBe(once[index]))
  })
})
