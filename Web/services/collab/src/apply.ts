// The one way the AI service writes into a document. Everything it does is on the live document through a direct
// connection, so people with the project open see the result as it happens.
import {
  applyIr,
  DiagramError,
  createDiagram,
  exportDiagram,
  findDiagram,
  getAiBatches,
  attachMap,
  listDiagrams,
  lintDiagram,
  readString,
  writeAutoLayout,
  type ApplyHighlight,
  type ApplyMode,
  type DiagramType,
  type IdToKey,
  type LintError,
} from '@uml/diagram-core'
import { newKey } from '@uml/diagram-core'
import type { Document } from '@hocuspocus/server'
import * as Y from 'yjs'
import { diffDiagram, type Change } from './change-set'
import type { CollabServer } from './server'
import type { Db } from './db'
import { AI_ORIGIN } from './document'
import { layoutMissingNodes } from './layout'
import { log } from './log'
import { createSnapshot } from './snapshots'

/**
 * Lint codes a caller may accept as warnings: the diagram is still drawable and exportable, and the editor shows the
 * problem with its fix hint. Everything else — schema, dangling references, cycles, unknown types, enum rules — is
 * refused whatever the caller says. Published as contract/tolerated-lint.json for the AI service.
 */
export const TOLERATED_LINT_CODES = ['orphan-usecase', 'dup-relation', 'naming', 'multi-edge-label'] as const

export type ApplyDiagramRequest = {
  /** The diagram to write into; left out, the first one of that type is used, and one is created if there is none. */
  diagramId?: string
  type: DiagramType
  ir: unknown
  /** Mapping from the export the model worked from, so elements keep their keys, members and layout. */
  idToKey?: IdToKey
  /**
   * `replace`: the IR is the whole diagram (generate). `merge`: the IR is an edit of the export `idToKey` came from —
   * what that export held and the IR dropped is deleted with its dependants, the rest of the document is left alone.
   */
  mode: ApplyMode
  /** Codes out of TOLERATED_LINT_CODES the caller has accepted: lint errors of these codes do not refuse the IR. */
  acceptedLint?: (typeof TOLERATED_LINT_CODES)[number][]
}

export type ApplyRequest = {
  jobId: string
  userId: string
  diagrams: ApplyDiagramRequest[]
}

export type AppliedDiagram = {
  diagramId: string
  type: DiagramType
  /** IR id → key of the document as it is now; the AI service needs it for the next edit on this diagram. */
  idToKey: IdToKey
  createdKeys: string[]
  updatedKeys: string[]
  deletedKeys: string[]
  /** Added and updated elements by collection — what the AI batch marks. Deleted ones are only in the change set. */
  highlight: ApplyHighlight
  /** Nodes that had no position and were placed by the layout. */
  layoutKeys: string[]
}

export type ApplyResponse = {
  snapshotId: string
  batchId: string
  diagrams: AppliedDiagram[]
  changeSet: Change[]
}

export class IrRejected extends Error {
  constructor(readonly problems: LintError[]) {
    super('the diagrams were refused')
    this.name = 'IrRejected'
  }
}

/**
 * Refuses the whole request before anything is opened if any diagram would not pass the lint the dataset is held to.
 *
 * <p>The AI service repairs its output against the same rules, so this is the second reader rather than the first:
 * it is what keeps a bug there from writing a diagram nobody can export. What is checked is the IR that arrives, not
 * the document that results — a `merge` can still produce a duplicate name against what is already there, and
 * undoing a Yjs transaction to reject it afterwards is not something the format offers.
 */
function checkAll(request: ApplyRequest): void {
  const problems = request.diagrams.flatMap((diagram, index) => {
    const accepted = new Set<string>(diagram.acceptedLint ?? [])
    return lintDiagram(diagram.type, diagram.ir)
      .filter((problem) => !accepted.has(problem.code))
      .map((problem) => ({ ...problem, path: `diagrams[${index}].${problem.path}` }))
  })
  if (problems.length > 0) throw new IrRejected(problems)
}

