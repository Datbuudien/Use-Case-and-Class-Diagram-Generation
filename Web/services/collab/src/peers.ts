// What one instance has to tell the others when several serve the same documents. Updates and awareness already
// travel through the Redis extension; hanging up on the sockets of a project does not, and a socket may sit on any
// instance — the one that received the request to close it is only one of them.
import { Redis } from '@hocuspocus/extension-redis'
import { randomUUID } from 'node:crypto'
import { z } from 'zod'
import { log } from './log'
import type { CollabServer } from './server'

const CHANNEL = 'collab:control'

const Base = z.object({
  projectId: z.string().min(1),
  /** The instance that published it, which has already done the work itself. */
  from: z.string(),
})

const Control = z.discriminatedUnion('type', [
  Base.extend({ type: z.literal('close-connections') }),
  Base.extend({ type: z.literal('refresh-member'), userId: z.string().min(1) }),
])

export type Peers = {
  /** Optionally limits the reset to one authenticated member of a project: this instance's at once, the others' as soon as Redis delivers the message. */
  closeConnections: (projectId: string, userId?: string) => Promise<void>
  stop: () => Promise<void>
}

/** The Redis extension of a server, present when the instance was started with `REDIS_URL`. */
export function redisOf(server: CollabServer): Redis | undefined {
  return server.hocuspocus.configuration.extensions.find((extension): extension is Redis => extension instanceof Redis)
}

/**
 * The instances serving the same documents as this one. Without the Redis extension there are none and closing is
 * local; with it, the extension's own connection publishes and a duplicate of it listens, so no second Redis address
 * or client library is involved.
 */
export async function createPeers(server: CollabServer): Promise<Peers> {
  const { hocuspocus } = server
  const closeLocal = (projectId: string, userId?: string) => {
    if (userId === undefined) return hocuspocus.closeConnections(projectId)
    const doc = hocuspocus.documents.get(projectId)
    if (!doc) return
    // The web editor opens one dedicated socket per project. A document-level CLOSE alone
    // leaves the transport open, so the provider would not immediately request a fresh ticket.
    for (const connection of doc.connections.keys()) {
      if (connection.context.userId !== userId) continue
      connection.readOnly = true
      connection.webSocket.close(4000, 'Membership changed')
    }
  }
  const redis = redisOf(server)
  if (redis === undefined) {
    return {
      closeConnections: async (projectId, userId) => closeLocal(projectId, userId),
      stop: async () => {},
    }
  }

  const self = randomUUID()
  const subscriber = redis.pub.duplicate()
  subscriber.on('message', (channel: string, raw: string) => {
    if (channel !== CHANNEL) return
    const message = Control.safeParse(safeJson(raw))
    if (!message.success) {
      log.warn('ignored a control message that does not match the contract', { channel })
      return
    }
    // Redis hands a publisher its own messages back; that instance closed its sockets before publishing.
    if (message.data.from === self) return
    closeLocal(message.data.projectId, message.data.type === 'refresh-member' ? message.data.userId : undefined)
    log.info('closed the connections of a document at the request of another instance', {
      projectId: message.data.projectId,
    })
  })
  await subscriber.subscribe(CHANNEL)

  return {
    closeConnections: async (projectId, userId) => {
      closeLocal(projectId, userId)
      const message =
        userId === undefined
          ? { type: 'close-connections', projectId, from: self }
          : { type: 'refresh-member', projectId, userId, from: self }
      await redis.pub.publish(CHANNEL, JSON.stringify(message))
    },
    stop: async () => {
      await subscriber.unsubscribe(CHANNEL)
      subscriber.disconnect()
    },
  }
}

function safeJson(content: string): unknown {
  try {
    return JSON.parse(content)
  } catch {
    return null
  }
}
