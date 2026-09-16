// Layered layouts with elkjs. The semantic layer never stores coordinates: callers write the result with writeLayout.
import ElkConstructor, {
  type ELK,
  type ElkExtendedEdge,
  type ElkNode,
  type LayoutOptions,
} from 'elkjs/lib/elk.bundled.js'
import type { DiagramSnapshot, EdgeSnapshot, NodeSnapshot } from '../doc/snapshot'
import { estimateSize, type SizeOf } from './estimate-size'

export type LayoutBox = { x: number; y: number; w: number; h: number }
export type LayoutResult = Record<string, LayoutBox>

let engine: ELK | undefined
const elk = () => (engine ??= new ElkConstructor())

type Arc = { key: string; from: string; to: string }

async function runLayered(
  nodes: readonly NodeSnapshot[],
  arcs: readonly Arc[],
  sizeOf: SizeOf,
  layoutOptions: LayoutOptions,
  nodeOptions: (node: NodeSnapshot) => LayoutOptions = () => ({}),
): Promise<LayoutResult> {
  const graph: ElkNode = {
    id: 'root',
    layoutOptions,
    children: nodes.map((node) => {
      const { w, h } = sizeOf(node)
      return { id: node.key, width: w, height: h, layoutOptions: nodeOptions(node) }
    }),
    edges: arcs.map((arc): ElkExtendedEdge => ({ id: arc.key, sources: [arc.from], targets: [arc.to] })),
  }
  const result = await elk().layout(graph)
  const boxes: LayoutResult = {}
  for (const child of result.children ?? []) {
    boxes[child.id] = { x: child.x ?? 0, y: child.y ?? 0, w: child.width ?? 0, h: child.height ?? 0 }
  }
  return boxes
}

/** Edges whose endpoints are both laid out (dangling edges after a concurrent delete are skipped). */
const arcsBetween = (edges: readonly EdgeSnapshot[], keys: ReadonlySet<string>) =>
  edges.filter((edge) => keys.has(edge.from) && keys.has(edge.to))

/** Primary actors on the left, use cases in the middle, secondary actors on the right. The system boundary is not laid out. */
export async function layoutUseCase(snapshot: DiagramSnapshot, sizeOf: SizeOf = estimateSize): Promise<LayoutResult> {
  const nodes = snapshot.nodes.filter((node) => node.nodeType === 'actor' || node.nodeType === 'usecase')
  const partition = new Map(
    nodes.map((node) => [node.key, node.nodeType === 'usecase' ? 1 : node.kind === 'secondary' ? 2 : 0]),
  )
  const rank = (key: string) => partition.get(key) as number
  const arcs = arcsBetween(snapshot.edges, new Set(partition.keys())).map((edge) =>
    // Partitions must be visited left to right: point every edge towards the higher partition.
    rank(edge.from) > rank(edge.to)
      ? { key: edge.key, from: edge.to, to: edge.from }
      : { key: edge.key, from: edge.from, to: edge.to },
  )
  return runLayered(
    nodes,
    arcs,
    sizeOf,
    {
      'elk.algorithm': 'layered',
      'elk.direction': 'RIGHT',
      'elk.partitioning.activate': 'true',
      'elk.separateConnectedComponents': 'false',
      'elk.spacing.nodeNode': '40',
      'elk.layered.spacing.nodeNodeBetweenLayers': '90',
      'elk.layered.crossingMinimization.strategy': 'LAYER_SWEEP',
      'elk.layered.nodePlacement.strategy': 'NETWORK_SIMPLEX',
    },
    (node) => ({ 'elk.partitioning.partition': String(rank(node.key)) }),
  )
}

/** Parents and interfaces above their children and implementers; wholes above parts. */
export async function layoutClass(snapshot: DiagramSnapshot, sizeOf: SizeOf = estimateSize): Promise<LayoutResult> {
  const nodes = snapshot.nodes.filter((node) => node.nodeType === 'classifier')
  const arcs = arcsBetween(snapshot.edges, new Set(nodes.map((node) => node.key))).map((edge) =>
    edge.type === 'inheritance' || edge.type === 'realization'
      ? { key: edge.key, from: edge.to, to: edge.from }
      : { key: edge.key, from: edge.from, to: edge.to },
  )
  return runLayered(nodes, arcs, sizeOf, {
    'elk.algorithm': 'layered',
    'elk.direction': 'DOWN',
    'elk.spacing.nodeNode': '56',
    'elk.layered.spacing.nodeNodeBetweenLayers': '80',
    'elk.layered.considerModelOrder.strategy': 'NODES_AND_EDGES',
    'elk.separateConnectedComponents': 'true',
    'elk.spacing.componentComponent': '80',
  })
}

export const layoutDiagram = (snapshot: DiagramSnapshot, sizeOf: SizeOf = estimateSize): Promise<LayoutResult> =>
  snapshot.type === 'usecase' ? layoutUseCase(snapshot, sizeOf) : layoutClass(snapshot, sizeOf)
