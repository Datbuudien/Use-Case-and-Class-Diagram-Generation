// Layout that is not a node position: where a relation is pinned on the outline of its nodes, and the size a user
// gave the system boundary. Both live in the diagram's `layout` map next to the positions, so they are never part of
// the IR (nor of anything exported from it) and reach every client like any other layout change.
//   layout[edgeKey]    { [nodeKey]: t }   t ∈ [0, 1): place along that node's outline (apps/web canvas/geometry.ts)
//   layout[systemKey]  { x, y, w, h }     custom boundary frame; no entry = the frame fits the use cases
// Anchors are keyed by the NODE they sit on, not by "from"/"to": reversing a relation, or an AI edit that moves one of
// its ends to another node, can never leave an anchor on the wrong node — an anchor whose node is no longer an end of
// the edge is simply not read (snapshot.ts) and is dropped by the next write.
import * as Y from 'yjs'
import { getDiagram, readNumber, readString, type DiagramParts, type YRecord } from '../doc-schema'
import { DiagramError } from '../errors'
import { LOCAL_ORIGIN } from '../keys'
import type { LayoutEntry } from '../snapshot'
import { writeLayout, type LayoutInput } from './layout'

/** Pin (`number`), unpin (`null`) or leave as is (`undefined`) each end of a relation. */
export type AnchorPatch = { from?: number | null; to?: number | null }

export type BoundaryFrame = { x: number; y: number; w: number; h: number }

/** Smallest custom boundary: room for its title. */
export const MIN_FRAME = { w: 120, h: 80 }

/** Fraction of the outline, wrapped into [0, 1) and rounded so updates stay small. */
export const normalizeAnchor = (t: number): number => {
  const wrapped = ((t % 1) + 1) % 1
  const rounded = Math.round(wrapped * 10_000) / 10_000
  return rounded >= 1 ? 0 : rounded
}

function endsOf(parts: DiagramParts, edgeKey: string): { from: string; to: string } {
  const edge = parts.edges.get(edgeKey)
  if (!edge) throw new DiagramError('element-not-found', `edge ${edgeKey} not found`)
  return { from: readString(edge, 'from') ?? '', to: readString(edge, 'to') ?? '' }
}

/**
 * Writes the anchors of one edge (inside a transaction). Entries for nodes that are no longer an end are dropped and
 * an edge left without anchors loses its entry, so a floating edge has nothing in `layout`.
 */
export function writeAnchors(parts: DiagramParts, edgeKey: string, patch: AnchorPatch): void {
  const { from, to } = endsOf(parts, edgeKey)
  const existing = parts.layout.get(edgeKey)
  const next = new Map<string, number>()
  for (const [node, value] of [
    [from, patch.from],
    [to, patch.to],
  ] as const) {
    if (value === null) continue
    const kept = value === undefined && existing ? readNumber(existing, node) : value
    if (kept !== undefined) next.set(node, normalizeAnchor(kept))
  }
  if (next.size === 0) {
    if (existing) parts.layout.delete(edgeKey)
    return
  }
  let item: YRecord | undefined = existing
  if (!item) {
    item = new Y.Map<unknown>()
    parts.layout.set(edgeKey, item)
  }
  for (const field of [...item.keys()]) if (!next.has(field)) item.delete(field)
  for (const [node, value] of next) if (item.get(node) !== value) item.set(node, value)
}

const checkAnchor = (value: number | null | undefined) => {
  if (typeof value === 'number' && !Number.isFinite(value)) throw new RangeError('an anchor must be a finite number')
}

/** Pins or unpins the ends of a relation; one undo step. */
export function setEdgeAnchors(
  doc: Y.Doc,
  diagramId: string,
  edgeKey: string,
  patch: AnchorPatch,
  origin: unknown = LOCAL_ORIGIN,
): void {
  const parts = getDiagram(doc, diagramId)
  endsOf(parts, edgeKey)
  checkAnchor(patch.from)
  checkAnchor(patch.to)
  doc.transact(() => writeAnchors(parts, edgeKey, patch), origin)
}

/** Back to a floating edge at both ends ("Automatic"). */
export const unpinEdge = (doc: Y.Doc, diagramId: string, edgeKey: string, origin: unknown = LOCAL_ORIGIN): void =>
  setEdgeAnchors(doc, diagramId, edgeKey, { from: null, to: null }, origin)

/**
 * Replaces every anchor of a diagram (snapshot restore): edges missing from `anchors` become floating. Keys of edges
 * that do not exist are ignored.
 */
export function replaceAnchors(
  doc: Y.Doc,
  diagramId: string,
  anchors: Readonly<Record<string, { from?: number; to?: number }>>,
  origin: unknown = LOCAL_ORIGIN,
): void {
  const parts = getDiagram(doc, diagramId)
  doc.transact(() => {
    parts.edges.forEach((_edge, key) => {
      const wanted = anchors[key]
      writeAnchors(parts, key, { from: wanted?.from ?? null, to: wanted?.to ?? null })
    })
  }, origin)
}

/**
 * Writes positions computed by auto layout and unpins the relations that touch a node it moved: an anchor chosen for
 * the old arrangement rarely suits the new one, while relations between nodes that stayed keep theirs. One undo step.
 */
export function writeAutoLayout(
  doc: Y.Doc,
  diagramId: string,
  layout: LayoutInput,
  origin: unknown = LOCAL_ORIGIN,
): void {
  const parts = getDiagram(doc, diagramId)
  const moved = new Set(
    Object.entries(layout)
      .filter(([key, entry]) => {
        const stored = parts.layout.get(key)
        return (
          parts.nodes.has(key) &&
          (!stored ||
            readNumber(stored, 'x') !== Math.round(entry.x) ||
            readNumber(stored, 'y') !== Math.round(entry.y))
        )
      })
      .map(([key]) => key),
  )
  doc.transact(() => {
    writeLayout(doc, diagramId, layout, origin)
    parts.edges.forEach((edge, key) => {
      const touches = moved.has(readString(edge, 'from') ?? '') || moved.has(readString(edge, 'to') ?? '')
      if (touches && parts.layout.has(key)) parts.layout.delete(key)
    })
  }, origin)
}

const systemKeyOf = (parts: DiagramParts): string | undefined => {
  let found: string | undefined
  parts.nodes.forEach((node, key) => {
    if (found === undefined && readString(node, 'nodeType') === 'system') found = key
  })
  return found
}

/**
 * Gives the system boundary a size of its own (`frame`) or makes it fit the use cases again (`null`). Only a use case
 * diagram has a boundary. One undo step.
 */
export function setBoundaryFrame(
  doc: Y.Doc,
  diagramId: string,
  frame: BoundaryFrame | null,
  origin: unknown = LOCAL_ORIGIN,
): void {
  const parts = getDiagram(doc, diagramId, 'usecase')
  const key = systemKeyOf(parts)
  if (!key) throw new DiagramError('element-not-found', `diagram ${diagramId} has no system boundary`)
  if (frame && ![frame.x, frame.y, frame.w, frame.h].every(Number.isFinite)) {
    throw new RangeError('a boundary frame needs finite coordinates')
  }
  doc.transact(() => {
    if (!frame) {
      if (parts.layout.has(key)) parts.layout.delete(key)
      return
    }
    const entry: LayoutEntry = {
      x: frame.x,
      y: frame.y,
      w: Math.max(MIN_FRAME.w, frame.w),
      h: Math.max(MIN_FRAME.h, frame.h),
    }
    writeLayout(doc, diagramId, { [key]: entry }, origin)
  }, origin)
}
