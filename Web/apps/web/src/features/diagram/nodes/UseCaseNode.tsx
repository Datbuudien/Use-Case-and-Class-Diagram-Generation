import type { NodeProps } from '@xyflow/react'
import { memo } from 'react'
import { cn } from '@/shared/lib/utils'
import { Tooltip, TooltipContent, TooltipTrigger } from '@/shared/ui/tooltip'
import type { UseCaseFlowNode } from '../canvas/flow-types'
import { HiddenHandles } from './HiddenHandles'

export const UseCaseNode = memo(function UseCaseNode({ data, selected }: NodeProps<UseCaseFlowNode>) {
  return (
    <Tooltip>
      <TooltipTrigger asChild>
        <div
          data-testid="node-usecase"
          className={cn(
            'flex min-h-16 max-w-64 min-w-36 items-center justify-center rounded-[50%] border border-foreground bg-background px-6 py-4 text-center text-xs font-medium',
            selected && 'ring-2 ring-ring',
          )}
        >
          {data.name}
          <HiddenHandles />
        </div>
      </TooltipTrigger>
      <TooltipContent className="max-w-72">{data.description}</TooltipContent>
    </Tooltip>
  )
})
