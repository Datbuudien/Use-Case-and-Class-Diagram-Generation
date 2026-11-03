// Forgetting a deleted project. The message itself comes from the project service over RabbitMQ; what is exercised
// here is the cleanup it triggers, against a real server and a real database, because the risk is in the order of
// the steps rather than in the broker client.
import { addClassifier, listDiagrams } from '@uml/diagram-core'
import { randomUUID } from 'node:crypto'
import { afterAll, beforeAll, describe, expect, it } from 'vitest'
import { handleProjectDeleted } from '../src/events'
import { openDocument, startStack, waitFor, type CollabStack } from './support/collab-stack'

let stack: CollabStack

beforeAll(async () => {
  stack = await startStack()
}, 180_000)

afterAll(async () => stack.stop())

const countRows = async (table: 'documents' | 'snapshots', projectId: string) => {
  const result = await stack.db.query<{ count: string }>(`SELECT count(*) FROM collab.${table} WHERE project_id = $1`, [
    projectId,
  ])
  return Number(result.rows[0]!.count)
}

/** A project with a document on disk, a snapshot, and somebody editing it. */
async function usedProject() {
  const projectId = randomUUID()
  const client = await openDocument(stack, projectId, await stack.auth.token({ projectId, role: 'owner' }))
  const { value: diagrams } = await waitFor(() => {
    const found = listDiagrams(client.doc)
    return found.length === 2 ? found : undefined
  })
  addClassifier(client.doc, diagrams.find((diagram) => diagram.type === 'class')!.id, { name: 'Book' })
  await stack.internal('POST', `/internal/docs/${projectId}/snapshots`, { userId: randomUUID(), label: 'Bản lưu' })
  await waitFor(async () => ((await countRows('documents', projectId)) === 1 ? true : undefined))
  return { projectId, client }
}

describe('a project that was deleted', () => {
  it('takes its document, its snapshots and its connections with it', async () => {
    const { projectId, client } = await usedProject()
    const closed = new Promise<void>((resolve) => client.provider.on('disconnect', () => resolve()))
    expect(await countRows('snapshots', projectId)).toBe(1)

    const cleanup = await handleProjectDeleted({ server: stack.server, db: stack.db }, projectId)

    expect(cleanup).toEqual({ documents: 1, snapshots: 1 })
    expect(await countRows('documents', projectId)).toBe(0)
    expect(await countRows('snapshots', projectId)).toBe(0)
    await closed
    client.close()
  })

  /**
   * The order of the steps is the point: the document is unloaded before the rows go, so the write that Hocuspocus
   * still had pending cannot recreate the project that was just deleted.
   */
  it('stays deleted, with no pending write bringing it back', async () => {
    const { projectId, client } = await usedProject()

    await handleProjectDeleted({ server: stack.server, db: stack.db }, projectId)
    await new Promise((settle) => setTimeout(settle, 300))

    expect(await countRows('documents', projectId)).toBe(0)
    client.close()
  })

  /**
   * Hocuspocus does not unload a document while a write of it is pending, and does not write it either: the write
   * runs later, on its own, and would put the row of a deleted project back.
   */
  it('stays deleted when an edit had not been written yet', async () => {
    const { projectId, client } = await usedProject()
    const classDiagram = listDiagrams(client.doc).find((diagram) => diagram.type === 'class')!.id
    addClassifier(client.doc, classDiagram, { name: 'Late' })
    await waitFor(() =>
      stack.server.hocuspocus.debouncer.isDebounced(`onStoreDocument-${projectId}`) ? true : undefined,
    )

    await handleProjectDeleted({ server: stack.server, db: stack.db }, projectId)
    await new Promise((settle) => setTimeout(settle, 300))

    expect(await countRows('documents', projectId)).toBe(0)
    expect(stack.server.hocuspocus.documents.has(projectId)).toBe(false)
    client.close()
  })

  it('leaves every other project alone, and a second delivery changes nothing', async () => {
    const { projectId, client } = await usedProject()
    const other = await usedProject()

    await handleProjectDeleted({ server: stack.server, db: stack.db }, projectId)
    const second = await handleProjectDeleted({ server: stack.server, db: stack.db }, projectId)

    expect(second).toEqual({ documents: 0, snapshots: 0 })
    expect(await countRows('documents', other.projectId)).toBe(1)
    expect(await countRows('snapshots', other.projectId)).toBe(1)
    client.close()
    other.client.close()
  })
})
