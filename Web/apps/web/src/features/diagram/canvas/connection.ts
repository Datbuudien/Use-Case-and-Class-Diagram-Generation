// Which relation a drag-to-connect creates. Legality always comes from RELATION_RULES (through diagram-core):
// the UI never decides on its own which endpoint kinds may be joined.
import { connect, DiagramError, relationTypesBetween, type RelationType } from '@uml/diagram-core'
import type * as Y from 'yjs'
import type { RelationTool } from '../editor-store'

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
): ConnectOutcome {
  const plan = planConnection(doc, diagramId, source, target, tool)
  if (!plan.ok) return { status: 'rejected', plan }
  if (plan.type === 'extend') return { status: 'needs-condition' }
  return { status: 'created', edgeKey: connect(doc, diagramId, source, target, { type: plan.type }) }
}