/** The diagram to write into: the one named, else the first of that type, else a new one. */
function resolveDiagram(doc: Y.Doc, request: ApplyDiagramRequest): string {
  if (request.diagramId !== undefined) return request.diagramId
  const existing = listDiagrams(doc).find((diagram) => diagram.type === request.type)
  if (existing) return existing.id
  const name = request.type === 'usecase' ? 'Use Case' : 'Class'
  return createDiagram(doc, { type: request.type, name }, AI_ORIGIN)
}

/**
 * Records what the AI just did, in the document, because that is the only place every client can see it: a Yjs
 * transaction origin exists solely in the browser that made the change and never travels (KI-002).
 */
function recordBatch(
  doc: Y.Doc,
  request: ApplyRequest,
  applied: readonly AppliedDiagram[],
  changes: Change[],
  batchTtlMs: number,
): string {
  const batches = getAiBatches(doc)
  const batchId = newKey()
  const now = Date.now()
  // Marked: what this apply added or changed, as applyIr wrote it. A deleted element has nothing left to mark; it is
  // told by the change set, which is stored next to the keys for the activity log.
  const nodeKeys = applied.flatMap((diagram) => diagram.highlight.nodeKeys)
  const edgeKeys = applied.flatMap((diagram) => diagram.highlight.edgeKeys)

  // Old records are dead weight: the editor only marks recent ones, and the document would otherwise carry every
  // run the project has ever had.
  for (const [id, record] of batches.entries()) {
    const at = Date.parse(readString(record, 'at') ?? '')
    if (Number.isNaN(at) || now - at > batchTtlMs) batches.delete(id)
  }

  const record = attachMap(batches, batchId)
  record.set('at', new Date(now).toISOString())
  record.set('userId', request.userId)
  record.set('jobId', request.jobId)
  // One record per apply. `diagramId` is the first diagram written, for a reader that expects a single one; the
  // change set is where each entry names the diagram it belongs to.
  record.set('diagramId', changes[0]?.diagramId ?? '')
  record.set('nodeKeys', nodeKeys)
  record.set('edgeKeys', edgeKeys)
  record.set('changeSet', changes)
  return batchId
}

export type ApplyDeps = { server: CollabServer; db: Db; batchTtlMs: number }

/**
 * Writes the model's diagrams into the project document.
 *
 * <p>Order matters: the IR is checked before anything is touched, the snapshot is taken before the first write (an
 * AI change carries no undo step for anyone — KI-004 — so the snapshot is the only way back), the semantic write is
 * one transaction, and the layout follows in a second one because ELK is asynchronous and a Yjs transaction is not.
 */
export async function applyDiagrams(
  { server, db, batchTtlMs }: ApplyDeps,
  projectId: string,
  request: ApplyRequest,
): Promise<ApplyResponse> {
  checkAll(request)

  const connection = await server.hocuspocus.openDirectConnection(projectId, {
    userId: request.userId,
    projectId,
    role: 'editor',
  })
  try {
    const doc = connection.document
    if (!doc) throw new Error(`document ${projectId} could not be opened`)

    // Every named diagram is checked before the first write. A Yjs transaction cannot be rolled back, so finding
    // out halfway through that the second diagram does not exist would leave the first one already rewritten.
    for (const item of request.diagrams) {
      if (item.diagramId !== undefined && !findDiagram(doc, item.diagramId)) {
        throw new DiagramError('diagram-not-found', `diagram ${item.diagramId} is not in this project`)
      }
    }

    const snapshot = await createSnapshot(db, projectId, doc, {
      reason: 'before_ai',
      userId: request.userId,
      jobId: request.jobId,
    })

    const targets: { diagramId: string; request: ApplyDiagramRequest }[] = []
    const before = new Map<string, ReturnType<typeof exportDiagram>>()
    const applied: AppliedDiagram[] = []

    await connection.transact((document) => {
      for (const item of request.diagrams) {
        const diagramId = resolveDiagram(document, item)
        targets.push({ diagramId, request: item })
        before.set(diagramId, exportDiagram(document, diagramId))
        const result = applyIr(document, diagramId, item.ir, {
          mode: item.mode,
          idToKey: item.idToKey,
          origin: AI_ORIGIN,
        })
        applied.push({ diagramId, type: item.type, ...result, layoutKeys: [] })
      }
    })

    const changeSet: Change[] = []
    for (const [index, target] of targets.entries()) {
      const after = exportDiagram(doc, target.diagramId)
      changeSet.push(...diffDiagram(before.get(target.diagramId)!, after, target.diagramId))
      applied[index]!.idToKey = after.idToKey
    }

    // ELK is asynchronous, so it runs between the two transactions rather than inside one.
    const layouts = await Promise.all(targets.map((target) => layoutMissingNodes(doc, target.diagramId)))

    let batchId = ''
    await connection.transact((document) => {
      layouts.forEach((layout, index) => {
        const keys = Object.keys(layout)
        if (keys.length === 0) return
        // Only nodes that had no position are placed; a pinned relation touching one of them loses its anchors.
        writeAutoLayout(document, targets[index]!.diagramId, layout, AI_ORIGIN)
        applied[index]!.layoutKeys = keys
      })
      batchId = recordBatch(document, request, applied, changeSet, batchTtlMs)
    })

    log.info('applied AI result', {
      projectId,
      jobId: request.jobId,
      userId: request.userId,
      diagrams: applied.length,
      changes: changeSet.length,
      snapshotId: snapshot.id,
    })

    return { snapshotId: snapshot.id, batchId, diagrams: applied, changeSet }
  } finally {
    await connection.disconnect()
  }
}

