import { setEdgeAnchors } from '@uml/diagram-core'
import {
  BaseEdge,
  EdgeLabelRenderer,
  useInternalNode,
  useReactFlow,
  ViewportPortal,
  type EdgeProps,
  type InternalNode,
} from '@xyflow/react'
import { memo, useState, type PointerEvent } from 'react'
import { messages } from '@/messages'
import { cn } from '@/shared/lib/utils'
import { runAction } from '../actions'
import { useDiagramContext } from '../canvas/diagram-context'
import { anchorAt, edgeGeometry, endLabelPoint, outlineOf, type EdgeEnd, type Point } from '../canvas/geometry'
import type { UmlFlowEdge, UmlFlowNode } from '../canvas/flow-types'
import { useElementProblems } from '../lint/lint-context'
import { LintBadge } from '../lint/LintBadge'
import { edgeStyle } from './edge-style'

const endOf = (node: InternalNode<UmlFlowNode>, anchor: number | undefined): EdgeEnd => ({
  box: {
    x: node.internals.positionAbsolute.x,
    y: node.internals.positionAbsolute.y,
    w: node.measured.width ?? 0,
    h: node.measured.height ?? 0,
  },
  outline: outlineOf(node.type),
  ...(anchor === undefined ? {} : { anchor }),
})

type Side = 'from' | 'to'

/** How far one arrow key press moves an anchor along the outline. */
const KEY_STEP = 1 / 64

/**
 * Grip on one end of a selected relation: dragging it slides the end along its node's outline and pins it where it is
 * released; the arrow keys nudge it (layout in the shared document, one undo step each). It never moves the end to
 * another node, and a click without a drag changes nothing. Not exported.
 */
function EndGrip({
  side,
  at,
  anchor,
  onMove,
  onDrop,
  onCancel,
  onNudge,
}: {
  side: Side
  at: Point
  /** Current place on the outline, as a fraction (see canvas/geometry.ts). */
  anchor: number
  onMove: (client: Point) => void
  onDrop: () => void
  onCancel: () => void
  onNudge: (delta: number) => void
}) {
  const client = (event: PointerEvent) => ({ x: event.clientX, y: event.clientY })
  return (
    <div
      role="slider"
      tabIndex={0}
      aria-label={side === 'from' ? messages.edgeEnd.from : messages.edgeEnd.to}
      aria-valuemin={0}
      aria-valuemax={100}
      aria-valuenow={Math.round(anchor * 100)}
      title={side === 'from' ? messages.edgeEnd.from : messages.edgeEnd.to}
      data-testid={`edge-grip-${side}`}
      className="export-exclude nodrag nopan pointer-events-auto absolute grid size-5 cursor-move place-items-center rounded-full focus-visible:ring-2 focus-visible:ring-brand-500 focus-visible:outline-none"
      style={{ transform: `translate(-50%, -50%) translate(${at.x}px, ${at.y}px)` }}
      onPointerDown={(event) => {
        event.stopPropagation()
        event.currentTarget.setPointerCapture(event.pointerId)
      }}
      onPointerMove={(event) => {
        if (event.currentTarget.hasPointerCapture(event.pointerId)) onMove(client(event))
      }}
      onPointerUp={(event) => {
        if (!event.currentTarget.hasPointerCapture(event.pointerId)) return
        event.currentTarget.releasePointerCapture(event.pointerId)
        onDrop()
      }}
      onPointerCancel={onCancel}
      onKeyDown={(event) => {
        const delta = { ArrowRight: KEY_STEP, ArrowDown: KEY_STEP, ArrowLeft: -KEY_STEP, ArrowUp: -KEY_STEP }[event.key]
        if (delta === undefined) return
        event.preventDefault()
        event.stopPropagation()
        onNudge(delta)
      }}
    >
      <span className="size-2.5 rounded-full border-2 border-brand-500 bg-[var(--uml-node-bg)]" />
    </div>
  )
}

function Label({ at, text, testId }: { at: Point; text: string; testId: string }) {
  return (
    <div
      data-testid={testId}
      className="nodrag nopan pointer-events-none absolute rounded-md bg-[var(--uml-edge-label-bg)] px-1.5 text-[11px] leading-4 whitespace-nowrap text-foreground"
      style={{ transform: `translate(-50%, -50%) translate(${at.x}px, ${at.y}px)` }}
    >
      {text}
    </div>
  )
}

/** Room between the middle label and the lint badge above it. */
const BADGE_LIFT = 18

/**
 * A peer's selection colour wins over the AI mark, which wins over the lint red: the collaboration marks say what is
 * happening right now, while the lint colour is also in the problems panel.
 *
 * <p>Both go through `--uml-collab-stroke`, which is only defined while an image is being captured: an exported
 * diagram must not show who was clicking at the time (index.css, KI-024).
 */
