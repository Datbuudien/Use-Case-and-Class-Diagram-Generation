import type { DiagramSnapshot } from '@uml/diagram-core'
import { applyEdgeChanges, applyNodeChanges, type EdgeChange, type NodeChange } from '@xyflow/react'
import { useCallback, useMemo, useState } from 'react'
import type { UmlFlowEdge, UmlFlowNode } from './flow-types'
import { mergeEdges, mergeNodes, placeBoundary, toFlowEdges, toFlowNodes } from './to-flow'

/**
 * Flow elements for a snapshot. Nodes and edges live in local state so React Flow can keep what it measures, the
 * selection and in-progress drags; the document stays the source of truth and is only written through commands.
 */
export function useDiagramFlow(snapshot: DiagramSnapshot, canEdit: boolean) {
  const [nodes, setNodes] = useState<UmlFlowNode[]>(() => toFlowNodes(snapshot, canEdit))
  const [edges, setEdges] = useState<UmlFlowEdge[]>(() => toFlowEdges(snapshot))
  const [seen, setSeen] = useState({ snapshot, canEdit })
  if (seen.snapshot !== snapshot || seen.canEdit !== canEdit) {
    // Adjusting state while rendering (instead of an effect) avoids one frame with stale nodes.
    setSeen({ snapshot, canEdit })
    setNodes((previous) => mergeNodes(previous, toFlowNodes(snapshot, canEdit)))
    setEdges((previous) => mergeEdges(previous, toFlowEdges(snapshot)))
  }

  const onNodesChange = useCallback((changes: NodeChange<UmlFlowNode>[]) => {
    // Adding and removing elements only happens through document commands.
    const local = changes.filter(
      (change) => change.type === 'position' || change.type === 'dimensions' || change.type === 'select',
    )
    if (local.length > 0) setNodes((current) => applyNodeChanges(local, current))
  }, [])

  const onEdgesChange = useCallback((changes: EdgeChange<UmlFlowEdge>[]) => {
    const local = changes.filter((change) => change.type === 'select')
    if (local.length > 0) setEdges((current) => applyEdgeChanges(local, current))
  }, [])

  const selectAll = useCallback(() => {
    setNodes((current) => current.map((node) => ({ ...node, selected: node.type !== 'system' }) as UmlFlowNode))
    setEdges((current) => current.map((edge) => ({ ...edge, selected: true })))
  }, [])

  const clearSelection = useCallback(() => {
    setNodes((current) => current.map((node) => (node.selected ? ({ ...node, selected: false } as UmlFlowNode) : node)))
    setEdges((current) => current.map((edge) => (edge.selected ? { ...edge, selected: false } : edge)))
  }, [])

  const placed = useMemo(() => placeBoundary(nodes, snapshot), [nodes, snapshot])
  const isEmpty = snapshot.nodes.every((node) => node.nodeType === 'system')

  return { nodes: placed, edges, onNodesChange, onEdgesChange, selectAll, clearSelection, isEmpty }
}
