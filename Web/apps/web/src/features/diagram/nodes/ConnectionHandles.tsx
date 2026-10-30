import { Handle, Position } from '@xyflow/react'
import { cn } from '@/shared/lib/utils'

const SIDES = [Position.Top, Position.Right, Position.Bottom, Position.Left] as const

const handleStyle = {
  width: 10,
  height: 10,
  background: 'var(--uml-node-bg)',
  border: '2px solid var(--uml-edge-stroke)',
}

/**
 * Four connection points shown on hover (connection mode is loose, so any point can start or end a relation).
 * Edges are drawn between node outlines; the hidden target handle only lets React Flow render them.
 * Handles are never part of an exported image (`export-exclude`).
 */
export function ConnectionHandles({ connectable }: { connectable: boolean }) {
  return (
    <>
      {SIDES.map((side) => (
        <Handle
          key={side}
          id={side}
          type="source"
          position={side}
          isConnectable={connectable}
          style={handleStyle}
          className={cn(
            'export-exclude',
            connectable ? 'opacity-0 transition-opacity group-hover:opacity-100' : 'invisible',
          )}
        />
      ))}
      <Handle type="target" position={Position.Top} isConnectable={false} className="export-exclude invisible" />
    </>
  )
}
