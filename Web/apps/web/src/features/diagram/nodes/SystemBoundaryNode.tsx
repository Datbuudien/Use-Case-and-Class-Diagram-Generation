import type { NodeProps } from '@xyflow/react'
import { memo } from 'react'
import type { SystemFlowNode } from '../canvas/flow-types'

/** Frame around the use cases; its position and size are computed from them, it is never a parent node. */
export const SystemBoundaryNode = memo(function SystemBoundaryNode({ data }: NodeProps<SystemFlowNode>) {
  return (
    <div
      data-testid="node-system"
      className="pointer-events-none size-full rounded-md border border-foreground/70 bg-muted/20 px-3 py-2"
    >
      <span className="text-xs font-semibold">{data.name}</span>
    </div>
  )
})
