import { readDiagramSnapshot, type LayoutInput } from '@uml/diagram-core'
import { estimateSize, layoutDiagram } from '@uml/diagram-core/layout'
import type * as Y from 'yjs'

/**
 * Positions for the nodes of a diagram that have none.
 *
 * <p>The model never produces coordinates — the IR has no layout at all — so everything it adds arrives without a
 * position and would pile up in the corner. This runs the same ELK code as the editor's "Auto layout" button
 * (decision Q3), on the server, because the diagram has to look laid out for everybody, including people whose tab
 * is closed when the AI writes.
 *
 * <p>Nodes that already have a position keep it: someone who arranged their diagram by hand should not find it
 * rearranged because the AI added one class. Returns an empty object when there is nothing to place, so the caller
 * can skip the write.
 */
export async function layoutMissingNodes(doc: Y.Doc, diagramId: string): Promise<LayoutInput> {
  const snapshot = readDiagramSnapshot(doc, diagramId)
  const missing = snapshot.nodes.filter((node) => snapshot.layout[node.key] === undefined)
  if (missing.length === 0) return {}

  // ELK lays out the whole diagram, which is what makes the new nodes land in sensible relation to the old ones;
  // only the positions of the nodes that had none are kept.
  const placed = await layoutDiagram(snapshot, estimateSize)
  return Object.fromEntries(missing.flatMap((node) => (placed[node.key] ? [[node.key, placed[node.key]!]] : [])))
}