const strokeOf = (peerColor: string | undefined, aiTouched: boolean | undefined, hasProblems: boolean): string => {
  if (peerColor !== undefined) return `var(--uml-collab-stroke, ${peerColor})`
  if (aiTouched === true) return 'var(--uml-collab-stroke, var(--uml-ai-highlight))'
  return hasProblems ? 'var(--uml-edge-lint-stroke)' : 'var(--uml-edge-stroke)'
}

/**
 * UML edge: ends on the node outlines — floating, or pinned on an anchor the user chose — with UML markers,
 * stereotype/label/condition and multiplicities. A selected edge shows a grip on each end to move its anchor.
 */
export const UmlEdge = memo(function UmlEdge({ id, source, target, data, selected }: EdgeProps<UmlFlowEdge>) {
  const { doc, diagramId, canEdit } = useDiagramContext()
  const { screenToFlowPosition } = useReactFlow()
  const sourceNode = useInternalNode<UmlFlowNode>(source)
  const targetNode = useInternalNode<UmlFlowNode>(target)
  const problems = useElementProblems(id)
  // The anchor under the grip being dragged, shown before it is written.
  const [dragging, setDragging] = useState<{ side: Side; anchor: number } | null>(null)
  if (!sourceNode || !targetNode || !data) return null

  const from = endOf(sourceNode, dragging?.side === 'from' ? dragging.anchor : data.fromAnchor)
  const to = endOf(targetNode, dragging?.side === 'to' ? dragging.anchor : data.toAnchor)
  const geometry = edgeGeometry(from, to, data.offset)
  const anchorUnder = (side: Side, client: Point) => {
    const end = side === 'from' ? from : to
    return anchorAt(end.box, end.outline, screenToFlowPosition(client))
  }
  const pin = (side: Side, anchor: number) => runAction(() => setEdgeAnchors(doc, diagramId, id, { [side]: anchor }))
  const grip = (side: Side, at: Point) => {
    const end = side === 'from' ? from : to
    // A floating end has no anchor yet: the place it is drawn at now is where a nudge starts from.
    const current = end.anchor ?? anchorAt(end.box, end.outline, at)
    return (
      <EndGrip
        side={side}
        at={at}
        anchor={current}
        onMove={(client) => setDragging({ side, anchor: anchorUnder(side, client) })}
        onDrop={() => {
          // Only a drag pins: the preview holds the anchor it ended on.
          if (dragging?.side === side) pin(side, dragging.anchor)
          setDragging(null)
        }}
        onCancel={() => setDragging(null)}
        onNudge={(delta) => pin(side, current + delta)}
      />
    )
  }
  const style = edgeStyle(data.diagram, data.relation)
  const condition = data.condition === undefined ? undefined : `[${data.condition}]`
  const middle = [style.stereotype, data.label, condition].filter(Boolean).join(' ')

  return (
    <>
      <BaseEdge
        id={id}
        path={geometry.path}
        markerStart={style.markerStart && `url(#${style.markerStart})`}
        markerEnd={style.markerEnd && `url(#${style.markerEnd})`}
        data-lint={problems.length > 0 ? 'error' : undefined}
        // Lets the stylesheet draw a relation the AI has just written along its path (index.css).
        className={cn(data.aiTouched && 'uml-ai-touched', style.dashed && 'uml-edge-dashed') || undefined}
        // Lint and selection go through variables that an image export resets (see index.css). The collaboration
        // marks come through `data` because this edge draws its own stroke (see canvas/decorate.ts).
        style={{
          stroke: strokeOf(data.peerColor, data.aiTouched, problems.length > 0),
          strokeWidth:
            selected || data.peerColor !== undefined || data.aiTouched
              ? 'var(--uml-edge-selected-width)'
              : 'var(--uml-edge-width)',
          strokeDasharray: style.dashed ? '6 4' : undefined,
        }}
      />
      {canEdit && selected && (
        // Above the nodes (edge labels are drawn below them): a grip sits on a node's outline and must win the pointer.
        <ViewportPortal>
          {grip('from', geometry.source)}
          {grip('to', geometry.target)}
        </ViewportPortal>
      )}
      <EdgeLabelRenderer>
        <LintBadge
          problems={problems}
          style={{
            transform: `translate(-50%, -50%) translate(${geometry.label.x}px, ${geometry.label.y - BADGE_LIFT}px)`,
          }}
        />
        {middle && <Label at={geometry.label} text={middle} testId={`edge-label-${id}`} />}
        {data.fromMultiplicity && (
          <Label
            at={endLabelPoint(geometry.source, geometry.sourceToward)}
            text={data.fromMultiplicity}
            testId={`edge-from-multiplicity-${id}`}
          />
        )}
        {data.toMultiplicity && (
          <Label
            at={endLabelPoint(geometry.target, geometry.targetToward)}
            text={data.toMultiplicity}
            testId={`edge-to-multiplicity-${id}`}
          />
        )}
      </EdgeLabelRenderer>
    </>
  )
})
