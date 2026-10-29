import type { Server as HttpServer } from 'node:http'
import { HocuspocusProvider } from '@hocuspocus/provider'
import { PostgreSqlContainer, type StartedPostgreSqlContainer } from '@testcontainers/postgresql'
import * as Y from 'yjs'
import { loadConfig, type Config } from '../../src/config'
import { createPool, migrate, type Db } from '../../src/db'
import { createInternalApi } from '../../src/internal-api'
import { createPeers, type Peers } from '../../src/peers'
import { createCollabServer, type CollabServer } from '../../src/server'
import { FakeAuthServer } from './fake-auth'

/** Same image as the local stack in infra/docker-compose.yml. */
const POSTGRES_IMAGE = 'postgres:16.15-alpine'

/** Stands in for the secret the services share; long enough to satisfy the same check as in production. */
export const INTERNAL_TOKEN = 'internal-token-for-tests-0123456789'

export type CollabStack = {
  auth: FakeAuthServer
  db: Db
  config: Config
  /** The running server, for the handlers that take it directly rather than through HTTP. */
  server: CollabServer
  url: string
  /** Base address of the internal API, listening on a port of its own as it does in the stack. */
  internalUrl: string
  /** Calls the internal API with the shared token, the way another service does. */
  internal: (method: string, path: string, body?: unknown, token?: string | null) => Promise<Response>
  /** Restarts only the server, keeping the database, to prove a document survives a redeploy. */
  restartServer: () => Promise<void>
  stop: () => Promise<void>
}

export async function startStack(overrides: Partial<NodeJS.ProcessEnv> = {}): Promise<CollabStack> {
  const container = await new PostgreSqlContainer(POSTGRES_IMAGE).start()
  await createSchema(container)

  const auth = await FakeAuthServer.start()
  const config = loadConfig({
    PORT: '0',
    DATABASE_URL: container.getConnectionUri(),
    JWKS_URL: auth.jwksUrl,
    INTERNAL_TOKEN: INTERNAL_TOKEN,
    // Short debounce: the tests drive the store on purpose and should not wait three seconds to see it happen.
    STORE_DEBOUNCE_MS: '20',
    STORE_MAX_DEBOUNCE_MS: '100',
    ...overrides,
  })

  const db = createPool(config.DATABASE_URL)
  await migrate(db)

  let server = await listen(config, db)
  let internal = await listenInternal(config, db, server)

  const stack: CollabStack = {
    auth,
    db,
    config,
    server,
    url: `ws://127.0.0.1:${server.address.port}`,
    internalUrl: `http://127.0.0.1:${portOf(internal.http)}`,
    internal: (method, path, body, token = INTERNAL_TOKEN) =>
      callInternal(stack.internalUrl, method, path, body, token),
    async restartServer() {
      server.hocuspocus.flushPendingStores()
      await closeInternal(internal)
      await server.destroy()
      server = await listen({ ...config, PORT: server.address.port }, db)
      internal = await listenInternal(config, db, server)
      stack.server = server
      stack.url = `ws://127.0.0.1:${server.address.port}`
      stack.internalUrl = `http://127.0.0.1:${portOf(internal.http)}`
    },
    async stop() {
      await closeInternal(internal)
      await server.destroy()
      await db.end()
      await auth.stop()
      await container.stop()
    },
  }
  return stack
}

const portOf = (http: HttpServer): number => {
  const address = http.address()
  if (address === null || typeof address === 'string') throw new Error('the internal API is not listening on a port')
  return address.port
}

type Internal = { http: HttpServer; peers: Peers }

async function listenInternal(config: Config, db: Db, server: CollabServer): Promise<Internal> {
  const peers = await createPeers(server)
  const http = createInternalApi({ config, db, server, peers })
  await new Promise<void>((ready) => http.listen(0, '127.0.0.1', ready))
  return { http, peers }
}

async function closeInternal({ http, peers }: Internal): Promise<void> {
  http.close()
  await peers.stop()
}

/** One more server on the database and settings of a stack: the second instance of the scale-out tests. */
export type CollabInstance = Pick<CollabStack, 'server' | 'url' | 'internal'> & { stop: () => Promise<void> }

export async function startInstance(stack: CollabStack): Promise<CollabInstance> {
  const server = await listen(stack.config, stack.db)
  const internal = await listenInternal(stack.config, stack.db, server)
  const internalUrl = `http://127.0.0.1:${portOf(internal.http)}`
  return {
    server,
    url: `ws://127.0.0.1:${server.address.port}`,
    internal: (method, path, body, token = INTERNAL_TOKEN) => callInternal(internalUrl, method, path, body, token),
    async stop() {
      await closeInternal(internal)
      await server.destroy()
    },
  }
}

function callInternal(
  base: string,
  method: string,
  path: string,
  body?: unknown,
  token: string | null = INTERNAL_TOKEN,
) {
  return fetch(`${base}${path}`, {
    method,
    headers: {
      ...(token === null ? {} : { 'X-Internal-Token': token }),
      ...(body === undefined ? {} : { 'Content-Type': 'application/json' }),
    },
    body: body === undefined ? undefined : JSON.stringify(body),
  })
}

async function listen(config: Config, db: Db): Promise<CollabServer> {
  const server = createCollabServer({ config, db })
  await server.listen()
  return server
}

/** The service owns the `collab` schema; the container starts with none. */
async function createSchema(container: StartedPostgreSqlContainer): Promise<void> {
  const setup = createPool(container.getConnectionUri())
  try {
    await setup.query('CREATE SCHEMA IF NOT EXISTS collab')
  } finally {
    await setup.end()
  }
}

export type OpenDocument = {
  provider: HocuspocusProvider
  doc: Y.Doc
  close: () => void
}

/** Opens a document the way the browser does, and waits until it has caught up with the server. */
export async function openDocument(
  stack: Pick<CollabStack, 'url'>,
  projectId: string,
  /** A function is asked again on every re-authentication, as the browser asks the project service for a ticket. */
  token: string | (() => Promise<string>),
  timeoutMs = 10_000,
): Promise<OpenDocument> {
  const doc = new Y.Doc()
  const provider = new HocuspocusProvider({ url: stack.url, name: projectId, token, document: doc })

  await new Promise<void>((resolve, reject) => {
    const failed = setTimeout(
      () => reject(new Error(`document ${projectId} did not sync in ${timeoutMs} ms`)),
      timeoutMs,
    )
    provider.on('synced', () => {
      clearTimeout(failed)
      resolve()
    })
    provider.on('authenticationFailed', ({ reason }: { reason: string }) => {
      clearTimeout(failed)
      reject(new Error(`authentication failed: ${reason}`))
    })
  })

  return {
    provider,
    doc,
    close: () => {
      provider.destroy()
      doc.destroy()
    },
  }
}

/**
 * Resolves as soon as `read` returns something other than undefined, and reports how long that took. Polling rather
 * than a fixed sleep: the convergence test measures a real delay instead of asserting that an arbitrary wait was
 * long enough.
 */
export async function waitFor<T>(
  read: () => T | undefined | Promise<T | undefined>,
  timeoutMs = 2_000,
): Promise<{ value: T; ms: number }> {
  const start = performance.now()
  for (;;) {
    const value = await read()
    if (value !== undefined) return { value, ms: performance.now() - start }
    if (performance.now() - start > timeoutMs) throw new Error(`condition not met within ${timeoutMs} ms`)
    await new Promise((resume) => setTimeout(resume, 5))
  }
}
