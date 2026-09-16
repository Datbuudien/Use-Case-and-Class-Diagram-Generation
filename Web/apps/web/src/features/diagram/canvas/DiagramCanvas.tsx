import {
  Background,
  Controls,
  MiniMap,
  ReactFlow,
  useNodesInitialized,
  useReactFlow,
  ViewportPortal,
} from '@xyflow/react'
import { useEffect } from 'react'
import type * as Y from 'yjs'
import { useDiagramSnapshot } from '@/features/collab'
import { messages } from '@/messages/vi'
import { UmlMarkerDefs } from '../edges/UmlMarkerDefs'
import { edgeTypes, nodeTypes } from './registry'
import { useDiagramFlow } from './use-diagram-flow'

export type DiagramCanvasProps = { doc: Y.Doc; diagramId: string }

/**
 * Fits the view whenever a different set of nodes has been rendered and measured. Deferred by a frame so the
 * canvas container and the system boundary (placed from measured use cases) have their final size.
 */
function FitOnNewNodes({ signature }: { signature: string }) {
  const initialized = useNodesInitialized()
  const { fitView } = useReactFlow()
  useEffect(() => {
    if (!initialized) return
    const frame = requestAnimationFrame(() => void fitView({ padding: 0.1 }))
    return () => cancelAnimationFrame(frame)
  }, [initialized, signature, fitView])
  return null
}

export function DiagramCanvas({ doc, diagramId }: DiagramCanvasProps) {
  const snapshot = useDiagramSnapshot(doc, diagramId)
  const { nodes, edges, onNodesChange, isEmpty } = useDiagramFlow(snapshot)
  const signature = nodes.map((node) => node.id).join('|')

  return (
    <div className="relative min-h-0 flex-1" data-testid="diagram-canvas" data-diagram-type={snapshot?.type}>
      <ReactFlow
        nodes={nodes}
        edges={edges}
        nodeTypes={nodeTypes}
        edgeTypes={edgeTypes}
        onNodesChange={onNodesChange}
        nodesDraggable={false}
        nodesConnectable={false}
        deleteKeyCode={null}
        minZoom={0.1}
        fitView
      >
        <ViewportPortal>
          <UmlMarkerDefs />
        </ViewportPortal>
        <Background />
        <Controls showInteractive={false} />
        <MiniMap pannable zoomable />
        <FitOnNewNodes signature={signature} />
      </ReactFlow>
      {isEmpty && (
        <p className="pointer-events-none absolute inset-x-0 top-1/3 text-center text-sm text-muted-foreground">
          {messages.diagram.emptyCanvas}
        </p>
      )}
    </div>
  )
}
