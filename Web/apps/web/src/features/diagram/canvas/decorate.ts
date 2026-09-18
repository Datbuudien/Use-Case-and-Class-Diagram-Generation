// Collaboration marks put on the flow elements just before they are rendered: what a peer has selected, and what
// the AI has just written. They are kept out of `useDiagramFlow` on purpose — they change with presence, not with
// the document, and must never survive into a node's own state.
import type { UmlFlowEdge, UmlFlowNode } from './flow-types'

export type Decoration = {
  /** Element key → colour of the peer who has it selected. */
  peerSelection: ReadonlyMap<string, string>
  /** Element keys written by a recent AI batch. */
  aiTouched: ReadonlySet<string>
}

export const NO_DECORATION: Decoration = { peerSelection: new Map(), aiTouched: new Set() }

export const isDecorated = ({ peerSelection, aiTouched }: Decoration): boolean =>
  peerSelection.size > 0 || aiTouched.size > 0

const classesFor = (peerColor: string | undefined, aiTouched: boolean): string | undefined => {
  const names = [peerColor === undefined ? '' : 'uml-peer-selected', aiTouched ? 'uml-ai-touched' : ''].filter(Boolean)
  return names.length > 0 ? names.join(' ') : undefined
}

/**
 * Nodes with the marks of the moment. The colour travels as a custom property on the node wrapper so the stylesheet
 * can draw the outline; nothing about the node's own data changes.
 */
export function decorateNodes(nodes: readonly UmlFlowNode[], decoration: Decoration): UmlFlowNode[] {
  if (!isDecorated(decoration)) return nodes as UmlFlowNode[]
  return nodes.map((node) => {
    const peerColor = decoration.peerSelection.get(node.id)
    const aiTouched = decoration.aiTouched.has(node.id)
    const className = classesFor(peerColor, aiTouched)
    if (className === undefined) return node
    return {
      ...node,
      className,
      style: peerColor === undefined ? node.style : { ...node.style, '--uml-peer-color': peerColor },
    } as UmlFlowNode
  })
}

/**
 * Edges with the marks of the moment. `UmlEdge` builds its own stroke, so the marks travel in `data` rather than in
 * the `style` React Flow would pass through for a default edge.
 */
export function decorateEdges(edges: readonly UmlFlowEdge[], decoration: Decoration): UmlFlowEdge[] {
  if (!isDecorated(decoration)) return edges as UmlFlowEdge[]
  return edges.map((edge) => {
    const peerColor = decoration.peerSelection.get(edge.id)
    const aiTouched = decoration.aiTouched.has(edge.id)
    if (peerColor === undefined && !aiTouched) return edge
    return { ...edge, data: { ...edge.data!, peerColor, aiTouched } }
  })
}
