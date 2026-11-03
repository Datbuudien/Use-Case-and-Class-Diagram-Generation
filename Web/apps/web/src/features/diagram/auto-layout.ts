import { readDiagramSnapshot, writeAutoLayout } from '@uml/diagram-core'
import type * as Y from 'yjs'

export type MeasuredSizes = ReadonlyMap<string, { w: number; h: number }>

/**
 * Lays out one diagram with the sizes measured on screen (estimated for unmeasured nodes); one undo step. Relations
 * touching a node that moved lose their anchors; a boundary sized by hand keeps its frame.
 */
export async function autoLayout(doc: Y.Doc, diagramId: string, measured: MeasuredSizes): Promise<void> {
  const { estimateSize, layoutDiagram } = await import('@uml/diagram-core/layout')
  const snapshot = readDiagramSnapshot(doc, diagramId)
  const layout = await layoutDiagram(snapshot, (node) => measured.get(node.key) ?? estimateSize(node))
  writeAutoLayout(doc, diagramId, layout)
}
