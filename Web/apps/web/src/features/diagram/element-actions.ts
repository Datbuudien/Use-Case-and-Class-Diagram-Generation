// Multi-step UI actions on document elements, shared by the canvas, the context menu and the inspector.
import {
  changeRelationType,
  deleteElements,
  readDiagramSnapshot,
  type EdgeSnapshot,
  type RelationType,
} from '@uml/diagram-core'
import { toast } from 'sonner'
import type * as Y from 'yjs'
import { messages } from '@/messages/vi'
import { runAction } from './actions'
import type { ConditionRequest } from './editor-store'

/** Deletes elements in one undo step and explains when a derived enum dependency comes straight back. */
export function deleteSelection(doc: Y.Doc, diagramId: string, keys: readonly string[]): void {
  if (keys.length === 0) return
  if (runAction(() => deleteElements(doc, diagramId, keys)) === undefined) return
  const edges = new Set(readDiagramSnapshot(doc, diagramId).edges.map((edge) => edge.key))
  if (keys.some((key) => edges.has(key))) toast.info(messages.inspector.derivedDependencyKept)
}

/** Changes the type of a relation; switching to `extend` first asks the user for its condition. */
export function changeEdgeType(
  doc: Y.Doc,
  diagramId: string,
  edge: EdgeSnapshot,
  type: RelationType,
  requestCondition: (request: ConditionRequest) => void,
): void {
  if (type === edge.type) return
  if (type === 'extend') {
    requestCondition({ kind: 'change', diagramId, edgeKey: edge.key })
    return
  }
  runAction(() => changeRelationType(doc, diagramId, edge.key, type))
}
