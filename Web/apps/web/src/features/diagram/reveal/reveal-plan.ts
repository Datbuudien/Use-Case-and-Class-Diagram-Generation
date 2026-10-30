// How a freshly generated diagram is staged on the canvas: the elements drop one by one onto a pile in the middle of
// the view, wait there until the person spreads them out, then fly to their places one after another, and only then
// are the relations drawn. These functions only decide what each flow element looks like at each step; the
// document is never written (useAiReveal drives the steps, index.css draws the motion).
import type { XYPosition } from '@xyflow/react'
import type { CSSProperties } from 'react'
import type { UmlFlowEdge, UmlFlowNode } from '../canvas/flow-types'

export type RevealPhase = 'waiting' | 'dropping' | 'stacked' | 'arranging' | 'settling'

export type RevealView = {
  phase: RevealPhase
  /** Keys of the staged nodes, in the order they drop (and later fly off). */
  order: readonly string[]
  /** How many of them have dropped so far. */
  shown: number
  /** Middle of the view when the staging started, in flow coordinates. */
  center: XYPosition
}

/** The whole pile takes about this long to build, whatever its size, within the step bounds below. */
const DROP_TOTAL_MS = 2_600
const DROP_STEP_MS = { min: 70, max: 170 }
/** Spreading out: one element leaves the pile every step, each flight lasts MOVE_MS (index.css matches it). */
const ARRANGE_TOTAL_MS = 1_600
const ARRANGE_STEP_MS = { min: 35, max: 110 }
export const MOVE_MS = 650
/** Relations are drawn and the boundary fades in during this time; then the staging is over. */
export const SETTLE_MS = 1_400
/** A request whose batch never reaches this tab is dropped after this long, so nothing stays hidden. */
export const WAIT_LIMIT_MS = 6_000

const clamp = (value: number, { min, max }: { min: number; max: number }) => Math.min(max, Math.max(min, value))

export const dropStepMs = (count: number): number => clamp(DROP_TOTAL_MS / Math.max(count, 1), DROP_STEP_MS)
export const arrangeStepMs = (count: number): number => clamp(ARRANGE_TOTAL_MS / Math.max(count, 1), ARRANGE_STEP_MS)
/** From the first element leaving the pile to the last one landing. */
export const arrangeMs = (count: number): number => Math.max(count - 1, 0) * arrangeStepMs(count) + MOVE_MS

/**
 * Where on the pile an element lands: a little off the middle and slightly turned, like a card thrown onto a stack.
 * Deterministic, so a re-render never reshuffles the pile.
 */
export function pileSpot(index: number): { dx: number; dy: number; tilt: number } {
  return { dx: ((index * 37) % 41) - 20, dy: ((index * 53) % 29) - 14, tilt: ((index * 29) % 13) - 6 }
}

const sizeOf = (node: UmlFlowNode) => ({
  w: node.measured?.width ?? node.width ?? 0,
  h: node.measured?.height ?? node.height ?? 0,
})

const withStyle = (node: UmlFlowNode, style: Record<string, string>): CSSProperties =>
  ({ ...node.style, ...style }) as CSSProperties

/** The flow nodes as they should look at this step; the same list when nothing is being staged. */
export function stageNodes(nodes: UmlFlowNode[], view: RevealView | null): UmlFlowNode[] {
  if (view === null) return nodes
  const indexOf = new Map(view.order.map((key, index) => [key, index]))
  const arrangeStep = arrangeStepMs(view.order.length)
  return nodes.map((node): UmlFlowNode => {
    if (node.type === 'system') {
      // The boundary is computed from the use cases around it, so it only makes sense once they have landed.
      if (view.phase === 'settling') return { ...node, className: 'uml-reveal-fade' }
      return { ...node, hidden: true }
    }
    const index = indexOf.get(node.id)
    if (index === undefined) return node
    const still = { draggable: false, selectable: false, connectable: false, selected: false }
    switch (view.phase) {
      case 'waiting':
        return { ...node, ...still, className: 'uml-reveal-waiting' }
      case 'dropping':
      case 'stacked': {
        const { w, h } = sizeOf(node)
        const { dx, dy, tilt } = pileSpot(index)
        return {
          ...node,
          ...still,
          position: { x: view.center.x - w / 2 + dx, y: view.center.y - h / 2 + dy },
          zIndex: 1_000 + index,
          // Not `hidden`: an element waiting its turn must still be measured, or it would jump once it appears.
          className: index < view.shown ? 'uml-reveal-dropped' : 'uml-reveal-waiting',
          style: withStyle(node, { '--uml-pile-tilt': `${tilt}deg` }),
        }
      }
      case 'arranging':
        return {
          ...node,
          ...still,
          zIndex: 1_000 + view.order.length - index,
          className: 'uml-reveal-arranging',
          style: withStyle(node, { '--uml-reveal-delay': `${index * arrangeStep}ms` }),
        }
      case 'settling':
        return node
    }
  })
}

/** Relations stay hidden until every element has landed, then they are drawn along their path. */
export function stageEdges(edges: UmlFlowEdge[], view: RevealView | null): UmlFlowEdge[] {
  if (view === null) return edges
  if (view.phase === 'settling') return edges.map((edge) => ({ ...edge, className: 'uml-reveal-edge' }))
  return edges.map((edge) => ({ ...edge, hidden: true }))
}
