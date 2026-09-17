import type { NodeProps } from '@xyflow/react'
import { memo } from 'react'
import { cn } from '@/shared/lib/utils'
import { Tooltip, TooltipContent, TooltipTrigger } from '@/shared/ui/tooltip'
import type { UseCaseFlowNode } from '../canvas/flow-types'
import { ConnectionHandles } from './ConnectionHandles'
import { InlineName } from './InlineName'

export const UseCaseNode = memo(function UseCaseNode({
  id,
  data,
  selected,
  isConnectable,
}: NodeProps<UseCaseFlowNode>) {
  return (
    <Tooltip>
      <TooltipTrigger asChild>
        <div
          data-testid="node-usecase"
          className={cn(
            'group flex min-h-16 max-w-64 min-w-36 items-center justify-center rounded-[50%] border border-foreground bg-background px-6 py-4 text-center text-xs font-medium',
            selected && 'ring-2 ring-ring',
          )}
        >
          <InlineName nodeKey={id} value={data.name} role="free" />
          <ConnectionHandles connectable={isConnectable} />
        </div>
      </TooltipTrigger>
      <TooltipContent className="max-w-72">{data.description}</TooltipContent>
    </Tooltip>
  )
})
