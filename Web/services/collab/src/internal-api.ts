// The API the other services call: the AI service to read and write diagrams, the project service to manage
// snapshots and to hang up on someone whose access was taken away.
//
// It listens on a port of its own, which is not published to the host and which the gateway does not route to — no
// request from a browser can reach it. The shared token is the second lock: something inside the network that is not
// one of our services still cannot use it.
import { timingSafeEqual } from 'node:crypto'
import { createServer, type IncomingMessage, type Server, type ServerResponse } from 'node:http'
import { DiagramError, exportDiagram, listDiagrams, type DiagramType } from '@uml/diagram-core'
import type * as Y from 'yjs'
import { z } from 'zod'
import { applyDiagrams, IrRejected, previewDiagrams, TOLERATED_LINT_CODES, type ApplyRequest } from './apply'
import { isProjectId } from './auth'
import type { Config } from './config'
import type { Db } from './db'
import { log } from './log'
import type { Peers } from './peers'
import { restoreSnapshot } from './restore'
import type { CollabServer } from './server'
import {
  createSnapshot,
  LABEL_MAX,
  listSnapshots,
  loadSnapshot,
  NOTE_MAX,
  overwriteSnapshot,
  renameSnapshot,
  SnapshotConflict,
  SnapshotNotFound,
} from './snapshots'

const UUID = z.string().refine(isProjectId, { error: 'not a uuid' })

const IdToKey = z.record(z.string(), z.string())

/** The body of `/apply`, and the schema the contract fixture is checked against. */
export const ApplyBody = z.strictObject({
  jobId: UUID,
  userId: UUID,
  diagrams: z
    .array(
      z.strictObject({
        diagramId: z.string().min(1).optional(),
        type: z.enum(['usecase', 'class']),
        ir: z.unknown(),
        idToKey: IdToKey.optional(),
        mode: z.enum(['replace', 'merge']),
        acceptedLint: z.array(z.enum(TOLERATED_LINT_CODES)).max(TOLERATED_LINT_CODES.length).optional(),
      }),
    )
    // One of each kind: a project holds a use case diagram and a class diagram, and a generate writes both.
    .min(1)
    .max(2),
})

const Label = z.string().trim().min(1).max(LABEL_MAX)
const Note = z.string().trim().max(NOTE_MAX).nullable()

/** A name is required whenever a person saves; the note is optional, and leaving it out keeps the one there is. */
const SnapshotText = z.strictObject({ label: Label, note: Note.optional() })

export const CreateSnapshotBody = z.strictObject({ userId: UUID, label: Label, note: Note.optional() })

/** Overwriting may keep the name and note the snapshot already has. */
export const OverwriteSnapshotBody = z.strictObject({
  userId: UUID,
  label: Label.nullable().optional(),
  note: Note.optional(),
})

export const RenameSnapshotBody = z.strictObject({ userId: UUID, label: Label, note: Note.optional() })

/**
 * `save` must be there, as an object or as null: the person was asked whether to keep the state being replaced, and
 * a caller that forgot to ask must not get a default either way.
 */
export const RestoreBody = z.strictObject({ userId: UUID, save: SnapshotText.nullable() })

/** Which documents the project list asks about. */
export const UpdatedAtBody = z.strictObject({ projectIds: z.array(UUID).max(500) })

export type InternalApiDeps = { config: Config; db: Db; server: CollabServer; peers: Peers }

class HttpError extends Error {
  constructor(
    readonly status: number,
    readonly code: string,
    message: string,
    readonly issues?: unknown,
  ) {
    super(message)
  }
}

const notFound = () => new HttpError(404, 'not-found', 'no such resource')

function send(response: ServerResponse, status: number, body: unknown): void {
  if (body === undefined) {
    response.writeHead(status)
    response.end()
    return
  }
  const payload = JSON.stringify(body)
  response.writeHead(status, { 'Content-Type': 'application/json', 'Content-Length': Buffer.byteLength(payload) })
  response.end(payload)
}

/** Constant-time comparison, so a caller cannot learn the token one character at a time from the response delay. */
function authorized(request: IncomingMessage, expected: string): boolean {
  const offered = Buffer.from(String(request.headers['x-internal-token'] ?? ''))
  const wanted = Buffer.from(expected)
  return offered.length === wanted.length && timingSafeEqual(offered, wanted)
}

async function readBody(request: IncomingMessage, limit: number): Promise<unknown> {
  const chunks: Buffer[] = []
  let size = 0
  for await (const chunk of request) {
    size += (chunk as Buffer).length
    if (size > limit) throw new HttpError(413, 'body-too-large', `body is larger than ${limit} bytes`)
    chunks.push(chunk as Buffer)
  }
  if (size === 0) return {}
  try {
    return JSON.parse(Buffer.concat(chunks).toString('utf8'))
  } catch {
    throw new HttpError(400, 'invalid-json', 'body is not valid JSON')
  }
}

