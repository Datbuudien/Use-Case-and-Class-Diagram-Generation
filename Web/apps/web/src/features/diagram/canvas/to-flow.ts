// Document snapshot → React Flow elements. Keys of the document are the ids of nodes and edges.
import type { DiagramSnapshot, NodeSnapshot } from '@uml/diagram-core'
import { boundaryBox, parallelOffset, type Box } from './geometry'
import type { UmlFlowEdge, UmlFlowNode } from './flow-types'

/** Where nodes without stored layout are placed until a layout is written. */
const GRID = { columns: 6, width: 240, height: 200 }
/** Size used for a use case that has neither been measured nor laid out. */
const USE_CASE_FALLBACK = { w: 160, h: 64 }
const EMPTY_BOUNDARY: Box = { x: 0, y: 0, w: 320, h: 220 }

function toFlowNode(node: NodeSnapshot, index: number, snapshot: DiagramSnapshot, canEdit: boolean): UmlFlowNode {
  const stored = snapshot.layout[node.key]
  const position = stored
    ? { x: stored.x, y: stored.y }
    : { x: (index % GRID.columns) * GRID.width, y: Math.floor(index / GRID.columns) * GRID.height }
  const base = { id: node.key, position, draggable: canEdit, connectable: canEdit }
  switch (node.nodeType) {
    case 'actor':
      return { ...base, type: 'actor', data: { name: node.name, kind: node.kind } }
    case 'usecase':
      return { ...base, type: 'usecase', data: { name: node.name, description: node.description } }
    case 'system':
      // Follows the use cases: selectable (to rename it) but never dragged or connected.
      return {
        ...base,
        type: 'system',
        data: { name: node.name },
        draggable: false,
        connectable: false,
        zIndex: -1,
        // Only the title catches the pointer (see SystemBoundaryNode); the frame lets clicks through.
        style: { pointerEvents: 'none' },
      }
    case 'classifier':
      return { ...base, type: 'classifier', data: { classifier: node } }
  }
}

export const toFlowNodes = (snapshot: DiagramSnapshot, canEdit = false): UmlFlowNode[] =>
  snapshot.nodes.map((node, index) => toFlowNode(node, index, snapshot, canEdit))

/** Edges whose two nodes exist; parallel edges of a node pair get distinct signed offsets. */
export function toFlowEdges(snapshot: DiagramSnapshot): UmlFlowEdge[] {
  const keys = new Set(snapshot.nodes.map((node) => node.key))
  const drawable = snapshot.edges.filter((edge) => keys.has(edge.from) && keys.has(edge.to))
  const pairOf = (from: string, to: string) => (from < to ? `${from}\n${to}` : `${to}\n${from}`)
  const groups = new Map<string, string[]>()
  for (const edge of drawable) {
    const pair = pairOf(edge.from, edge.to)
    groups.set(pair, [...(groups.get(pair) ?? []), edge.key])
  }
  return drawable.map((edge) => {
    const group = groups.get(pairOf(edge.from, edge.to)) ?? [edge.key]
    // Offsets are measured along the pair's canonical direction, so reversed edges bend to their own side.
    const canonical = edge.from < edge.to ? 1 : -1
    return {
      id: edge.key,
      source: edge.from,
      target: edge.to,
      type: 'uml',
      selectable: true,
      data: {
        diagram: snapshot.type,
        relation: edge.type,
        label: edge.label,
        condition: edge.condition,
        fromMultiplicity: edge.fromMultiplicity,
        toMultiplicity: edge.toMultiplicity,
        offset: canonical * parallelOffset(group.indexOf(edge.key), group.length),
      },
    }
  })
}

const boxOf = (node: UmlFlowNode, fallback: { w: number; h: number }): Box => ({
  x: node.position.x,
  y: node.position.y,
  w: node.measured?.width ?? fallback.w,
  h: node.measured?.height ?? fallback.h,
})

/**
 * Places the system boundary around the use cases (measured sizes when known, otherwise the stored layout size).
 * The boundary is an ordinary node behind the others — never a parent — so use cases keep absolute coordinates.
 */
export function placeBoundary(nodes: readonly UmlFlowNode[], snapshot: DiagramSnapshot): UmlFlowNode[] {
  const useCaseBoxes = nodes
    .filter((node) => node.type === 'usecase')
    .map((node) => {
      const stored = snapshot.layout[node.id]
      return boxOf(node, { w: stored?.w ?? USE_CASE_FALLBACK.w, h: stored?.h ?? USE_CASE_FALLBACK.h })
    })
  const box = boundaryBox(useCaseBoxes, EMPTY_BOUNDARY)
  return nodes.map((node) => {
    if (node.type !== 'system') return node
    const unchanged =
      node.position.x === box.x && node.position.y === box.y && node.width === box.w && node.height === box.h
    return unchanged ? node : { ...node, position: { x: box.x, y: box.y }, width: box.w, height: box.h }
  })
}

/**
 * Keeps what React Flow measured and selected when the document produces fresh nodes. A node being dragged keeps
 * its local position: the document only receives it on drag stop, and a remote update must not make it jump.
 */
export function mergeNodes(previous: readonly UmlFlowNode[], next: readonly UmlFlowNode[]): UmlFlowNode[] {
  const byId = new Map(previous.map((node) => [node.id, node]))
  return next.map((node) => {
    const old = byId.get(node.id)
    if (!old) return node
    return {
      ...node,
      position: old.dragging ? old.position : node.position,
      dragging: old.dragging,
      measured: old.measured,
      selected: old.selected,
      width: old.width,
      height: old.height,
    } as UmlFlowNode
  })
}

/** Keeps edge selection across document updates. */
export function mergeEdges(previous: readonly UmlFlowEdge[], next: readonly UmlFlowEdge[]): UmlFlowEdge[] {
  const selected = new Set(previous.filter((edge) => edge.selected).map((edge) => edge.id))
  return next.map((edge) => (selected.has(edge.id) ? { ...edge, selected: true } : edge))
}
