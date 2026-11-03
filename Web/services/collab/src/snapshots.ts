import { randomUUID } from 'node:crypto'
import type pg from 'pg'
import * as Y from 'yjs'
import type { Db } from './db'
import { buildSnapshot, type DocumentSnapshot } from './document'

/** Why a snapshot exists. `before_ai` is taken by the service; `manual` and `before_restore` are asked for. */
export type SnapshotReason = 'manual' | 'before_ai' | 'before_restore'

export const LABEL_MAX = 80
export const NOTE_MAX = 500

export type SnapshotSummary = {
  id: string
  reason: SnapshotReason
  /** Null until somebody names it: the service does not name the snapshots it takes (see 003_snapshot_meta.sql). */
  label: string | null
  note: string | null
  /** The snapshot the document stood on when this one was taken; null only for the first of a project. */
  parentId: string | null
  /** Whether the live document stands on this snapshot now: the last one restored, or the last one taken. */
  head: boolean
  createdBy: string | null
  createdAt: string
  updatedAt: string
  jobId: string | null
  /** Names of the diagrams as they were, so a person can tell one snapshot from another without restoring it. */
  diagrams: { id: string; type: string; name: string }[]
}

export type Snapshot = SnapshotSummary & { state: Uint8Array; ir: DocumentSnapshot }

export type SnapshotRequest = {
  reason: SnapshotReason
  userId?: string | null
  jobId?: string | null
  label?: string | null
  note?: string | null
}

export type SnapshotText = { label: string; note?: string | null }

/** Overwriting is refused for anything but the newest manual snapshot; `code` says which rule it broke. */
export class SnapshotConflict extends Error {
  constructor(
    readonly code: 'snapshot-not-overwritable' | 'snapshot-not-latest',
    message: string,
  ) {
    super(message)
    this.name = 'SnapshotConflict'
  }
}

export class SnapshotNotFound extends Error {
  constructor(snapshotId: string) {
    super(`snapshot ${snapshotId} does not belong to this project`)
    this.name = 'SnapshotNotFound'
  }
}

type Row = {
  id: string
  reason: SnapshotReason
  label: string | null
  note: string | null
  parent_id: string | null
  head: boolean
  created_by: string | null
  created_at: Date
  updated_at: Date
  job_id: string | null
  ir_json: DocumentSnapshot
}

const SUMMARY_COLUMNS = `s.id, s.reason, s.label, s.note, s.parent_id, s.created_by, s.created_at, s.updated_at, s.job_id,
  s.ir_json, (h.snapshot_id IS NOT NULL) AS head`

const FROM_SNAPSHOTS = `collab.snapshots AS s
  LEFT JOIN collab.snapshot_heads AS h ON h.project_id = s.project_id AND h.snapshot_id = s.id`

const summaryOf = (row: Row): SnapshotSummary => ({
  id: row.id,
  reason: row.reason,
  label: row.label,
  note: row.note,
  parentId: row.parent_id,
  head: row.head,
  createdBy: row.created_by,
  createdAt: row.created_at.toISOString(),
  updatedAt: row.updated_at.toISOString(),
  jobId: row.job_id,
  diagrams: (row.ir_json.diagrams ?? []).map((diagram) => ({ id: diagram.id, type: diagram.type, name: diagram.name })),
})

/** A blank note is no note: the column holds null rather than an empty string. */
const noteOf = (note: string | null | undefined) => (note?.trim() ? note.trim() : null)

/**
 * Runs `work` in a transaction that holds the snapshot lock of one project. Taking a snapshot reads the head and
 * moves it; two of them at once must not both hang under the same head and leave one of them as the head by chance.
 */
async function withProjectLock<T>(db: Db, projectId: string, work: (client: pg.PoolClient) => Promise<T>): Promise<T> {
  const client = await db.connect()
  try {
    await client.query('BEGIN')
    await client.query(`SELECT pg_advisory_xact_lock(hashtextextended('snapshots:' || $1, 0))`, [projectId])
    const result = await work(client)
    await client.query('COMMIT')
    return result
  } catch (error) {
    await client.query('ROLLBACK')
    throw error
  } finally {
    client.release()
  }
}

/** The snapshot a new one hangs under: the head, or — for a project that has none yet — the newest snapshot. */
async function currentHead(client: pg.PoolClient, projectId: string): Promise<string | null> {
  const result = await client.query<{ id: string }>(
    `SELECT COALESCE(
       (SELECT snapshot_id FROM collab.snapshot_heads WHERE project_id = $1),
       (SELECT id FROM collab.snapshots WHERE project_id = $1 ORDER BY created_at DESC, id DESC LIMIT 1)
     ) AS id`,
    [projectId],
  )
  return result.rows[0]?.id ?? null
}

async function moveHead(client: pg.PoolClient | Db, projectId: string, snapshotId: string): Promise<void> {
  await client.query(
    `INSERT INTO collab.snapshot_heads (project_id, snapshot_id) VALUES ($1, $2)
     ON CONFLICT (project_id) DO UPDATE SET snapshot_id = EXCLUDED.snapshot_id, updated_at = now()`,
    [projectId, snapshotId],
  )
}

async function summaryById(client: pg.PoolClient | Db, projectId: string, snapshotId: string) {
  const result = await client.query<Row>(
    `SELECT ${SUMMARY_COLUMNS} FROM ${FROM_SNAPSHOTS} WHERE s.project_id = $1 AND s.id = $2`,
    [projectId, snapshotId],
  )
  const row = result.rows[0]
  if (!row) throw new SnapshotNotFound(snapshotId)
  return summaryOf(row)
}