export type PreviewedDiagram = {
  /** The diagram the apply would write into; null when it would create one (the project has none of that type). */
  diagramId: string | null
  type: DiagramType
}

export type PreviewResponse = { diagrams: PreviewedDiagram[]; changeSet: Change[] }

/**
 * What an apply of the same request would change, without changing anything: the IR is checked as for an apply, then
 * written into a copy of the live document, and the copy's before/after diff is the change set. No snapshot, no AI
 * batch, nothing persisted — the copy is dropped. The AI service shows this to the person before they decide.
 *
 * <p>The real apply computes its own change set when it runs: if the document changes in between, the two can differ,
 * and the apply's is the one that is stored.
 */
export async function previewDiagrams(
  { server }: Pick<ApplyDeps, 'server'>,
  projectId: string,
  request: ApplyRequest,
): Promise<PreviewResponse> {
  checkAll(request)

  const connection = await server.hocuspocus.openDirectConnection(projectId, {
    userId: request.userId,
    projectId,
    role: 'editor',
  })
  try {
    const doc = connection.document
    if (!doc) throw new Error(`document ${projectId} could not be opened`)
    for (const item of request.diagrams) {
      if (item.diagramId !== undefined && !findDiagram(doc, item.diagramId)) {
        throw new DiagramError('diagram-not-found', `diagram ${item.diagramId} is not in this project`)
      }
    }

    const copy = new Y.Doc()
    Y.applyUpdate(copy, Y.encodeStateAsUpdate(doc))
    const existing = new Set(listDiagrams(copy).map((diagram) => diagram.id))
    const targets: { diagramId: string; type: DiagramType }[] = []
    const before = new Map<string, ReturnType<typeof exportDiagram>>()
    copy.transact(() => {
      for (const item of request.diagrams) {
        const diagramId = resolveDiagram(copy, item)
        targets.push({ diagramId, type: item.type })
        before.set(diagramId, exportDiagram(copy, diagramId))
        applyIr(copy, diagramId, item.ir, { mode: item.mode, idToKey: item.idToKey, origin: AI_ORIGIN })
      }
    }, AI_ORIGIN)
    const changeSet = targets.flatMap((target) =>
      diffDiagram(before.get(target.diagramId)!, exportDiagram(copy, target.diagramId), target.diagramId),
    )
    copy.destroy()
    return {
      diagrams: targets.map((target) => ({
        diagramId: existing.has(target.diagramId) ? target.diagramId : null,
        type: target.type,
      })),
      changeSet,
    }
  } finally {
    await connection.disconnect()
  }
}

export type { Document }
