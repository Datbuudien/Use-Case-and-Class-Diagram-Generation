import { HocuspocusProvider } from '@hocuspocus/provider'
import { createUndoManager, initDoc } from '@uml/diagram-core'
import { useEffect, useState, type ReactNode } from 'react'
import * as Y from 'yjs'
import { collabWsUrl } from './collab-url'
import { CollabContext, type CollabRole, type CollabState } from './collab-context'
import { createTokenSource } from './token-source'

export type CollabUser = { id: string; displayName: string }

export type CollabProviderProps = {
  projectId: string
  /**
   * `local`: an in-memory document without network provider (playground, tests).
   * `remote`: the project document on the collaboration server.
   */
  mode: 'local' | 'remote'
  /** Who to show to the other people in the document; only used in remote mode. */
  user?: CollabUser
  /** Local mode only: the role the editor should be laid out for (tests, read-only demos). */
  role?: CollabRole
  children: ReactNode
}

const INIT_ORIGIN = 'init'

type OpenDocument = { state: CollabState; close: () => void }

function openLocalDocument(projectId: string, role: CollabRole): OpenDocument {
  const doc = new Y.Doc({ guid: projectId })
  initDoc(doc, INIT_ORIGIN)
  const undo = createUndoManager(doc)
  return {
    state: { doc, provider: null, role, status: 'connected', synced: true, unsynced: 0, authError: null, undo },
    close: () => {
      undo.destroy()
      doc.destroy()
    },
  }
}

/**
 * Opens the project document on the server. Nothing is written here: an empty project is given its diagrams by the
 * collaboration service while it loads the document, because two browsers opening a new project at the same moment
 * would otherwise each create a set of tabs.
 */
function openRemoteDocument(projectId: string, update: (patch: Partial<CollabState>) => void): OpenDocument {
  const doc = new Y.Doc({ guid: projectId })
  const undo = createUndoManager(doc)
  const tokens = createTokenSource(projectId)

  const provider = new HocuspocusProvider({
    url: collabWsUrl(window.location.origin, import.meta.env.VITE_COLLAB_WS_URL),
    name: projectId,
    document: doc,
    token: tokens.token,
    // The server is the authority on what this connection may do: a readonly scope beats the role of the ticket.
    onAuthenticated: ({ scope }) =>
      update({ role: scope === 'readonly' ? 'viewer' : tokens.lastRole(), authError: null }),
    // The socket keeps retrying with a growing delay; a denial that turns out to be temporary clears itself the
    // moment the next attempt is authenticated.
    onAuthenticationFailed: ({ reason }) => update({ authError: reason }),
    onStatus: ({ status }) => update({ status }),
    // Only ever reports `true`: losing the socket does not un-sync what has already arrived, and the editor must
    // not be torn down over a network blip. Whether the connection is up is `status`, not this.
    onSynced: ({ state }) => update({ synced: state }),
    onUnsyncedChanges: ({ number }) => update({ unsynced: number }),
  })

  // The membership transaction has committed. Request a fresh ticket immediately,
  // keeping the editor read-only until the server confirms the new scope.
  provider.on('disconnect', ({ event }: { event: CloseEvent }) => {
    if (event.code !== 4000 || event.reason !== 'Membership changed') return
    update({ role: 'viewer' })
    void provider.connect()
  })

  return {
    state: {
      doc,
      provider,
      role: 'viewer',
      status: 'connecting',
      synced: false,
      unsynced: 0,
      authError: null,
      undo,
    },
    close: () => {
      undo.destroy()
      // Destroying the provider takes down the socket and clears this client's presence, but leaves the document.
      provider.destroy()
      doc.destroy()
    },
  }
}

/** Owns the project document for its subtree and destroys it on unmount. */
export function CollabProvider({ projectId, mode, user, role = 'editor', children }: CollabProviderProps) {
  const [state, setState] = useState<CollabState | null>(null)

  useEffect(() => {
    // A provider destroyed by StrictMode's remount can still report a status; its patch must not land on the
    // document that replaced it, so every patch names the document it belongs to.
    const own: { doc: Y.Doc | null } = { doc: null }
    const patch = (values: Partial<CollabState>) =>
      setState((current) => (current && current.doc === own.doc ? { ...current, ...values } : current))
    const opened = mode === 'remote' ? openRemoteDocument(projectId, patch) : openLocalDocument(projectId, role)
    own.doc = opened.state.doc
    // The document is an external resource bound to this mount (and re-created by StrictMode's remount).
    // eslint-disable-next-line react-hooks/set-state-in-effect
    setState(opened.state)
    return () => opened.close()
  }, [projectId, mode, role])

  const provider = state?.provider
  const userId = user?.id
  const displayName = user?.displayName

  useEffect(() => {
    if (!provider || !userId) return
    // Colours are derived from the account id on the reading side, so nothing about appearance is sent.
    provider.setAwarenessField('user', { id: userId, name: displayName ?? '' })
  }, [provider, userId, displayName])

  if (!state || state.doc.guid !== projectId) return null
  return <CollabContext.Provider value={state}>{children}</CollabContext.Provider>
}