const parse = <T>(schema: z.ZodType<T>, value: unknown): T => {
  const result = schema.safeParse(value)
  if (result.success) return result.data
  throw new HttpError(400, 'invalid-request', 'the request does not match the contract', result.error.issues)
}

type Route = {
  method: 'GET' | 'POST'
  pattern: RegExp
  handle: (context: {
    deps: InternalApiDeps
    params: string[]
    url: URL
    body: () => Promise<unknown>
  }) => Promise<unknown>
}

/**
 * The diagram a caller means: the one it names, or the first of a type. Reading the live document rather than the
 * copy in Postgres is the point — an edit made a second ago has not been written yet, and the model must work from
 * what people actually see.
 */
async function readIr(deps: InternalApiDeps, projectId: string, url: URL) {
  const wanted = url.searchParams.get('diagramId')
  const type = url.searchParams.get('type')
  if (wanted === null && type === null) {
    throw new HttpError(400, 'invalid-request', 'name the diagram with ?diagramId= or ?type=')
  }
  if (type !== null && type !== 'usecase' && type !== 'class') {
    throw new HttpError(400, 'invalid-request', 'type must be usecase or class')
  }

  const connection = await deps.server.hocuspocus.openDirectConnection(projectId, {
    userId: 'internal',
    projectId,
    role: 'editor',
  })
  try {
    const doc = connection.document
    if (!doc) throw notFound()
    const diagramId = wanted ?? listDiagrams(doc).find((diagram) => diagram.type === type)?.id
    if (diagramId === undefined) throw notFound()
    const exported = exportDiagram(doc, diagramId)
    return { diagramId, diagramType: exported.type as DiagramType, ir: exported.ir, idToKey: exported.idToKey }
  } finally {
    await connection.disconnect()
  }
}

/** Runs `work` on the live document of a project — what people see now, not the copy last written to Postgres. */
async function withLiveDocument<T>(
  deps: InternalApiDeps,
  projectId: string,
  userId: string,
  work: (doc: Y.Doc) => Promise<T>,
): Promise<T> {
  const connection = await deps.server.hocuspocus.openDirectConnection(projectId, { userId, projectId, role: 'editor' })
  try {
    if (!connection.document) throw notFound()
    return await work(connection.document)
  } finally {
    await connection.disconnect()
  }
}

