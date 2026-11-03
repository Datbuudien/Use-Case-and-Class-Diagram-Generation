import { Handle, Position } from '@xyflow/react'
import { cn } from '@/shared/lib/utils'

const SIDES = [Position.Top, Position.Right, Position.Bottom, Position.Left] as const

/** The handle is a transparent 22 px target so it is easy to grab; only the dot inside it is drawn. */
const HIT_SIZE = 22

const handleStyle = { width: HIT_SIZE, height: HIT_SIZE, background: 'transparent', border: 'none' }

/**
 * Four connection points shown on hover (connection mode is loose, so any point can start or end a relation).
 * The side a drag starts from becomes the relation's anchor on this node; it can be dropped anywhere on the other
 * node (see canvas/DiagramCanvas.tsx). The hidden target handle only lets React Flow render the edges.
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
            'export-exclude grid place-items-center',
            connectable ? 'opacity-0 transition-opacity group-hover:opacity-100' : 'invisible',
          )}
        >
          <span
            aria-hidden="true"
            className="pointer-events-none size-2.5 rounded-full border-2 border-[var(--uml-edge-stroke)] bg-[var(--uml-node-bg)]"
          />
        </Handle>
      ))}
      <Handle type="target" position={Position.Top} isConnectable={false} className="export-exclude invisible" />
    </>
  )
}
