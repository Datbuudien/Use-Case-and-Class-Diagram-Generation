// Which relation a drag-to-connect creates. Legality always comes from RELATION_RULES (through diagram-core):
// the UI never decides on its own which endpoint kinds may be joined.
import { connect, DiagramError, relationTypesBetween, type RelationType } from '@uml/diagram-core'
import type * as Y from 'yjs'
import type { RelationTool } from '../editor-store'
import {
  anchorAt,
  contains,
  DROP_PIN_DEPTH,
  outlineDepth,
  SIDE_ANCHORS,
  type Box,
  type Outline,
  type Point,
} from './geometry'

/** Where the anchor of a new relation sits on the node it was dragged from / dropped on. */
export type NewEdgeAnchors = { fromAnchor?: number; toAnchor?: number }

export type ConnectionPlan =
  { ok: true; type: RelationType } | { ok: false; reason: 'self' | 'not-allowed' | 'tool-not-allowed' }

export function planConnection(
  doc: Y.Doc,
  diagramId: string,
  source: string | null | undefined,
  target: string | null | undefined,
  tool: RelationTool,
): ConnectionPlan {
  if (!source || !target) return { ok: false, reason: 'not-allowed' }
  if (source === target) return { ok: false, reason: 'self' }
  let allowed: RelationType[]
  try {
    allowed = relationTypesBetween(doc, diagramId, source, target)
  } catch (error) {
    // The system boundary and deleted nodes cannot be connected.
    if (error instanceof DiagramError) return { ok: false, reason: 'not-allowed' }
    throw error
  }
  if (allowed.length === 0) return { ok: false, reason: 'not-allowed' }
  if (tool === 'auto') return { ok: true, type: allowed[0] as RelationType }
  return allowed.includes(tool) ? { ok: true, type: tool } : { ok: false, reason: 'tool-not-allowed' }
}

export type ConnectOutcome =
  | { status: 'created'; edgeKey: string }
  | { status: 'needs-condition' }
  | { status: 'rejected'; plan: Extract<ConnectionPlan, { ok: false }> }

/**
 * Creates the planned relation. `extend` needs a condition from the user first, so it is not created here.
 * diagram-core stores the canonical direction (use-case association actor → use case).
 */
export function connectNodes(
  doc: Y.Doc,
  diagramId: string,
  source: string,
  target: string,
  tool: RelationTool,
  anchors: NewEdgeAnchors = {},
): ConnectOutcome {
  const plan = planConnection(doc, diagramId, source, target, tool)
  if (!plan.ok) return { status: 'rejected', plan }
  if (plan.type === 'extend') return { status: 'needs-condition' }
  return { status: 'created', edgeKey: connect(doc, diagramId, source, target, { type: plan.type, ...anchors }) }
}

/** A node as a drop target: its key, box on the canvas and outline. */
export type DropCandidate = { key: string; box: Box; outline: Outline }

/** How far outside a node a drop still lands on it (the outline is thin, a pointer is not). */
const DROP_MARGIN = 8

/**
 * The node a relation is dropped on: the top-most node under the pointer (later in `candidates` = drawn above),
 * never the node it starts from. Dropping anywhere on a node's body connects, not only on one of its handles.
 */
export function nodeUnder(
  candidates: readonly DropCandidate[],
  point: Point,
  source: string,
): DropCandidate | undefined {
  for (let index = candidates.length - 1; index >= 0; index -= 1) {
    const candidate = candidates[index] as DropCandidate
    if (candidate.key !== source && contains(candidate.box, point, DROP_MARGIN)) return candidate
  }
  return undefined
}

/**
 * Anchors of a relation drawn by hand: the side of the handle it started from, and the outline place nearest to where
 * it was dropped. A drop deep inside the target leaves that end floating — the person aimed at the node, not a place.
 */
export function dropAnchors(side: keyof typeof SIDE_ANCHORS | null | undefined, target: DropCandidate, point: Point) {
  const anchors: NewEdgeAnchors = {}
  if (side) anchors.fromAnchor = SIDE_ANCHORS[side]
  if (outlineDepth(target.box, target.outline, point) >= DROP_PIN_DEPTH) {
    anchors.toAnchor = anchorAt(target.box, target.outline, point)
  }
  return anchors
}
