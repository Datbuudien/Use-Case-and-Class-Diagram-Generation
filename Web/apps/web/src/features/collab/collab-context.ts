import type { HocuspocusProvider } from '@hocuspocus/provider'
import { createContext } from 'react'
import type * as Y from 'yjs'

export type CollabRole = 'owner' | 'editor' | 'viewer'
export type CollabStatus = 'connecting' | 'connected' | 'disconnected'

/** Same shape in local and remote mode, so the editor never knows whether a server is attached. */
export type CollabState = {
  doc: Y.Doc
  /** Network provider; always `null` in local mode. */
  provider: HocuspocusProvider | null
  role: CollabRole
  status: CollabStatus
  /** False until the server has sent the document; nothing may be written before that. */
  synced: boolean
  /** Local updates not yet acknowledged by the server. */
  unsynced: number
  /** Why the socket was refused, when it was: the project is gone or the caller is no longer a member. */
  authError: string | null
  /** Undo manager of the current user (tracks LOCAL_ORIGIN only). */
  undo: Y.UndoManager
}

export const CollabContext = createContext<CollabState | null>(null)
