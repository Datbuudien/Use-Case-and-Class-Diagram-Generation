import { describe, expect, it } from 'vitest'
import type { Snapshot } from './api'
import { buildSnapshotTree, latestManual } from './snapshot-tree'

const at = (minute: number) => `2026-11-03T10:${String(minute).padStart(2, '0')}:00Z`

const snapshot = (id: string, minute: number, parentId: string | null, reason: Snapshot['reason'] = 'manual') => ({
  id,
  reason,
  label: id,
  note: null,
  parentId,
  head: false,
  createdBy: null,
  createdAt: at(minute),
  updatedAt: at(minute),
  jobId: null,
  diagrams: [],
})

const shape = (snapshots: Snapshot[]) =>
  buildSnapshotTree(snapshots).rows.map((row) => `${row.snapshot.id}@${row.lane}<${row.parentId ?? '-'}`)

describe('the snapshot graph', () => {
  it('draws a straight line for snapshots taken one after the other, newest on top', () => {
    const tree = buildSnapshotTree([snapshot('B', 2, 'A'), snapshot('A', 1, null)])

    expect(shape([snapshot('A', 1, null), snapshot('B', 2, 'A')])).toEqual(['B@0<A', 'A@0<-'])
    expect(tree.width).toBe(1)
  })

  it('opens a branch when a snapshot is taken after restoring an older one: A → B, restore A, C', () => {
    const snapshots = [snapshot('A', 1, null), snapshot('B', 2, 'A'), snapshot('C', 3, 'A')]
    const tree = buildSnapshotTree(snapshots)

    expect(shape(snapshots)).toEqual(['C@0<A', 'B@1<A', 'A@0<-'])
    expect(tree.width).toBe(2)
    // Both columns head for A where they enter its row, and merge into it.
    const a = tree.rows[2]!
    expect(a.above).toEqual(['A', 'A'])
    expect(a.below).toEqual([])
    // B's row: the line from C passes by in column 0 while B starts column 1.
    expect(tree.rows[1]!.above).toEqual(['A'])
    expect(tree.rows[1]!.below).toEqual(['A', 'A'])
  })

  it('reuses a column freed by a merge', () => {
    // A ─ B ─ D and A ─ C, then E after restoring B.
    const snapshots = [
      snapshot('A', 1, null),
      snapshot('B', 2, 'A'),
      snapshot('C', 3, 'A'),
      snapshot('D', 4, 'B'),
      snapshot('E', 5, 'B'),
    ]
    expect(shape(snapshots)).toEqual(['E@0<B', 'D@1<B', 'C@2<A', 'B@0<A', 'A@0<-'])
    expect(buildSnapshotTree(snapshots).width).toBe(3)
  })

  it('chains snapshots without a parent by time, and treats an unknown or newer parent the same way', () => {
    const snapshots = [
      snapshot('old1', 1, null),
      snapshot('old2', 2, null),
      snapshot('lost', 3, 'deleted-long-ago'),
      snapshot('odd', 4, 'later'),
      snapshot('later', 5, 'old1'),
    ]
    expect(shape(snapshots)).toEqual(['later@0<old1', 'odd@1<lost', 'lost@1<old2', 'old2@1<old1', 'old1@0<-'])
  })

  it('is empty for a project without snapshots', () => {
    expect(buildSnapshotTree([])).toEqual({ rows: [], width: 0 })
  })

  it('finds the newest manual snapshot, skipping the automatic ones', () => {
    const snapshots = [
      snapshot('ai', 3, 'm2', 'before_ai'),
      snapshot('m2', 2, 'm1'),
      snapshot('m1', 1, null),
      snapshot('back', 4, 'ai', 'before_restore'),
    ]
    expect(latestManual(snapshots)?.id).toBe('m2')
    expect(latestManual([snapshot('ai', 3, null, 'before_ai')])).toBeUndefined()
  })
})
