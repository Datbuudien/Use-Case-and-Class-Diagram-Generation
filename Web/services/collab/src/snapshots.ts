import { randomUUID } from 'node:crypto'
import * as Y from 'yjs'
import type { Db } from './db'
import { buildSnapshot, type DocumentSnapshot } from './document'

/** Why a snapshot exists. `before_ai` and `before_restore` are taken by the service; `manual` is asked for. */
export type SnapshotReason = 'manual' | 'before_ai' | 'before_restore'

export type SnapshotSummary = {
  id: string
  reason: SnapshotReason
  createdBy: string | null
  createdAt: string
  jobId: string | null
  /** Names of the diagrams as they were, so a person can tell one snapshot from another without restoring it. */
  diagrams: { id: string; type: string; name: string }[]
}

export type Snapshot = SnapshotSummary & { state: Uint8Array; ir: DocumentSnapshot }

export type SnapshotRequest = { reason: SnapshotReason; userId?: string | null; jobId?: string | null }

type Row = {
  id: string
  reason: SnapshotReason
  created_by: string | null
  created_at: Date
  job_id: string | null
  ir_json: DocumentSnapshot
}

const summaryOf = (row: Row): SnapshotSummary => ({
  id: row.id,
  reason: row.reason,
  createdBy: row.created_by,
  createdAt: row.created_at.toISOString(),
  jobId: row.job_id,
  diagrams: (row.ir_json.diagrams ?? []).map((diagram) => ({ id: diagram.id, type: diagram.type, name: diagram.name })),
})

/**
 * Stores the document as it is right now. Both forms are kept: the Yjs state, which a restore is computed from, and
 * the IR, which is what a person is shown when choosing a snapshot — and what stays readable if the Yjs format ever
 * moves on.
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
  const result = await db.query<Row>(
    `INSERT INTO collab.snapshots (id, project_id, reason, created_by, job_id, state, ir_json)
     VALUES ($1, $2, $3, $4, $5, $6, $7)
     RETURNING id, reason, created_by, created_at, job_id, ir_json`,
    [
      id,
      projectId,
      request.reason,
      request.userId ?? null,
      request.jobId ?? null,
      Buffer.from(state),
      JSON.stringify(ir),
    ],
  )
  return summaryOf(result.rows[0]!)
}

/** Newest first, without the payloads: a list of a hundred snapshots should not carry a hundred documents. */
export async function listSnapshots(db: Db, projectId: string): Promise<SnapshotSummary[]> {
  const result = await db.query<Row>(
    `SELECT id, reason, created_by, created_at, job_id, ir_json FROM collab.snapshots
     WHERE project_id = $1 ORDER BY created_at DESC, id DESC`,
    [projectId],
  )
  return result.rows.map(summaryOf)
}

export async function loadSnapshot(db: Db, projectId: string, snapshotId: string): Promise<Snapshot | null> {
  const result = await db.query<Row & { state: Buffer }>(
    `SELECT id, reason, created_by, created_at, job_id, ir_json, state FROM collab.snapshots
     WHERE project_id = $1 AND id = $2`,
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
  const result = await db.query('DELETE FROM collab.snapshots WHERE project_id = $1', [projectId])
  return result.rowCount ?? 0
}
