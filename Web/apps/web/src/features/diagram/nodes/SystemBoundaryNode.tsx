import { MIN_FRAME, setBoundaryFrame } from '@uml/diagram-core'
import { NodeResizer, type NodeProps } from '@xyflow/react'
import { Maximize2, Shrink, TriangleAlert } from 'lucide-react'
import { memo } from 'react'
import { messages } from '@/messages'
import { cn } from '@/shared/lib/utils'
import { runAction } from '../actions'
import { useDiagramContext } from '../canvas/diagram-context'
import type { SystemFlowNode } from '../canvas/flow-types'
import { useElementProblems } from '../lint/lint-context'
import { LintBadge } from '../lint/LintBadge'
import { InlineName } from './InlineName'
import { lintState, nodeFrame } from './node-frame'

/**
 * Frame around the use cases; it is never a parent node. It fits the use cases unless the user sized it by hand (the
 * size is layout in the shared document, see diagram-core commands/anchors.ts). Only the title, the mode button and
 * the resize handles react to the pointer: the inside lets clicks through to the canvas.
 */
export const SystemBoundaryNode = memo(function SystemBoundaryNode({
  id,
  data,
  selected,
  positionAbsoluteX,
  positionAbsoluteY,
  width,
  height,
}: NodeProps<SystemFlowNode>) {
  const { doc, diagramId, canEdit } = useDiagramContext()
  const problems = useElementProblems(id)
  const resizable = canEdit && selected
  // Resizing a frame that fits the use cases gives it a custom size: nothing else could be meant.
  const writeFrame = (frame: { x: number; y: number; w: number; h: number } | null) =>
    runAction(() => setBoundaryFrame(doc, diagramId, frame))
  const toggleMode = () =>
    writeFrame(
      data.custom
        ? null
        : { x: positionAbsoluteX, y: positionAbsoluteY, w: width ?? MIN_FRAME.w, h: height ?? MIN_FRAME.h },
    )

  return (
    <div
      data-testid="node-system"
      data-lint={lintState(problems)}
      data-mode={data.custom ? 'custom' : 'fit'}
      className={cn(
        'pointer-events-none relative size-full rounded-xl border-[1.5px] border-[var(--uml-boundary-border)] bg-[var(--uml-boundary-bg)] px-3 py-2',
        nodeFrame(selected, problems),
      )}
    >
      <NodeResizer
        isVisible={resizable}
        minWidth={MIN_FRAME.w}
        minHeight={MIN_FRAME.h}
        color="var(--uml-edge-stroke)"
        handleClassName="export-exclude pointer-events-auto size-3! rounded-sm!"
        lineClassName="export-exclude pointer-events-auto"
        onResizeEnd={(_event, box) => writeFrame({ x: box.x, y: box.y, w: box.width, h: box.height })}
      />
      <span className="pointer-events-auto inline-block cursor-pointer rounded-md bg-[var(--uml-boundary-label-bg)] px-2 py-0.5 text-xs font-semibold">
        <InlineName nodeKey={id} value={data.name} role="free" />
      </span>
      {/* Below the frame, so a narrow frame never squeezes them; not part of an exported image. */}
      {(resizable || data.outside > 0) && (
        <div className="export-exclude absolute top-full left-0 mt-1.5 flex items-center gap-1.5 whitespace-nowrap">
          {resizable && (
            <button
              type="button"
              data-testid="boundary-mode"
              aria-pressed={data.custom}
              title={data.custom ? messages.systemFrame.toFit : messages.systemFrame.toCustom}
              className="nodrag pointer-events-auto inline-flex items-center gap-1 rounded-md border border-[var(--uml-boundary-border)] bg-[var(--uml-node-bg)] px-1.5 py-0.5 text-[11px] text-muted-foreground hover:text-foreground"
              onClick={toggleMode}
            >
              {data.custom ? <Shrink className="size-3" /> : <Maximize2 className="size-3" />}
              {data.custom ? messages.systemFrame.custom : messages.systemFrame.fit}
            </button>
          )}
          {data.outside > 0 && (
            <span
              data-testid="boundary-outside"
              className="inline-flex items-center gap-1 rounded-md bg-amber-100 px-1.5 py-0.5 text-[11px] font-medium text-amber-900 dark:bg-amber-950 dark:text-amber-200"
            >
              <TriangleAlert className="size-3" />
              {messages.systemFrame.outside(data.outside)}
            </span>
          )}
        </div>
      )}
      <LintBadge problems={problems} className="-top-2 -right-2" />
    </div>
  )
})
