import { BaseEdge, EdgeLabelRenderer, useInternalNode, type EdgeProps, type InternalNode } from '@xyflow/react'
import { memo } from 'react'
import { edgeGeometry, endLabelPoint, type EdgeEnd, type Point } from '../canvas/geometry'
import type { UmlFlowEdge, UmlFlowNode } from '../canvas/flow-types'
import { useElementProblems } from '../lint/lint-context'
import { LintBadge } from '../lint/LintBadge'
import { edgeStyle } from './edge-style'

const endOf = (node: InternalNode<UmlFlowNode>): EdgeEnd => ({
  box: {
    x: node.internals.positionAbsolute.x,
    y: node.internals.positionAbsolute.y,
    w: node.measured.width ?? 0,
    h: node.measured.height ?? 0,
  },
  outline: node.type === 'usecase' ? 'ellipse' : 'rect',
})

function Label({ at, text, testId }: { at: Point; text: string; testId: string }) {
  return (
    <div
      data-testid={testId}
      className="nodrag nopan pointer-events-none absolute rounded bg-background/85 px-1 text-[11px] leading-4 whitespace-nowrap text-foreground"
      style={{ transform: `translate(-50%, -50%) translate(${at.x}px, ${at.y}px)` }}
    >
      {text}
    </div>
  )
}

/** Room between the middle label and the lint badge above it. */
const BADGE_LIFT = 18

/** Floating UML edge: ends on the node outlines, UML markers, stereotype/label/condition and multiplicities. */
export const UmlEdge = memo(function UmlEdge({ id, source, target, data, selected }: EdgeProps<UmlFlowEdge>) {
  const sourceNode = useInternalNode<UmlFlowNode>(source)
  const targetNode = useInternalNode<UmlFlowNode>(target)
  const problems = useElementProblems(id)
  if (!sourceNode || !targetNode || !data) return null

  const geometry = edgeGeometry(endOf(sourceNode), endOf(targetNode), data.offset)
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
        // Lint and selection go through variables that an image export resets (see index.css).
        style={{
          stroke: problems.length > 0 ? 'var(--uml-edge-lint-stroke)' : 'var(--foreground)',
          strokeWidth: selected ? 'var(--uml-edge-selected-width)' : 1.25,
          strokeDasharray: style.dashed ? '6 4' : undefined,
        }}
      />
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
