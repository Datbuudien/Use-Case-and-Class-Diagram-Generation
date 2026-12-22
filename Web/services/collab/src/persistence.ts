import { Database } from '@hocuspocus/extension-database'
import type { Db } from './db'
import { buildSnapshot } from './document'
import { log } from './log'

/**
 * Keeps `collab.documents` in step with the live document: the Yjs state to synchronise against, and the exported IR
 * for everybody who does not speak Yjs.
 *
 * <p>Hocuspocus calls `store` after a quiet period rather than on every keystroke (see STORE_DEBOUNCE_MS), so a busy
 * diagram is written a handful of times a minute instead of hundreds.
 */
export function createPersistence(db: Db): Database {
  return new Database({
    async fetch({ documentName }) {
      const result = await db.query<{ state: Buffer }>('SELECT state FROM collab.documents WHERE project_id = $1', [
        documentName,
      ])
      const state = result.rows[0]?.state
      return state ? new Uint8Array(state) : null
    },

    async store({ documentName, state, document }) {
      const snapshot = buildSnapshot(document, documentName)
      // A store also follows a mere read (closing a direct connection writes unconditionally), so `updated_at` moves
      // only when the state differs: the project list shows it as the last time the diagrams were edited.
      await db.query(
        `INSERT INTO collab.documents (project_id, state, snapshot_json, updated_at)
         VALUES ($1, $2, $3, now())
         ON CONFLICT (project_id)
         DO UPDATE SET state = EXCLUDED.state, snapshot_json = EXCLUDED.snapshot_json,
           updated_at = CASE WHEN documents.state = EXCLUDED.state THEN documents.updated_at ELSE now() END`,
        [documentName, state, JSON.stringify(snapshot)],
      )
      log.info('stored document', {
        projectId: documentName,
        bytes: state.length,
        diagrams: snapshot.diagrams.length,
      })
    },
  })
}
