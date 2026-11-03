import { shortAccount } from '@/features/projects'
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
 * Who took a snapshot. Only account ids are known (there is no name lookup yet — the same limit as the member list),
 * so the signed-in account is "you", the service is "system" and anybody else is the first block of their id.
 */
export const snapshotAuthor = (snapshot: Pick<Snapshot, 'createdBy'>, myId: string | undefined): string => {
  if (snapshot.createdBy === null) return messages.snapshots.bySystem
  if (snapshot.createdBy === myId) return messages.snapshots.byYou
  return messages.snapshots.byAccount(shortAccount(snapshot.createdBy))
}
