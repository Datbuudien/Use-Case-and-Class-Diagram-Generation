import { createDiagram, listDiagrams } from '@uml/diagram-core'
import type * as Y from 'yjs'
import { messages } from '@/messages/vi'

/** Not LOCAL_ORIGIN: the default tabs are not an undoable user action. */
export const SEED_ORIGIN = 'seed'

/** Gives an empty document one Use Case and one Class tab. */
export function ensureDefaultDiagrams(doc: Y.Doc): void {
  if (listDiagrams(doc).length > 0) return
  doc.transact(() => {
    createDiagram(doc, { type: 'usecase', name: messages.diagram.defaultUseCaseName }, SEED_ORIGIN)
    createDiagram(doc, { type: 'class', name: messages.diagram.defaultClassName }, SEED_ORIGIN)
  }, SEED_ORIGIN)
}
