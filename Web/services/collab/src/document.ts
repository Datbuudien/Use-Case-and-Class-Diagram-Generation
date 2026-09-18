import { SCHEMA_VERSION, createDiagram, exportDiagram, getDiagrams, initDoc, listDiagrams } from '@uml/diagram-core'
import type * as Y from 'yjs'
import { log } from './log'

/** Marks the changes this server makes itself, so a client can tell them from its own edits. */
export const SERVER_ORIGIN = 'collab-server'

/**
 * Marks what the AI wrote. Like every origin it stays on this side of the wire (KI-002), so the editors are told
 * through the `aiBatches` record instead; it is here to keep the server's own writes apart in the logs and in tests.
 */
export const AI_ORIGIN = 'ai-apply'

/** Marks the writes of a snapshot restore. */
export const RESTORE_ORIGIN = 'collab-restore'

/** The two diagrams a project starts with; the editor shows them as tabs. */
const INITIAL_DIAGRAMS = [
  { type: 'usecase', name: 'Use Case' },
  { type: 'class', name: 'Class' },
] as const

/**
 * Gives a brand new project its two diagrams.
 *
 * <p>The server does this while loading the document, not the browser: two people opening a new project at the same
 * moment would otherwise each create a pair, and the project would open with four tabs.
 *
 * @returns whether anything was created
 */
export function ensureInitialDiagrams(doc: Y.Doc): boolean {
  if (getDiagrams(doc).size > 0) return false
  initDoc(doc, SERVER_ORIGIN)
  doc.transact(() => {
    for (const diagram of INITIAL_DIAGRAMS) createDiagram(doc, diagram, SERVER_ORIGIN)
  }, SERVER_ORIGIN)
  return true
}

export type SnapshotDiagram = {
  id: string
  type: 'usecase' | 'class'
  name: string
  ir: unknown
  idToKey: Record<string, string>
}

export type DocumentSnapshot = {
  schemaVersion: string
  exportedAt: string
  diagrams: SnapshotDiagram[]
  /** Set instead of trusting `diagrams` when the document could not be exported. */
  error?: string
}

/**
 * The document as IR, stored next to the Yjs state so the other services can read a project's diagrams with plain
 * SQL. It is derived data: the Yjs state remains the only source of truth.
 *
 * <p>An export that throws must not cost the user their work, so the failure is recorded and the state is still
 * written by the caller.
 */
export function buildSnapshot(doc: Y.Doc, documentName: string): DocumentSnapshot {
  const exportedAt = new Date().toISOString()
  try {
    const diagrams = listDiagrams(doc).map((info) => {
      const exported = exportDiagram(doc, info.id)
      return { id: info.id, type: exported.type, name: info.name, ir: exported.ir, idToKey: exported.idToKey }
    })
    return { schemaVersion: SCHEMA_VERSION, exportedAt, diagrams }
  } catch (error) {
    log.error('could not export the document to IR; storing the state anyway', error, { projectId: documentName })
    return {
      schemaVersion: SCHEMA_VERSION,
      exportedAt,
      diagrams: [],
      error: error instanceof Error ? error.message : String(error),
    }
  }
}
