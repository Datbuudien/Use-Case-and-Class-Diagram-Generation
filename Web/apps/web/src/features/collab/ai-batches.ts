// The `aiBatches` map of the document is how a client learns that the AI just wrote something: a Yjs transaction
// origin never leaves the browser that made it (KI-002), so the collaboration service records the batch in the
// document itself and every client reads it from there.
import { readString, type YRecord } from '@uml/diagram-core'
import { z } from 'zod'

const KeysSchema = z.array(z.string().min(1)).catch([])

export type AiBatch = {
  id: string
  at: number
  jobId: string | null
  diagramId: string | null
  /** Node and edge keys of the elements the batch touched, in one list: keys are unique across diagrams. */
  keys: string[]
}

/** A batch older than this was written before the user opened the document; flashing it would be noise. */
export const BATCH_FRESHNESS_MS = 60_000

const readKeys = (record: YRecord, field: string): string[] => KeysSchema.parse(record.get(field))

/** Reads one record of the map, or null when it is not a usable batch. */
export function readBatch(id: string, record: unknown): AiBatch | null {
  if (typeof record !== 'object' || record === null || !('get' in record)) return null
  const map = record as YRecord
  const at = Date.parse(readString(map, 'at') ?? '')
  if (Number.isNaN(at)) return null
  const keys = [...readKeys(map, 'nodeKeys'), ...readKeys(map, 'edgeKeys')]
  return {
    id,
    at,
    jobId: readString(map, 'jobId') ?? null,
    diagramId: readString(map, 'diagramId') ?? null,
    keys,
  }
}

export const isFresh = (batch: AiBatch, now: number): boolean => now - batch.at <= BATCH_FRESHNESS_MS
