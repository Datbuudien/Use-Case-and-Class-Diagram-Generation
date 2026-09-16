import { Handle, Position } from '@xyflow/react'

/**
 * Edges are drawn between node outlines (floating), but React Flow still needs one source and one target handle
 * per node to render them. Visible connection handles come with editing.
 */
export function HiddenHandles() {
  return (
    <>
      <Handle type="target" position={Position.Top} isConnectable={false} className="invisible" />
      <Handle type="source" position={Position.Bottom} isConnectable={false} className="invisible" />
    </>
  )
}
