import type { DiagramSnapshot } from '@uml/diagram-core'
import { applyNodeChanges, type NodeChange } from '@xyflow/react'
import { useCallback, useMemo, useState } from 'react'
import type { UmlFlowEdge, UmlFlowNode } from './flow-types'
import { mergeNodes, placeBoundary, toFlowEdges, toFlowNodes } from './to-flow'

const EMPTY: DiagramSnapshot['nodes'] = []

/**
 * Read-only flow elements for a snapshot. Nodes are kept in local state so React Flow can store what it measures;
 * the document stays the source of truth and is never written here.
 */
export function useDiagramFlow(snapshot: DiagramSnapshot | null) {
  const [nodes, setNodes] = useState<UmlFlowNode[]>(() => (snapshot ? toFlowNodes(snapshot) : []))
  const [seen, setSeen] = useState(snapshot)
  if (seen !== snapshot) {
    // Adjusting state while rendering (instead of an effect) avoids one frame with stale nodes.
    setSeen(snapshot)
    setNodes((previous) => mergeNodes(previous, snapshot ? toFlowNodes(snapshot) : []))
  }

  const onNodesChange = useCallback((changes: NodeChange<UmlFlowNode>[]) => {
    const allowed = changes.filter((change) => change.type === 'dimensions' || change.type === 'select')
    if (allowed.length > 0) setNodes((current) => applyNodeChanges(allowed, current))
  }, [])

  const placed = useMemo(() => (snapshot ? placeBoundary(nodes, snapshot) : nodes), [nodes, snapshot])
  const edges = useMemo<UmlFlowEdge[]>(() => (snapshot ? toFlowEdges(snapshot) : []), [snapshot])
  const isEmpty = (snapshot?.nodes ?? EMPTY).every((node) => node.nodeType === 'system')

  return { nodes: placed, edges, onNodesChange, isEmpty }
}
