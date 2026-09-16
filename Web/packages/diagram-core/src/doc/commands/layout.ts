import * as Y from 'yjs'
import { getDiagram, type YRecord } from '../doc-schema'
import { LOCAL_ORIGIN } from '../keys'
import type { LayoutEntry } from '../snapshot'

export type LayoutInput = Record<string, LayoutEntry>

/**
 * Writes node positions (drag stop, auto layout). Values are rounded so updates stay small; keys of nodes that no
 * longer exist are ignored. The browser passes LOCAL_ORIGIN (one undo step); the collab service passes its own origin.
 */
export function writeLayout(doc: Y.Doc, diagramId: string, layout: LayoutInput, origin: unknown = LOCAL_ORIGIN): void {
  const parts = getDiagram(doc, diagramId)
  doc.transact(() => {
    for (const [key, entry] of Object.entries(layout)) {
      if (!parts.nodes.has(key)) continue
      let item = parts.layout.get(key)
      if (!item) {
        item = new Y.Map<unknown>()
        parts.layout.set(key, item)
      }
      for (const field of ['x', 'y', 'w', 'h'] as const) writeCoordinate(item, field, entry[field])
    }
  }, origin)
}

const writeCoordinate = (item: YRecord, field: string, value: number | undefined) => {
  if (value === undefined || !Number.isFinite(value)) return
  const rounded = Math.round(value)
  if (item.get(field) !== rounded) item.set(field, rounded)
}