const ROUTES: Route[] = [
  {
    // When each document was last changed, for the project list. A project without a stored document is left out.
    method: 'POST',
    pattern: /^\/internal\/docs\/updated-at$/,
    handle: async ({ deps, body }) => {
      const { projectIds } = parse(UpdatedAtBody, await body())
      const result = await deps.db.query<{ project_id: string; updated_at: Date }>(
        'SELECT project_id, updated_at FROM collab.documents WHERE project_id = ANY($1::uuid[])',
        [projectIds],
      )
      return { updatedAt: Object.fromEntries(result.rows.map((row) => [row.project_id, row.updated_at.toISOString()])) }
    },
  },
  {
    method: 'GET',
    pattern: /^\/internal\/docs\/([0-9a-f-]{36})\/ir$/i,
    handle: ({ deps, params, url }) => readIr(deps, params[0]!, url),
  },
  {
    method: 'POST',
    pattern: /^\/internal\/docs\/([0-9a-f-]{36})\/apply$/i,
    handle: async ({ deps, params, body }) => {
      const request = parse(ApplyBody, await body()) as ApplyRequest
      return applyDiagrams(
        { server: deps.server, db: deps.db, batchTtlMs: deps.config.AI_BATCH_TTL_MS },
        params[0]!,
        request,
      )
    },
  },
  {
    // The change set an apply of this body would produce, computed on a copy: nothing is written.
    method: 'POST',
    pattern: /^\/internal\/docs\/([0-9a-f-]{36})\/preview$/i,
    handle: async ({ deps, params, body }) => {
      const request = parse(ApplyBody, await body()) as ApplyRequest
      return previewDiagrams({ server: deps.server }, params[0]!, request)
    },
  },
  {
    method: 'GET',
    pattern: /^\/internal\/docs\/([0-9a-f-]{36})\/snapshots$/i,
    handle: async ({ deps, params }) => ({ snapshots: await listSnapshots(deps.db, params[0]!) }),
  },
  {
    method: 'POST',
    pattern: /^\/internal\/docs\/([0-9a-f-]{36})\/snapshots$/i,
    handle: async ({ deps, params, body }) => {
      const { userId, label, note } = parse(CreateSnapshotBody, await body())
      return withLiveDocument(deps, params[0]!, userId, (doc) =>
        createSnapshot(deps.db, params[0]!, doc, { reason: 'manual', userId, label, note }),
      )
    },
  },
  {
    method: 'GET',
    pattern: /^\/internal\/docs\/([0-9a-f-]{36})\/snapshots\/([0-9a-f-]{36})$/i,
    handle: async ({ deps, params }) => {
      // The IR is what a person previews before restoring; the Yjs state never leaves this service.
      const snapshot = await loadSnapshot(deps.db, params[0]!, params[1]!)
      if (!snapshot) throw new SnapshotNotFound(params[1]!)
      const { state: _state, ...detail } = snapshot
      return detail
    },
  },
  {
    // POST rather than PATCH: the project service calls with java.net.HttpURLConnection, which cannot send PATCH.
    method: 'POST',
    pattern: /^\/internal\/docs\/([0-9a-f-]{36})\/snapshots\/([0-9a-f-]{36})\/rename$/i,
    handle: async ({ deps, params, body }) => {
      const { label, note } = parse(RenameSnapshotBody, await body())
      return renameSnapshot(deps.db, params[0]!, params[1]!, { label, note })
    },
  },
  {
    method: 'POST',
    pattern: /^\/internal\/docs\/([0-9a-f-]{36})\/snapshots\/([0-9a-f-]{36})\/overwrite$/i,
    handle: async ({ deps, params, body }) => {
      const { userId, label, note } = parse(OverwriteSnapshotBody, await body())
      return withLiveDocument(deps, params[0]!, userId, (doc) =>
        overwriteSnapshot(deps.db, params[0]!, params[1]!, doc, { label, note }),
      )
    },
  },
  {
    method: 'POST',
    pattern: /^\/internal\/docs\/([0-9a-f-]{36})\/snapshots\/([0-9a-f-]{36})\/restore$/i,
    handle: async ({ deps, params, body }) => {
      const { userId, save } = parse(RestoreBody, await body())
      return restoreSnapshot({ server: deps.server, db: deps.db }, params[0]!, params[1]!, userId, save)
    },
  },
  {
    method: 'POST',
    pattern: /^\/internal\/docs\/([0-9a-f-]{36})\/members\/([0-9a-f-]{36})\/disconnect$/i,
    handle: async ({ deps, params }) => {
      await deps.peers.closeConnections(params[0]!, parse(UUID, params[1]))
      return undefined
    },
  },
  {
    method: 'POST',
    pattern: /^\/internal\/docs\/([0-9a-f-]{36})\/disconnect$/i,
    handle: async ({ deps, params }) => {
      // Used when someone loses access: their socket is closed and the next one is refused, because the token they
      // would reconnect with is minted by the project service that just took the access away. The socket may be on
      // another instance than the one that received this call, so every instance is told.
      await deps.peers.closeConnections(params[0]!)
      log.info('closed the connections of a document', { projectId: params[0] })
      return undefined
    },
  },
]

function statusOf(error: unknown): HttpError {
  if (error instanceof HttpError) return error
  if (error instanceof IrRejected) {
    return new HttpError(422, 'invalid-ir', 'the diagrams did not pass the lint', error.problems)
  }
  if (error instanceof SnapshotNotFound) return new HttpError(404, 'not-found', error.message)
  if (error instanceof SnapshotConflict) return new HttpError(409, error.code, error.message)
  if (error instanceof DiagramError) {
    const status = error.code === 'diagram-not-found' ? 404 : 400
    return new HttpError(status, error.code, error.message)
  }
  return new HttpError(500, 'internal-error', 'the request could not be handled')
}

/** The internal HTTP API. Call `close()` on the way out. */
export function createInternalApi(deps: InternalApiDeps): Server {
  return createServer((request, response) => {
    void (async () => {
      const url = new URL(request.url ?? '/', 'http://internal')
      try {
        if (!authorized(request, deps.config.INTERNAL_TOKEN)) {
          // Nothing about the route is revealed before the caller is known.
          throw new HttpError(401, 'unauthorized', 'a valid X-Internal-Token is required')
        }
        const route = ROUTES.find(
          (candidate) => candidate.method === request.method && candidate.pattern.test(url.pathname),
        )
        if (!route) throw notFound()
        const params = route.pattern.exec(url.pathname)!.slice(1)
        const result = await route.handle({
          deps,
          params,
          url,
          body: () => readBody(request, deps.config.MAX_BODY_BYTES),
        })
        send(response, result === undefined ? 204 : 200, result)
      } catch (error) {
        const failure = statusOf(error)
        if (failure.status >= 500) log.error('internal request failed', error, { path: url.pathname })
        else log.warn('internal request refused', { path: url.pathname, status: failure.status, code: failure.code })
        send(response, failure.status, { code: failure.code, message: failure.message, issues: failure.issues })
      }
    })()
  })
}
