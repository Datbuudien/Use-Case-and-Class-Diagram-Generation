// Messages this service listens for. There is one: a project that has been deleted takes its document and its
// snapshots with it, and anyone still editing it is hung up on.
import type { Document } from '@hocuspocus/server'
import { connect, type ChannelModel, type ConsumeMessage } from 'amqplib'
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
 * <p>The order is what keeps a deleted project from coming back: the document is closed, whatever was pending is
 * written and the document unloaded, and only then are the rows removed. Hocuspocus will not unload a document with a
 * write pending — nor run that write — so unloading alone would leave the debounced write to run after the delete and
 * recreate the row.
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
  if (open) {
    await settlePendingWrites(deps.server, open)
    await hocuspocus.unloadDocument(open)
  }

  const documents = await deps.db.query('DELETE FROM collab.documents WHERE project_id = $1', [projectId])
  const snapshots = await deleteSnapshotsOf(deps.db, projectId)
  const cleanup = { documents: documents.rowCount ?? 0, snapshots }
  log.info('forgot a deleted project', { projectId, ...cleanup })
  return cleanup
}

/** How long a cleanup waits for a write already under way, a little more than the Redis lock of a store lasts. */
const SETTLE_TIMEOUT_MS = 5_000

/**
 * Runs the write Hocuspocus has scheduled for a document now and waits for every write of it to finish. A write
 * already running (the library starts one itself when the last socket closes) has no handle to await, so it is
 * polled for; a socket that reconnected in the meantime keeps the document open and ends the wait at the timeout.
 */
async function settlePendingWrites(server: CollabServer, document: Document): Promise<void> {
  const { hocuspocus } = server
  const id = `onStoreDocument-${document.name}`
  const deadline = Date.now() + SETTLE_TIMEOUT_MS
  while (!hocuspocus.shouldUnloadDocument(document) && Date.now() < deadline) {
    await (hocuspocus.debouncer.executeNow(id) ?? new Promise((resume) => setTimeout(resume, 10)))
  }
}

export type EventConsumer = { stop: () => Promise<void> }

/**
 * Subscribes to `project.deleted`. Absent a broker address the service simply does not listen — a machine running
 * without RabbitMQ keeps documents of deleted projects, which is a leak of disk, not of data.
 *
 * <p>The durable queue is shared, so a message published while every instance is down still arrives. When several
 * instances serve the same documents (`REDIS_URL` set), it reaches only one of them, while each holds its own sockets
 * and its own loaded copy — which another instance cannot close or unload, and which would write the row back after
 * that instance deleted it. So each instance also binds a queue of its own, gone when it stops, and runs the whole
 * cleanup for what it holds. Every instance deletes the rows after its own copy is unloaded, so the last delete comes
 * after the last write, in whatever order the instances get there.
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
  const queues = [QUEUE]
  if (config.REDIS_URL !== undefined) {
    const own = await channel.assertQueue('', { exclusive: true, autoDelete: true })
    queues.push(own.queue)
  }
  for (const queue of queues) await channel.bindQueue(queue, config.EVENTS_EXCHANGE, ROUTING_KEY)
  await channel.prefetch(1)

  // One cleanup at a time: the same message arrives on both queues of an instance, and two unloads of one document
  // running side by side would each write it.
  let previous = Promise.resolve()
  const consume = (message: ConsumeMessage) => {
    const parsed = ProjectDeleted.safeParse(safeJson(message.content))
    if (!parsed.success) {
      log.warn('ignored a message that does not match the contract', { routingKey: message.fields.routingKey })
      channel.ack(message)
      return
    }
    const { projectId } = parsed.data.payload
    previous = previous
      .then(async () => {
        try {
          await handleProjectDeleted(deps, projectId)
          channel.ack(message)
        } catch (error) {
          log.error('could not forget a deleted project', error, { projectId })
          // Sent back for another try: the project really is gone, and giving up would leave the document behind.
          channel.nack(message, false, true)
        }
      })
      // Only the channel itself can fail here (closed under the message); the broker redelivers what was not acked,
      // and the next message must not be held up behind a rejected promise.
      .catch((error: unknown) => log.error('could not settle a project-deleted message', error, { projectId }))
  }
  for (const queue of queues) {
    await channel.consume(queue, (message) => {
      if (message) consume(message)
    })
  }

  log.info('listening for deleted projects', { queues, exchange: config.EVENTS_EXCHANGE })
  return {
    stop: async () => {
      await previous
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
