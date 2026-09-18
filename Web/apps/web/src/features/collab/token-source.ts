import { fetchCollabToken } from '@/features/projects/api'
import type { CollabRole } from './collab-context'

export type TokenSource = {
  /** Handed to the provider, which calls it again on every (re)connect. */
  token: () => Promise<string>
  /** Role of the last ticket that was minted; `viewer` until the first one arrives. */
  lastRole: () => CollabRole
}

/**
 * Tickets for the collaboration socket. The role is remembered from the answer so the editor can be laid out before
 * the server has confirmed the scope, and it is re-read on every reconnect: someone downgraded to viewer while the
 * tab was asleep comes back as a viewer.
 *
 * <p>Starts at `viewer`, the role that can do the least: guessing high would briefly offer edits that the server
 * would then reject.
 */
export function createTokenSource(projectId: string): TokenSource {
  let role: CollabRole = 'viewer'
  return {
    token: async () => {
      const issued = await fetchCollabToken(projectId)
      role = issued.role
      return issued.token
    },
    lastRole: () => role,
  }
}
