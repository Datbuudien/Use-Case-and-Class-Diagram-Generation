import { accountName } from '@/features/projects'
import { messages } from '@/messages'
import { formatTime } from '@/shared/lib/format-date'
import type { Snapshot } from './api'

/**
 * The name a snapshot is shown under: the one somebody gave it, or one made of its reason and its time. The services
 * leave automatic snapshots unnamed on purpose — a name written there would be in one language and in the server's
 * time zone, while this one is in the reader's.
 */
export const snapshotName = (snapshot: Pick<Snapshot, 'label' | 'reason' | 'createdAt'>): string =>
  snapshot.label ?? messages.snapshots.autoName[snapshot.reason](formatTime(snapshot.createdAt))

/** A name to start from when saving now: edited or kept, it saves a person from typing one every time. */
export const suggestedName = (reason: 'manual' | 'before_restore', now = Date.now()): string =>
  messages.snapshots.autoName[reason](formatTime(now))

/**
 * Who took a snapshot: "you" for the signed-in account, "system" for the service, and anybody else by email (the
 * members of the project, as the project service names them), or the first block of their id when it is unknown.
 */
export const snapshotAuthor = (
  snapshot: Pick<Snapshot, 'createdBy'>,
  myId: string | undefined,
  emails: ReadonlyMap<string, string> = new Map(),
): string => {
  if (snapshot.createdBy === null) return messages.snapshots.bySystem
  if (snapshot.createdBy === myId) return messages.snapshots.byYou
  return messages.snapshots.byAccount(accountName(snapshot.createdBy, emails))
}
