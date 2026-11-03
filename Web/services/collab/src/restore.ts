import {
  applyIr,
  createDiagram,
  deleteDiagram,
  exportDiagram,
  listDiagrams,
  readDiagramSnapshot,
  boundaryFrame,
  renameDiagram,
  replaceAnchors,
  setBoundaryFrame,
  writeLayout,
  type DiagramType,
} from '@uml/diagram-core'
import type { Db } from './db'
import { RESTORE_ORIGIN } from './document'
import { layoutMissingNodes } from './layout'
import { log } from './log'
import type { CollabServer } from './server'
import { createSnapshot, documentOf, loadSnapshot } from './snapshots'

export type RestoreResponse = {
  /** The snapshot taken of the state that was replaced, so a restore is itself undoable. */
  snapshotId: string
  restoredFrom: string
  diagrams: { diagramId: string; type: DiagramType; name: string }[]
}

export class SnapshotNotFound extends Error {
  constructor(snapshotId: string) {
    super(`snapshot ${snapshotId} does not belong to this project`)
    this.name = 'SnapshotNotFound'
  }
}

/**
 * Puts the document back the way it was at a snapshot, as a new change on the live document rather than by
 * substituting the old one: everyone with the project open has a copy that descends from the current document, and
 * handing them a different one would be seen as a conflict and merged back into a mixture of the two.
 *
 * <p>Elements keep the keys they had, because the mapping from the snapshot's own export is what the apply is given,
 * so layout and members survive a round trip.
 */
export async function restoreSnapshot(
  deps: { server: CollabServer; db: Db },
  projectId: string,
  snapshotId: string,
  userId: string,
): Promise<RestoreResponse> {
  const snapshot = await loadSnapshot(deps.db, projectId, snapshotId)
  if (!snapshot) throw new SnapshotNotFound(snapshotId)

  const connection = await deps.server.hocuspocus.openDirectConnection(projectId, {
    userId,
    projectId,
    role: 'editor',
  })
  const previous = documentOf(snapshot)
  try {
    const live = connection.document
    if (!live) throw new Error(`document ${projectId} could not be opened`)

    const wanted = listDiagrams(previous)
    const restored: RestoreResponse['diagrams'] = []
    const taken = await createSnapshot(deps.db, projectId, live, { reason: 'before_restore', userId })

    await connection.transact((document) => {
      const present = new Map(listDiagrams(document).map((diagram) => [diagram.id, diagram]))

      for (const diagram of wanted) {
        // A diagram deleted since the snapshot comes back as a new tab; its elements keep their keys.
        const diagramId = present.has(diagram.id)
          ? diagram.id
          : createDiagram(document, { type: diagram.type, name: diagram.name }, RESTORE_ORIGIN)
        const current = present.get(diagramId)
        if (current && current.name !== diagram.name) renameDiagram(document, diagramId, diagram.name, RESTORE_ORIGIN)

        const exported = exportDiagram(previous, diagram.id)
        applyIr(document, diagramId, exported.ir, {
          mode: 'replace',
          idToKey: exported.idToKey,
          origin: RESTORE_ORIGIN,
        })
        // Layout comes back too: positions, where relations were pinned and a boundary sized by hand.
        const before = readDiagramSnapshot(previous, diagram.id)
        writeLayout(document, diagramId, before.layout, RESTORE_ORIGIN)
        replaceAnchors(document, diagramId, before.anchors, RESTORE_ORIGIN)
        if (diagram.type === 'usecase') {
          setBoundaryFrame(document, diagramId, boundaryFrame(before) ?? null, RESTORE_ORIGIN)
        }
        restored.push({ diagramId, type: diagram.type, name: diagram.name })
      }

      // Diagrams made after the snapshot are part of what is being taken back.
      const keep = new Set(restored.map((diagram) => diagram.diagramId))
      for (const diagram of present.values()) {
        if (!keep.has(diagram.id)) deleteDiagram(document, diagram.id, RESTORE_ORIGIN)
      }
    })

    // A diagram that had to be recreated has elements whose keys carry no layout any more; place those.
    const layouts = await Promise.all(restored.map((diagram) => layoutMissingNodes(live, diagram.diagramId)))
    await connection.transact((document) => {
      layouts.forEach((layout, index) => {
        if (Object.keys(layout).length > 0) writeLayout(document, restored[index]!.diagramId, layout, RESTORE_ORIGIN)
      })
    })

    log.info('restored snapshot', { projectId, snapshotId, userId, diagrams: restored.length, replaced: taken.id })
    return { snapshotId: taken.id, restoredFrom: snapshotId, diagrams: restored }
  } finally {
    previous.destroy()
    await connection.disconnect()
  }
}
