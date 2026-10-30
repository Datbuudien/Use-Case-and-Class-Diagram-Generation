import type { NodeProps } from '@xyflow/react'
import { memo } from 'react'
import { messages } from '@/messages/vi'
import { cn } from '@/shared/lib/utils'
import type { ActorFlowNode } from '../canvas/flow-types'
import { useElementProblems } from '../lint/lint-context'
import { LintBadge } from '../lint/LintBadge'
import { ConnectionHandles } from './ConnectionHandles'
import { InlineName } from './InlineName'
import { lintState, nodeFrame } from './node-frame'

const figure = {
  stroke: 'var(--uml-actor-stroke)',
  strokeWidth: 2,
  fill: 'none',
  strokeLinecap: 'round',
  strokeLinejoin: 'round',
} as const
const head = { ...figure, fill: 'var(--uml-node-header)' } as const

export const ActorNode = memo(function ActorNode({ id, data, selected, isConnectable }: NodeProps<ActorFlowNode>) {
  const problems = useElementProblems(id)
  return (
    <div
      data-testid="node-actor"
      data-lint={lintState(problems)}
      className={cn(
        'group flex w-24 flex-col items-center gap-1 rounded-lg px-1 py-1 text-center text-xs transition-colors hover:bg-[var(--uml-node-bg)]/60',
        nodeFrame(selected, problems),
      )}
    >
      <svg width="36" height="60" viewBox="0 0 36 60" aria-hidden="true">
        <circle cx="18" cy="9" r="7" style={head} />
        <path d="M18 16 V38 M4 24 H32 M18 38 L6 56 M18 38 L30 56" style={figure} />
      </svg>
      {data.kind === 'secondary' && (
        <span className="text-[10px] text-muted-foreground">{messages.diagram.secondaryActor}</span>
      )}
      <InlineName nodeKey={id} value={data.name} role="free" className="font-medium break-words" />
      <ConnectionHandles connectable={isConnectable} />
      <LintBadge problems={problems} className="-top-2 -right-2" />
    </div>
  )
})
