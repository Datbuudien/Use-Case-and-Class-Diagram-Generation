// Two instances on one database and one Redis, as in infra/docker-compose.scale.yml. The documents themselves are
// carried by the Redis extension; what is checked here is everything that used to assume there was only one
// instance: hanging up on someone who lost access, forgetting a deleted project, and an internal call answered by
// an instance other than the one holding the socket.
import { addClassifier, listDiagrams, type DiagramInfo } from '@uml/diagram-core'
import { connect, type ChannelModel } from 'amqplib'
import { randomUUID } from 'node:crypto'
import { GenericContainer, Wait, type StartedTestContainer } from 'testcontainers'
import { afterAll, beforeAll, describe, expect, it } from 'vitest'
import { startEventConsumer, type EventConsumer } from '../src/events'
import {
  openDocument,
  startInstance,
  startStack,
  waitFor,
  type CollabInstance,
  type CollabStack,
  type OpenDocument,
} from './support/collab-stack'

/** Same images as the local stack in infra/docker-compose.yml. */
const REDIS_IMAGE = 'redis:7.4.11-alpine'
const RABBIT_IMAGE = 'rabbitmq:3.13.7-management-alpine'
const EXCHANGE = 'uml.events'

let redis: StartedTestContainer
let rabbit: StartedTestContainer
let broker: ChannelModel
let first: CollabStack
let second: CollabInstance
const consumers: EventConsumer[] = []

beforeAll(async () => {
  ;[redis, rabbit] = await Promise.all([
    new GenericContainer(REDIS_IMAGE)
      .withExposedPorts(6379)
      .withWaitStrategy(Wait.forLogMessage('Ready to accept connections'))
      .start(),
    new GenericContainer(RABBIT_IMAGE)
      // Not `guest`: RabbitMQ accepts it from loopback only, and on Linux the mapped port is not loopback.
      .withEnvironment({ RABBITMQ_DEFAULT_USER: 'collab', RABBITMQ_DEFAULT_PASS: 'collab' })
      .withExposedPorts(5672)
      .withWaitStrategy(Wait.forLogMessage('Server startup complete'))
      // RabbitMQ needs about 30 s on its own and more than the default 60 s when the other files' Postgres
      // containers start at the same time on a busy machine; the AI service's tests wait 120 s for the same line.
      .withStartupTimeout(120_000)
      .start(),
  ])
  const rabbitUrl = `amqp://collab:collab@${rabbit.getHost()}:${rabbit.getMappedPort(5672)}`
  first = await startStack({
    REDIS_URL: `redis://${redis.getHost()}:${redis.getMappedPort(6379)}`,
    RABBIT_URL: rabbitUrl,
  })
  second = await startInstance(first)
  for (const server of [first.server, second.server]) {
    consumers.push((await startEventConsumer({ server, db: first.db, config: first.config }))!)
  }
  broker = await connect(rabbitUrl)
}, 240_000)

afterAll(async () => {
  await broker?.close()
  for (const consumer of consumers) await consumer.stop()
  await second?.stop()
  await first?.stop()
  await Promise.all([redis?.stop(), rabbit?.stop()])
})

/** Somebody editing a project through one instance, with the two default diagrams arrived. */
async function editorOn(
  instance: Pick<CollabStack, 'url'>,
  projectId: string,
): Promise<{ client: OpenDocument; diagrams: DiagramInfo[]; closed: Promise<void> }> {
  // Valid once: after losing access the browser asks the project service for a new ticket and is refused one.
  let issued = false
  const ticket = await first.auth.token({ projectId, role: 'owner' })
  const client = await openDocument(instance, projectId, async () => {
    if (issued) return 'revoked'
    issued = true
    return ticket
  })
  // A server closing one document of a multiplexed socket sends a close message; the socket itself stays open.
  const closed = new Promise<void>((resolve) => client.provider.on('close', () => resolve()))
  const { value: diagrams } = await waitFor(() => {
    const found = listDiagrams(client.doc)
    return found.length === 2 ? found : undefined
  }, 5_000)
  return { client, diagrams, closed }
}

const classDiagramOf = (diagrams: readonly DiagramInfo[]) => diagrams.find((diagram) => diagram.type === 'class')!.id

const countDocuments = async (projectId: string) => {
  const result = await first.db.query<{ count: string }>(
    'SELECT count(*) FROM collab.documents WHERE project_id = $1',
    [projectId],
  )
  return Number(result.rows[0]!.count)
}

/** Settles whether a promise has resolved within a time, without failing either way. */
const within = (promise: Promise<void>, ms: number) =>
  Promise.race([promise.then(() => true), new Promise<boolean>((resolve) => setTimeout(() => resolve(false), ms))])

