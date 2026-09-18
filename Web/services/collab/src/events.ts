// Messages this service listens for. There is one: a project that has been deleted takes its document and its
// snapshots with it, and anyone still editing it is hung up on.
import { connect, type ChannelModel } from 'amqplib'
import { z } from 'zod'
import type { Config } from './config'
import type { Db } from './db'
import { log } from './log'
import type { CollabServer } from './server'
import { deleteSnapshotsOf } from './snapshots'

const QUEUE = 'collab.project-deleted'
const ROUTING_KEY = 'project.deleted'

/** The envelope every message of the platform shares; only what this consumer reads is described. */
const ProjectDeleted = z.object({
  eventId: z.string(),
  type: z.literal(ROUTING_KEY),
  payload: z.object({ projectId: z.string().uuid() }),
})

export type Cleanup = { documents: number; snapshots: number }

/**
 * Forgets a project.
 *
 * <p>The order is what keeps a deleted project from coming back: the document is closed and unloaded first, which
 * writes whatever was pending, and only then are the rows removed. Deleting first would leave a debounced write to
 * run afterwards and recreate the row.
 *
 * <p>Deleting twice is the same as deleting once, which is what makes a redelivered message harmless.
 */
export async function handleProjectDeleted(
  deps: { server: CollabServer; db: Db },
  projectId: string,
): Promise<Cleanup> {
  const { hocuspocus } = deps.server
  hocuspocus.closeConnections(projectId)

  const open = hocuspocus.documents.get(projectId)
  if (open) await hocuspocus.unloadDocument(open)

  const documents = await deps.db.query('DELETE FROM collab.documents WHERE project_id = $1', [projectId])
  const snapshots = await deleteSnapshotsOf(deps.db, projectId)
  const cleanup = { documents: documents.rowCount ?? 0, snapshots }
  log.info('forgot a deleted project', { projectId, ...cleanup })
  return cleanup
}

export type EventConsumer = { stop: () => Promise<void> }

/**
 * Subscribes to `project.deleted`. Absent a broker address the service simply does not listen — a machine running
 * without RabbitMQ keeps documents of deleted projects, which is a leak of disk, not of data.
 *
 * <p>A message that cannot be understood is acknowledged rather than requeued: nothing about it will be different
 * the second time, and a poison message would otherwise be redelivered for ever.
 */
export async function startEventConsumer(
  deps: { server: CollabServer; db: Db; config: Config },
  connection?: ChannelModel,
): Promise<EventConsumer | null> {
  const { config } = deps
  if (config.RABBIT_URL === undefined) {
    log.info('no broker configured; deleted projects will keep their documents')
    return null
  }

  const client = connection ?? (await connect(config.RABBIT_URL))
  const channel = await client.createChannel()
  await channel.assertExchange(config.EVENTS_EXCHANGE, 'topic', { durable: true })
  await channel.assertQueue(QUEUE, { durable: true })
  await channel.bindQueue(QUEUE, config.EVENTS_EXCHANGE, ROUTING_KEY)
  await channel.prefetch(1)

  await channel.consume(QUEUE, (message) => {
    if (!message) return
    void (async () => {
      const parsed = ProjectDeleted.safeParse(safeJson(message.content))
      if (!parsed.success) {
        log.warn('ignored a message that does not match the contract', { routingKey: message.fields.routingKey })
        channel.ack(message)
        return
      }
      try {
        await handleProjectDeleted(deps, parsed.data.payload.projectId)
        channel.ack(message)
      } catch (error) {
        log.error('could not forget a deleted project', error, { projectId: parsed.data.payload.projectId })
        // Sent back for another try: the project really is gone, and giving up would leave the document behind.
        channel.nack(message, false, true)
      }
    })()
  })

  log.info('listening for deleted projects', { queue: QUEUE, exchange: config.EVENTS_EXCHANGE })
  return {
    stop: async () => {
      await channel.close()
      if (!connection) await client.close()
    },
  }
}

function safeJson(content: Buffer): unknown {
  try {
    return JSON.parse(content.toString('utf8'))
  } catch {
    return null
  }
}
