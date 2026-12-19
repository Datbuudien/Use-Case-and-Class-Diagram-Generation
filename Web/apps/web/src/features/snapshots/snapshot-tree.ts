import type { Snapshot } from './api'

/**
 * One row of the snapshot graph, newest first. `lanes` are the columns the graph is drawn in: `above[i]` is the id of
 * the snapshot that the line in column i is heading for where it enters this row (null when the column is empty),
 * `below[i]` the same where it leaves.
 */
export type TreeRow = {
  snapshot: Snapshot
  /** The parent as drawn: the recorded one, or the snapshot before it in time when none is recorded or known. */
  parentId: string | null
  lane: number
  above: (string | null)[]
  below: (string | null)[]
}

export type SnapshotTree = { rows: TreeRow[]; width: number }

const byTime = (a: Snapshot, b: Snapshot) =>
  a.createdAt === b.createdAt ? a.id.localeCompare(b.id) : a.createdAt.localeCompare(b.createdAt)

/**
 * Lays the snapshots of a project out as a vertical graph, newest at the top, the way `git log --graph` does: a
 * snapshot sits in the column of a line coming down to it, and a snapshot nobody above it descends from opens a new
 * column — a branch. Several lines heading for the same snapshot merge into it.
 *
 * <p>Snapshots taken before the tree existed have no parent; they hang under the snapshot before them in time, so an
 * old project reads as one straight line instead of a row of disconnected dots. The same goes for a parent that is
 * not in the list. A parent that would make a cycle (which the services never write) is dropped for the same reason.
 */
export function buildSnapshotTree(snapshots: readonly Snapshot[]): SnapshotTree {
  const ordered = [...snapshots].sort(byTime)
  const ids = new Set(ordered.map((snapshot) => snapshot.id))
  const position = new Map(ordered.map((snapshot, index) => [snapshot.id, index]))

  const parentOf = new Map<string, string | null>()
  ordered.forEach((snapshot, index) => {
    const recorded = snapshot.parentId
    // A parent must be older; anything else is treated as unknown and falls back to the order in time.
    const usable = recorded !== null && ids.has(recorded) && position.get(recorded)! < index
    parentOf.set(snapshot.id, usable ? recorded : (ordered[index - 1]?.id ?? null))
  })

  const lanes: (string | null)[] = []
  const rows: TreeRow[] = []
  let width = 0
  for (const snapshot of ordered.reverse()) {
    const above = [...lanes]
    const waiting = lanes.flatMap((id, index) => (id === snapshot.id ? [index] : []))
    let lane = waiting[0] ?? lanes.indexOf(null)
    if (lane === -1) lane = lanes.length
    for (const index of waiting) lanes[index] = null
    lanes[lane] = parentOf.get(snapshot.id) ?? null
    while (lanes.length > 0 && lanes[lanes.length - 1] === null) lanes.pop()
    width = Math.max(width, above.length, lane + 1)
    rows.push({ snapshot, parentId: parentOf.get(snapshot.id) ?? null, lane, above, below: [...lanes] })
  }
  return { rows, width }
}

/**
 * The snapshots people saved: the ones the platform takes before every AI run are left out (the AI panel undoes a run
 * with them, the list does not need them). A kept snapshot whose parent is left out hangs under the nearest kept
 * ancestor, and the "you are here" mark of a left-out head moves up to that ancestor too.
 */
export function savedByPeople(snapshots: readonly Snapshot[]): Snapshot[] {
  const byId = new Map(snapshots.map((snapshot) => [snapshot.id, snapshot]))
  const hidden = (snapshot: Snapshot) => snapshot.reason === 'before_ai'
  /** The nearest ancestor that is shown, or null; an unknown parent or a cycle ends the walk. */
  const shownAncestor = (snapshot: Snapshot): string | null => {
    const seen = new Set<string>([snapshot.id])
    let parentId = snapshot.parentId
    while (parentId !== null && !seen.has(parentId)) {
      const parent = byId.get(parentId)
      if (!parent) return parentId
      if (!hidden(parent)) return parent.id
      seen.add(parentId)
      parentId = parent.parentId
    }
    return null
  }
  const hiddenHead = snapshots.find((snapshot) => snapshot.head && hidden(snapshot))
  const headId = hiddenHead ? shownAncestor(hiddenHead) : null
  return snapshots
    .filter((snapshot) => !hidden(snapshot))
    .map((snapshot) => {
      const parentId =
        snapshot.parentId !== null && byId.has(snapshot.parentId) ? shownAncestor(snapshot) : snapshot.parentId
      const head = snapshot.head || snapshot.id === headId
      return parentId === snapshot.parentId && head === snapshot.head ? snapshot : { ...snapshot, parentId, head }
    })
}

/** The newest manual snapshot: the only one that may be overwritten. */
export const latestManual = (snapshots: readonly Snapshot[]): Snapshot | undefined =>
  [...snapshots]
    .sort(byTime)
    .reverse()
    .find((snapshot) => snapshot.reason === 'manual')
