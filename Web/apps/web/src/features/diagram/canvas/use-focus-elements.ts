import { useReactFlow, useStoreApi } from '@xyflow/react'
import { useCallback } from 'react'
import { motionMs } from '@/shared/lib/motion'
import type { ProblemTarget } from '../lint/problem-map'
import type { UmlFlowEdge, UmlFlowNode } from './flow-types'

/**
 * Selects canvas elements (through React Flow, so the inspector follows) and brings them into view.
 * Returns false when none of them is on the canvas any more.
 */
export function useFocusElements() {
  const store = useStoreApi<UmlFlowNode, UmlFlowEdge>()
  const { fitView, getNode, getEdge } = useReactFlow<UmlFlowNode, UmlFlowEdge>()
  return useCallback(
    (targets: readonly ProblemTarget[]): boolean => {
      const nodes = targets.filter((target) => target.kind === 'node' && getNode(target.key)).map(({ key }) => key)
      const edges = targets.flatMap((target) => {
        const edge = target.kind === 'edge' ? getEdge(target.key) : undefined
        return edge ? [edge] : []
      })
      const { addSelectedNodes, addSelectedEdges } = store.getState()
      // Each call also clears the selection of the other element type.
      if (nodes.length > 0) addSelectedNodes(nodes)
      else if (edges.length > 0) addSelectedEdges(edges.map((edge) => edge.id))
      else return false
      const shown = nodes.length > 0 ? nodes : edges.flatMap((edge) => [edge.source, edge.target])
      void fitView({ nodes: shown.map((id) => ({ id })), padding: 0.4, maxZoom: 1, duration: motionMs(200) })
      return true
    },
    [store, fitView, getNode, getEdge],
  )
}