/**
 * Stores the document as it is right now, as a child of the snapshot the document stands on, and makes it the new
 * head. Both forms are kept: the Yjs state, which a restore is computed from, and the IR, which is what a person is
 * shown when choosing a snapshot — and what stays readable if the Yjs format ever moves on.
 */
export async function createSnapshot(
  db: Db,
  projectId: string,
  doc: Y.Doc,
  request: SnapshotRequest,
): Promise<SnapshotSummary> {
  const id = randomUUID()
  const state = Y.encodeStateAsUpdate(doc)
  const ir = buildSnapshot(doc, projectId)
  return withProjectLock(db, projectId, async (client) => {
    const parentId = await currentHead(client, projectId)
    await client.query(
      `INSERT INTO collab.snapshots (id, project_id, reason, label, note, parent_id, created_by, job_id, state, ir_json)
       VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10)`,
      [
        id,
        projectId,
        request.reason,
        request.label?.trim() || null,
        noteOf(request.note),
        parentId,
        request.userId ?? null,
        request.jobId ?? null,
        Buffer.from(state),
        JSON.stringify(ir),
      ],
    )
    await moveHead(client, projectId, id)
    return summaryById(client, projectId, id)
  })
}

/**
 * Replaces the content of the newest manual snapshot with the document as it is now, keeping its id and its place in
 * the tree. Only that one: an automatic snapshot is the way back from an AI turn or a restore (KI-004) and must stay
 * what it was, and an older manual one is what somebody may still want to go back to. The caller names the snapshot
 * it confirmed, so a snapshot taken by somebody else in the meantime is not overwritten in its place.
 */
export async function overwriteSnapshot(
  db: Db,
  projectId: string,
  snapshotId: string,
  doc: Y.Doc,
  text: { label?: string | null; note?: string | null },
): Promise<SnapshotSummary> {
  const state = Y.encodeStateAsUpdate(doc)
  const ir = buildSnapshot(doc, projectId)
  return withProjectLock(db, projectId, async (client) => {
    const target = await summaryById(client, projectId, snapshotId)
    if (target.reason !== 'manual') {
      throw new SnapshotConflict('snapshot-not-overwritable', `a ${target.reason} snapshot is never overwritten`)
    }
    const newest = await client.query<{ id: string }>(
      `SELECT id FROM collab.snapshots WHERE project_id = $1 AND reason = 'manual'
       ORDER BY created_at DESC, id DESC LIMIT 1`,
      [projectId],
    )
    if (newest.rows[0]?.id !== snapshotId) {
      throw new SnapshotConflict('snapshot-not-latest', 'only the newest manual snapshot can be overwritten')
    }
    await client.query(
      `UPDATE collab.snapshots
       SET state = $3, ir_json = $4, label = COALESCE($5, label), note = CASE WHEN $6 THEN $7 ELSE note END,
           updated_at = now()
       WHERE project_id = $1 AND id = $2`,
      [
        projectId,
        snapshotId,
        Buffer.from(state),
        JSON.stringify(ir),
        text.label?.trim() || null,
        text.note !== undefined,
        noteOf(text.note),
      ],
    )
    await moveHead(client, projectId, snapshotId)
    return summaryById(client, projectId, snapshotId)
  })
}

/** Names any snapshot, an automatic one included. The content is not touched, so neither is `updated_at`. */
export async function renameSnapshot(
  db: Db,
  projectId: string,
  snapshotId: string,
  text: SnapshotText,
): Promise<SnapshotSummary> {
  const result = await db.query(
    `UPDATE collab.snapshots SET label = $3, note = CASE WHEN $4 THEN $5 ELSE note END
     WHERE project_id = $1 AND id = $2`,
    [projectId, snapshotId, text.label.trim(), text.note !== undefined, noteOf(text.note)],
  )
  if (result.rowCount === 0) throw new SnapshotNotFound(snapshotId)
  return summaryById(db, projectId, snapshotId)
}

/** Records that the live document now descends from this snapshot, after it has been restored. */
export async function markHead(db: Db, projectId: string, snapshotId: string): Promise<void> {
  await moveHead(db, projectId, snapshotId)
}

/** Newest first, without the payloads: a list of a hundred snapshots should not carry a hundred documents. */
export async function listSnapshots(db: Db, projectId: string): Promise<SnapshotSummary[]> {
  const result = await db.query<Row>(
    `SELECT ${SUMMARY_COLUMNS} FROM ${FROM_SNAPSHOTS}
     WHERE s.project_id = $1 ORDER BY s.created_at DESC, s.id DESC`,
    [projectId],
  )
  return result.rows.map(summaryOf)
}

export async function loadSnapshot(db: Db, projectId: string, snapshotId: string): Promise<Snapshot | null> {
  const result = await db.query<Row & { state: Buffer }>(
    `SELECT ${SUMMARY_COLUMNS}, s.state FROM ${FROM_SNAPSHOTS} WHERE s.project_id = $1 AND s.id = $2`,
    [projectId, snapshotId],
  )
  const row = result.rows[0]
  if (!row) return null
  return { ...summaryOf(row), state: new Uint8Array(row.state), ir: row.ir_json }
}

/** Rebuilds the document as it was. Used to work out a restore; never handed to a client in place of the live one. */
export function documentOf(snapshot: Snapshot): Y.Doc {
  const doc = new Y.Doc()
  Y.applyUpdate(doc, snapshot.state)
  return doc
}

export async function deleteSnapshotsOf(db: Db, projectId: string): Promise<number> {
  // The head goes with its snapshot (ON DELETE CASCADE).
  const result = await db.query('DELETE FROM collab.snapshots WHERE project_id = $1', [projectId])
  return result.rowCount ?? 0
}
