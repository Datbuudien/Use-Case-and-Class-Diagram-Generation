import type { NodeProps } from '@xyflow/react'
import { memo } from 'react'
import { messages } from '@/messages/vi'
import { cn } from '@/shared/lib/utils'
import type { ActorFlowNode } from '../canvas/flow-types'
import { ConnectionHandles } from './ConnectionHandles'
import { InlineName } from './InlineName'

const figure = { stroke: 'var(--foreground)', strokeWidth: 2, fill: 'none', strokeLinecap: 'round' } as const

export const ActorNode = memo(function ActorNode({ id, data, selected, isConnectable }: NodeProps<ActorFlowNode>) {
  return (
    <div
      data-testid="node-actor"
      className={cn(
        'group flex w-24 flex-col items-center gap-1 rounded-md px-1 py-1 text-center text-xs',
        selected && 'ring-2 ring-ring',
      )}
    >
      <svg width="36" height="60" viewBox="0 0 36 60" aria-hidden="true">
        <circle cx="18" cy="9" r="7" style={figure} />
        <path d="M18 16 V38 M4 24 H32 M18 38 L6 56 M18 38 L30 56" style={figure} />
      </svg>
      {data.kind === 'secondary' && (
        <span className="text-[10px] text-muted-foreground">{messages.diagram.secondaryActor}</span>
      )}
      <InlineName nodeKey={id} value={data.name} role="free" className="font-medium break-words" />
      <ConnectionHandles connectable={isConnectable} />
    </div>
  )
})
