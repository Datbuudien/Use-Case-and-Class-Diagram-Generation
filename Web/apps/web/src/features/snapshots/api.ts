import { z } from 'zod'
import { api } from '@/shared/api/http'

/** Why a snapshot exists. `before_ai` and `before_restore` are taken by the platform; `manual` is asked for. */
export const SnapshotReasonSchema = z.enum(['manual', 'before_ai', 'before_restore'])

const SnapshotDiagramSchema = z.object({ id: z.string(), type: z.string(), name: z.string() })

export const SnapshotSchema = z.object({
  id: z.string(),
  reason: SnapshotReasonSchema,
  createdBy: z.string().nullable(),
  createdAt: z.iso.datetime(),
  jobId: z.string().nullable(),
  diagrams: z.array(SnapshotDiagramSchema),
})

export const RestoreResultSchema = z.object({
  /** The snapshot of the state that was replaced: a restore can itself be undone. */
  snapshotId: z.string(),
  restoredFrom: z.string(),
  diagrams: z.array(z.object({ diagramId: z.string(), type: z.string(), name: z.string() })),
})

export type SnapshotReason = z.infer<typeof SnapshotReasonSchema>
export type Snapshot = z.infer<typeof SnapshotSchema>
export type RestoreResult = z.infer<typeof RestoreResultSchema>

/** Newest first. A viewer may read this list; only an editor may add to it or restore from it. */
export const listSnapshots = (projectId: string): Promise<Snapshot[]> =>
  api(`/projects/${projectId}/snapshots`, z.array(SnapshotSchema))

export const createSnapshot = (projectId: string): Promise<Snapshot> =>
  api(`/projects/${projectId}/snapshots`, SnapshotSchema, { method: 'POST' })

/**
 * Puts the document back as it was. Nothing is written here: the collaboration service applies it to the live
 * document, so this tab and every other one see the rollback arrive through the same channel as any other edit.
 */
export const restoreSnapshot = (projectId: string, snapshotId: string): Promise<RestoreResult> =>
  api(`/projects/${projectId}/snapshots/${snapshotId}/restore`, RestoreResultSchema, { method: 'POST' })