describe('two collaboration instances', () => {
  it('refreshes both sessions of only the changed member across instances', async () => {
    const projectId = randomUUID()
    const userId = randomUUID()
    let role: 'editor' | 'viewer' = 'viewer'
    const ticket = () => first.auth.token({ projectId, userId, role })
    const local = await openDocument(first, projectId, ticket)
    const remote = await openDocument(second, projectId, ticket)
    const other = await editorOn(second, projectId)
    const otherProject = randomUUID()
    const elsewhere = await openDocument(
      first,
      otherProject,
      await first.auth.token({ projectId: otherProject, userId, role }),
    )
    let unrelatedCloses = 0
    for (const client of [other.client, elsewhere])
      client.provider.on('close', () => {
        unrelatedCloses++
      })
    try {
      for (const next of ['editor', 'viewer'] as const) {
        role = next
        const scope = next === 'editor' ? 'read-write' : 'readonly'
        const start = performance.now()
        const response = await first.internal('POST', `/internal/docs/${projectId}/members/${userId}/disconnect`)
        expect(response.status).toBe(204)
        await waitFor(
          () =>
            [local, remote].every(({ provider }) => provider.authorizedScope === scope && provider.synced)
              ? true
              : undefined,
          5000,
        )
        console.info('Member refresh ms', next, Math.round(performance.now() - start))
        expect(unrelatedCloses).toBe(0)
      }
    } finally {
      for (const client of [local, remote, other.client, elsewhere]) client.close()
    }
  })

  it('hang up on a socket held by the instance that did not receive the disconnect call', async () => {
    const projectId = randomUUID()
    const target = await editorOn(second, projectId)
    const bystander = await editorOn(second, randomUUID())

    const response = await first.internal('POST', `/internal/docs/${projectId}/disconnect`)

    expect(response.status).toBe(204)
    expect(await within(target.closed, 5_000)).toBe(true)
    // Only the project named in the call.
    expect(await within(bystander.closed, 300)).toBe(false)
    target.client.close()
    bystander.client.close()
  })

  it('apply through one instance what somebody editing on the other one sees', async () => {
    const projectId = randomUUID()
    const { client, diagrams } = await editorOn(second, projectId)
    const classDiagram = classDiagramOf(diagrams)
    const ir = {
      schemaVersion: '1.2',
      classes: [{ id: 'c1', name: 'Book', kind: 'class', isAbstract: false, attributes: [], methods: [] }],
      relations: [],
      constraints: [],
    }

    const response = await first.internal('POST', `/internal/docs/${projectId}/apply`, {
      jobId: randomUUID(),
      userId: randomUUID(),
      diagrams: [{ type: 'class', diagramId: classDiagram, ir, mode: 'replace' }],
    })

    expect(response.status).toBe(200)
    await waitFor(() => (JSON.stringify(client.doc.toJSON()).includes('"Book"') ? true : undefined), 5_000)
    client.close()
  })

  /**
   * The message reaches both instances, each closes its own sockets and unloads its own copy before the rows go — so
   * the write the other instance still had pending cannot bring the project back.
   */
  it('both forget a deleted project, and it stays deleted', async () => {
    const projectId = randomUUID()
    const onFirst = await editorOn(first, projectId)
    const onSecond = await editorOn(second, projectId)
    await waitFor(async () => ((await countDocuments(projectId)) === 1 ? true : undefined), 5_000)
    // Edits on both sides that neither instance has written yet.
    addClassifier(onFirst.client.doc, classDiagramOf(onFirst.diagrams), { name: 'Shelf' })
    addClassifier(onSecond.client.doc, classDiagramOf(onSecond.diagrams), { name: 'Loan' })

    const channel = await broker.createChannel()
    channel.publish(
      EXCHANGE,
      'project.deleted',
      Buffer.from(JSON.stringify({ eventId: randomUUID(), type: 'project.deleted', payload: { projectId } })),
    )
    await channel.close()

    expect(await within(onFirst.closed, 5_000)).toBe(true)
    expect(await within(onSecond.closed, 5_000)).toBe(true)
    await waitFor(
      () =>
        !first.server.hocuspocus.documents.has(projectId) && !second.server.hocuspocus.documents.has(projectId)
          ? true
          : undefined,
      5_000,
    )
    // Longer than the Redis extension holds a document after its last store.
    await new Promise((settle) => setTimeout(settle, 1_500))
    expect(await countDocuments(projectId)).toBe(0)
    onFirst.client.close()
    onSecond.client.close()
  })
})
