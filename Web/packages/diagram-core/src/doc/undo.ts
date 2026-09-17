import * as Y from 'yjs'
import { getDiagrams } from './doc-schema'
import { LOCAL_ORIGIN } from './keys'

/**
 * Per-user undo: only changes made with LOCAL_ORIGIN are tracked, never updates coming from other clients.
 * Every command is already one transaction, so nothing is merged by time (`captureTimeout: 0`): two commands made
 * in quick succession (add then rename) stay two undo steps.
 */
export const createUndoManager = (doc: Y.Doc): Y.UndoManager =>
  new Y.UndoManager(getDiagrams(doc), { trackedOrigins: new Set([LOCAL_ORIGIN]), captureTimeout: 0 })
