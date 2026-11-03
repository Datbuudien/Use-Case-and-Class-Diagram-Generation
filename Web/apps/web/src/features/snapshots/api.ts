import { z } from 'zod'
import { api, jsonBody } from '@/shared/api/http'

/** Why a snapshot exists. `before_ai` is taken by the platform; `manual` and `before_restore` are asked for. */
export const SnapshotReasonSchema = z.enum(['manual', 'before_ai', 'before_restore'])

/** Limits the services hold too: the project service validates them and the collaboration database checks them. */
export const LABEL_MAX = 80
export const NOTE_MAX = 500

const SnapshotDiagramSchema = z.object({ id: z.string(), type: z.string(), name: z.string() })

export const SnapshotSchema = z.object({
  id: z.string(),
  reason: SnapshotReasonSchema,
  /** Null until somebody names it: the app shows a name made of the reason and the time instead. */
  label: z.string().nullable(),
  note: z.string().nullable(),
  /** The snapshot the document stood on when this one was taken; null for the first one of a project. */
  parentId: z.string().nullable(),
  /** The snapshot the document stands on now. */
  head: z.boolean(),
  createdBy: z.string().nullable(),
  createdAt: z.iso.datetime(),
  updatedAt: z.iso.datetime(),
  jobId: z.string().nullable(),
  diagrams: z.array(SnapshotDiagramSchema),
})

/** The IR as the collaboration service stored it next to the snapshot: what a preview shows. */
const SnapshotIrSchema = z.object({
  diagrams: z.array(
    z.object({ id: z.string(), type: z.enum(['usecase', 'class']), name: z.string(), ir: z.unknown() }),
  ),
  error: z.string().optional(),
})

export const SnapshotDetailSchema = SnapshotSchema.extend({ ir: SnapshotIrSchema })

export const RestoreResultSchema = z.object({
  /** The snapshot of the state that was replaced, or null when the person chose not to keep it. */
  savedSnapshotId: z.string().nullable(),
  restoredFrom: z.string(),
  diagrams: z.array(z.object({ diagramId: z.string(), type: z.string(), name: z.string() })),
})

export type SnapshotReason = z.infer<typeof SnapshotReasonSchema>
export type Snapshot = z.infer<typeof SnapshotSchema>
export type SnapshotDetail = z.infer<typeof SnapshotDetailSchema>
export type RestoreResult = z.infer<typeof RestoreResultSchema>

/** A name (required) and a note (optional) somebody gives a snapshot. */
export type SnapshotText = { label: string; note: string | null }

const path = (projectId: string, snapshotId?: string) =>
  `/projects/${projectId}/snapshots${snapshotId === undefined ? '' : `/${snapshotId}`}`

/** Newest first. A viewer may read this list; only an editor may add to it or restore from it. */
export const listSnapshots = (projectId: string): Promise<Snapshot[]> => api(path(projectId), z.array(SnapshotSchema))

/** One snapshot with its IR, for the preview. */
export const getSnapshot = (projectId: string, snapshotId: string): Promise<SnapshotDetail> =>
  api(path(projectId, snapshotId), SnapshotDetailSchema)

export const createSnapshot = (projectId: string, text: SnapshotText): Promise<Snapshot> =>
  api(path(projectId), SnapshotSchema, jsonBody(text))

/**
 * Replaces the content of the newest manual snapshot, keeping its id. The id is the one the person confirmed: if
 * somebody took a newer snapshot meanwhile, the platform answers `snapshot-not-latest` instead of overwriting another.
 */
export const overwriteSnapshot = (projectId: string, snapshotId: string, text: SnapshotText): Promise<Snapshot> =>
  api(`${path(projectId, snapshotId)}/overwrite`, SnapshotSchema, jsonBody(text))

export const renameSnapshot = (projectId: string, snapshotId: string, text: SnapshotText): Promise<Snapshot> =>
  api(path(projectId, snapshotId), SnapshotSchema, { ...jsonBody(text), method: 'PATCH' })

/**
 * Puts the document back as it was. Nothing is written here: the collaboration service applies it to the live
 * document, so this tab and every other one see the rollback arrive through the same channel as any other edit.
 * `save` is the name to keep the current state under first, or null to keep nothing — always sent, never defaulted.
 */
export const restoreSnapshot = (
  projectId: string,
  snapshotId: string,
  save: SnapshotText | null,
): Promise<RestoreResult> => api(`${path(projectId, snapshotId)}/restore`, RestoreResultSchema, jsonBody({ save }))
