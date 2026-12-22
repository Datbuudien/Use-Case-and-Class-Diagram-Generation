import type { NodeProps } from '@xyflow/react'
import { TriangleAlert } from 'lucide-react'
import { memo } from 'react'
import { messages } from '@/messages'
import { cn } from '@/shared/lib/utils'
import { Tooltip, TooltipContent, TooltipTrigger } from '@/shared/ui/tooltip'
import type { UseCaseFlowNode } from '../canvas/flow-types'
import { useElementProblems } from '../lint/lint-context'
import { LintBadge } from '../lint/LintBadge'
import { ConnectionHandles } from './ConnectionHandles'
import { InlineName } from './InlineName'
import { lintState, NODE_SURFACE, nodeFrame } from './node-frame'

export const UseCaseNode = memo(function UseCaseNode({
  id,
  data,
  selected,
  isConnectable,
}: NodeProps<UseCaseFlowNode>) {
  const problems = useElementProblems(id)
  return (
    <>
      <Tooltip>
        <TooltipTrigger asChild>
          <div
            data-testid="node-usecase"
            data-lint={lintState(problems)}
            data-outside-frame={data.outsideFrame || undefined}
            className={cn(
              'group flex min-h-16 max-w-64 min-w-36 items-center justify-center rounded-[50%] px-6 py-4 text-center text-xs font-medium',
              NODE_SURFACE,
              'uml-usecase',
              nodeFrame(selected, problems),
              data.outsideFrame && 'uml-outside-frame',
            )}
          >
            <InlineName nodeKey={id} value={data.name} role="free" />
            <ConnectionHandles connectable={isConnectable} />
          </div>
        </TooltipTrigger>
        <TooltipContent className="max-w-72">{data.description}</TooltipContent>
      </Tooltip>
      {/* Outside the description tooltip trigger, so hovering the badge shows only the problems. */}
      <LintBadge problems={problems} className="-top-2 -right-2" />
      {data.outsideFrame && (
        <span
          role="img"
          aria-label={messages.systemFrame.outsideHint}
          title={messages.systemFrame.outsideHint}
          data-testid="usecase-outside-frame"
          className="export-exclude absolute -top-2 -left-2 grid size-5 place-items-center rounded-full bg-warning text-background shadow-sm"
        >
          <TriangleAlert className="size-3" />
        </span>
      )}
    </>
  )
})
