// What one instance has to tell the others when several serve the same documents. Updates and awareness already
// travel through the Redis extension; hanging up on the sockets of a project does not, and a socket may sit on any
// instance — the one that received the request to close it is only one of them.
import { Redis } from '@hocuspocus/extension-redis'
import { randomUUID } from 'node:crypto'
import { z } from 'zod'
import { log } from './log'
import type { CollabServer } from './server'

const CHANNEL = 'collab:control'

const Control = z.object({
  type: z.literal('close-connections'),
  projectId: z.string().min(1),
  /** The instance that published it, which has already done the work itself. */
  from: z.string(),
})

export type Peers = {
  /** Closes every socket of a project: this instance's at once, the others' as soon as Redis delivers the message. */
  closeConnections: (projectId: string) => Promise<void>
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
  const redis = redisOf(server)
  if (redis === undefined) {
    return {
      closeConnections: async (projectId) => hocuspocus.closeConnections(projectId),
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
    hocuspocus.closeConnections(message.data.projectId)
    log.info('closed the connections of a document at the request of another instance', {
      projectId: message.data.projectId,
    })
  })
  await subscriber.subscribe(CHANNEL)

  return {
    closeConnections: async (projectId) => {
      hocuspocus.closeConnections(projectId)
      await redis.pub.publish(CHANNEL, JSON.stringify({ type: 'close-connections', projectId, from: self }))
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
