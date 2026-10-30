import type { NodeProps } from '@xyflow/react'
import { memo } from 'react'
import { cn } from '@/shared/lib/utils'
import type { SystemFlowNode } from '../canvas/flow-types'
import { useElementProblems } from '../lint/lint-context'
import { LintBadge } from '../lint/LintBadge'
import { InlineName } from './InlineName'
import { lintState, nodeFrame } from './node-frame'

/**
 * Frame around the use cases; its position and size are computed from them, it is never a parent node. Only the
 * title reacts to the pointer (select, double-click to rename): the inside lets clicks through to the canvas.
 */
export const SystemBoundaryNode = memo(function SystemBoundaryNode({ id, data, selected }: NodeProps<SystemFlowNode>) {
  const problems = useElementProblems(id)
  return (
    <div
      data-testid="node-system"
      data-lint={lintState(problems)}
      className={cn(
        'pointer-events-none size-full rounded-xl border-[1.5px] border-[var(--uml-boundary-border)] bg-[var(--uml-boundary-bg)] px-3 py-2',
        nodeFrame(selected, problems),
      )}
    >
      <span className="pointer-events-auto inline-block cursor-pointer rounded-md bg-[var(--uml-node-header)] px-2 py-0.5 text-xs font-semibold">
        <InlineName nodeKey={id} value={data.name} role="free" />
      </span>
      <LintBadge problems={problems} className="-top-2 -right-2" />
    </div>
  )
})
