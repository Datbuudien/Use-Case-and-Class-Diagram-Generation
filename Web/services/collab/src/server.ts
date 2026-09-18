import { Redis } from '@hocuspocus/extension-redis'
import { Server, type Extension } from '@hocuspocus/server'
import type { IncomingMessage, ServerResponse } from 'node:http'
import { createTokenVerifier, TokenRejected, type CollabContext, type VerifyCollabToken } from './auth'
import type { Config } from './config'
import type { Db } from './db'
import { ensureInitialDiagrams } from './document'
import { log } from './log'
import { createPersistence } from './persistence'

export type CollabServer = Server<CollabContext>

export type CollabServerOptions = {
  config: Config
  db: Db
  /** Overridden in tests that check the server's behaviour rather than the key set of the auth service. */
  verifyToken?: VerifyCollabToken
}

export function createCollabServer({ config, db, verifyToken }: CollabServerOptions): CollabServer {
  const verify = verifyToken ?? createTokenVerifier(config)
  const extensions: Extension[] = [createPersistence(db)]

  if (config.REDIS_URL !== undefined) {
    const url = new URL(config.REDIS_URL)
    extensions.push(
      new Redis({
        host: url.hostname,
        port: Number(url.port === '' ? 6379 : url.port),
        prefix: 'collab',
      }),
    )
    log.info('scale-out enabled: documents are shared through Redis')
  }

  return new Server<CollabContext>({
    port: config.PORT,
    // The library logs a banner and every connection; this service writes its own JSON lines instead.
    quiet: true,
    debounce: config.STORE_DEBOUNCE_MS,
    maxDebounce: config.STORE_MAX_DEBOUNCE_MS,
    websocketOptions: { maxPayload: config.MAX_MESSAGE_BYTES },
    extensions,

    /**
     * The only gate. A socket is accepted for one project, named by the token, and a viewer's messages are dropped
     * by the library rather than trusted to the client not to send them.
     */
    async onAuthenticate({ token, documentName, connectionConfig, socketId }) {
      try {
        const context = await verify(token, documentName)
        if (context.role === 'viewer') connectionConfig.readOnly = true
        log.info('connection authenticated', {
          projectId: context.projectId,
          userId: context.userId,
          role: context.role,
          socketId,
        })
        return context
      } catch (error) {
        log.warn('connection refused', {
          documentName,
          socketId,
          reason: error instanceof TokenRejected ? error.message : 'token could not be verified',
        })
        throw error
      }
    },

    /** A project that has never been opened starts with one diagram of each kind. */
    async afterLoadDocument({ document, documentName }) {
      if (ensureInitialDiagrams(document)) {
        log.info('created the initial diagrams', { projectId: documentName })
      }
    },

    /** Kept on the WebSocket port so the container has something to answer a health check with. */
    async onRequest({ request, response }) {
      if (request.url === '/health') {
        respond(response, 200, { status: 'UP' })
        // Throwing a falsy value is how the library is told the response has been written: its request handler
        // swallows it, where returning normally would make it append its own "Welcome to Hocuspocus!" answer.
        throw null
      }
    },
  })
}

function respond(response: ServerResponse<IncomingMessage>, status: number, body: unknown): void {
  const payload = JSON.stringify(body)
  response.writeHead(status, { 'Content-Type': 'application/json', 'Content-Length': Buffer.byteLength(payload) })
  response.end(payload)
}
