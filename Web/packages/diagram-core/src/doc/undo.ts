import * as Y from 'yjs'
import { getDiagrams } from './doc-schema'
import { LOCAL_ORIGIN } from './keys'

/** Per-user undo: only changes made with LOCAL_ORIGIN are tracked, never updates coming from other clients. */
export const createUndoManager = (doc: Y.Doc): Y.UndoManager =>
  new Y.UndoManager(getDiagrams(doc), { trackedOrigins: new Set([LOCAL_ORIGIN]), captureTimeout: 400 })
