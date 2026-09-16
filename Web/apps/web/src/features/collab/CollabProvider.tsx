import { createUndoManager, initDoc } from '@uml/diagram-core'
import { useEffect, useState, type ReactNode } from 'react'
import * as Y from 'yjs'
import { CollabContext, type CollabState } from './collab-context'

export type CollabProviderProps = {
  projectId: string
  /** `local`: an in-memory document without network provider (playground, tests). */
  mode: 'local'
  children: ReactNode
}

const INIT_ORIGIN = 'init'

function openLocalDocument(projectId: string): CollabState {
  const doc = new Y.Doc({ guid: projectId })
  initDoc(doc, INIT_ORIGIN)
  return {
    doc,
    provider: null,
    role: 'editor',
    status: 'connected',
    synced: true,
    unsynced: 0,
    undo: createUndoManager(doc),
  }
}

/** Owns the project document for its subtree and destroys it on unmount. */
export function CollabProvider({ projectId, mode, children }: CollabProviderProps) {
  const [state, setState] = useState<CollabState | null>(null)

  useEffect(() => {
    const opened = openLocalDocument(projectId)
    // The document is an external resource bound to this mount (and re-created by StrictMode's remount).
    // eslint-disable-next-line react-hooks/set-state-in-effect
    setState(opened)
    return () => {
      opened.undo.destroy()
      opened.doc.destroy()
    }
  }, [projectId, mode])

  if (!state || state.doc.guid !== projectId) return null
  return <CollabContext.Provider value={state}>{children}</CollabContext.Provider>
}
