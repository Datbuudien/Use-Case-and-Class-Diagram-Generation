// The internal API end to end: a real server, a real Postgres and a browser client open on the document, because
// what matters about an apply is not only what ends up in the database but that the people editing see it.
import {
  boundaryFrame,
  getAiBatches,
  listDiagrams,
  readDiagramSnapshot,
  setBoundaryFrame,
  setEdgeAnchors,
  unpinEdge,
  type DiagramInfo,
} from '@uml/diagram-core'
import { randomUUID } from 'node:crypto'
import { afterAll, beforeAll, describe, expect, it } from 'vitest'
import type * as Y from 'yjs'
import type { Change } from '../src/change-set'
import { openDocument, startStack, waitFor, type CollabStack, type OpenDocument } from './support/collab-stack'

let stack: CollabStack

beforeAll(async () => {
  stack = await startStack()
}, 180_000)

afterAll(async () => stack.stop())

const libraryIr = {
  schemaVersion: '1.2',
  system: { name: 'Library' },
  actors: [{ id: 'a1', name: 'Member', kind: 'primary' }],
  useCases: [{ id: 'uc1', name: 'Borrow Book', description: 'A member borrows a book.' }],
  relations: [{ id: 'r1', type: 'association', from: 'a1', to: 'uc1' }],
  constraints: [],
}

const modelIr = {
  schemaVersion: '1.2',
  classes: [
    {
      id: 'c1',
      name: 'Book',
      kind: 'class',
      isAbstract: false,
      attributes: [{ name: 'title', type: 'String', visibility: 'private' }],
      methods: [],
    },
  ],
  relations: [],
  constraints: [],
}

type ApplyResponse = {
  snapshotId: string
  batchId: string
  diagrams: { diagramId: string; type: string; idToKey: Record<string, string>; layoutKeys: string[] }[]
  changeSet: Change[]
}

/** A project with somebody's editor open on it, which is the state every one of these calls has to work in. */
async function openProject(): Promise<{ projectId: string; client: OpenDocument; diagrams: DiagramInfo[] }> {
  const projectId = randomUUID()
  const client = await openDocument(stack, projectId, await stack.auth.token({ projectId, role: 'owner' }))
  const { value: diagrams } = await waitFor(() => {
    const found = listDiagrams(client.doc)
    return found.length === 2 ? found : undefined
  })
  return { projectId, client, diagrams }
}

const diagramOf = (diagrams: readonly DiagramInfo[], type: 'usecase' | 'class') =>
  diagrams.find((diagram) => diagram.type === type)!.id

const apply = (projectId: string, diagrams: unknown[], jobId = randomUUID()) =>
  stack.internal('POST', `/internal/docs/${projectId}/apply`, { jobId, userId: randomUUID(), diagrams })

const summary = (changes: readonly Change[]) => changes.map((change) => `${change.op} ${change.kind} ${change.name}`)

const batchesOf = (doc: Y.Doc) => [...getAiBatches(doc).values()]

describe('the internal API', () => {
  it('refuses a caller without the shared token, before it looks at the route', async () => {
    const projectId = randomUUID()

    const anonymous = await stack.internal('GET', `/internal/docs/${projectId}/snapshots`, undefined, null)
    const wrong = await stack.internal('GET', `/internal/docs/${projectId}/snapshots`, undefined, 'not-the-token')
    const unknownRoute = await stack.internal('GET', `/internal/docs/${projectId}/nonsense`, undefined, null)

    expect(anonymous.status).toBe(401)
    expect(wrong.status).toBe(401)
    // An unknown path answers 401 as well: an unauthenticated caller learns nothing about what exists.
    expect(unknownRoute.status).toBe(401)
  })

  it('answers 404 for a path it does not serve', async () => {
    const response = await stack.internal('GET', `/internal/docs/${randomUUID()}/nonsense`)

    expect(response.status).toBe(404)
  })
})

describe('when documents were last edited', () => {
  const editedAt = async (projectId: string) => {
    const response = await stack.internal('POST', '/internal/docs/updated-at', { projectIds: [projectId] })
    expect(response.status).toBe(200)
    return ((await response.json()) as { updatedAt: Record<string, string> }).updatedAt[projectId]
  }

  it('moves with an edit, not with a read, and leaves out a project without a document', async () => {
    const { projectId, client, diagrams } = await openProject()
    const { value: opened } = await waitFor(() => editedAt(projectId))
    client.close()

    // Reading loads the stored document and writes it back when the connection closes.
    expect((await stack.internal('GET', `/internal/docs/${projectId}/ir?type=class`)).status).toBe(200)
    expect(await editedAt(projectId)).toBe(opened)

    await apply(projectId, [
      { type: 'usecase', diagramId: diagramOf(diagrams, 'usecase'), ir: libraryIr, mode: 'replace' },
    ])
    const { value: edited } = await waitFor(async () => {
      const at = await editedAt(projectId)
      return at !== opened ? at : undefined
    })
    expect(Date.parse(edited!)).toBeGreaterThan(Date.parse(opened!))
    expect(await editedAt(randomUUID())).toBeUndefined()
  })
})

describe('reading the IR', () => {
  it('returns the live diagram, by id and by type', async () => {
    const { projectId, client, diagrams } = await openProject()
    const classDiagram = diagramOf(diagrams, 'class')

    const byType = await stack.internal('GET', `/internal/docs/${projectId}/ir?type=class`)
    const byId = await stack.internal('GET', `/internal/docs/${projectId}/ir?diagramId=${classDiagram}`)

    const body = (await byType.json()) as { diagramId: string; diagramType: string; ir: { classes: unknown[] } }
    expect(byType.status).toBe(200)
    expect(body).toMatchObject({ diagramId: classDiagram, diagramType: 'class' })
    expect(body.ir.classes).toEqual([])
    expect(((await byId.json()) as { diagramId: string }).diagramId).toBe(classDiagram)
    client.close()
  })

  it('asks the caller to name a diagram', async () => {
    const { projectId, client } = await openProject()

    const response = await stack.internal('GET', `/internal/docs/${projectId}/ir`)

    expect(response.status).toBe(400)
    client.close()
  })
})

describe('applying what the model produced', () => {
  it('writes both diagrams, reaches the open editor, and reports what changed', async () => {
    const { projectId, client, diagrams } = await openProject()
    const jobId = randomUUID()

    const response = await apply(
      projectId,
      [
        { type: 'usecase', diagramId: diagramOf(diagrams, 'usecase'), ir: libraryIr, mode: 'replace' },
        { type: 'class', diagramId: diagramOf(diagrams, 'class'), ir: modelIr, mode: 'replace' },
      ],
      jobId,
    )
    const body = (await response.json()) as ApplyResponse

    expect(response.status).toBe(200)
    expect(body.snapshotId).toMatch(/^[0-9a-f-]{36}$/)
    // The system of a new project is named after its diagram, so giving it the name the model chose is a change of
    // its own; everything else is new.
    expect(summary(body.changeSet)).toEqual([
      'updated system Library',
      'added actor Member',
      'added usecase Borrow Book',
      'added relation association',
      'added class Book',
    ])
    expect(body.changeSet.filter((change) => change.op !== 'added')).toHaveLength(1)
    expect(body.diagrams.flatMap((diagram) => diagram.layoutKeys).length).toBeGreaterThan(0)

    const { value: names } = await waitFor(() => {
      const snapshot = readDiagramSnapshot(client.doc, diagramOf(diagrams, 'class'))
      return snapshot.nodes.length > 0 ? snapshot.nodes.map((node) => node.name) : undefined
    })
    expect(names).toContain('Book')

    const { value: batch } = await waitFor(() => batchesOf(client.doc)[0])
    expect(batch.get('jobId')).toBe(jobId)
    // Actor, use case, Book — and the system boundary, which the model renamed.
    expect((batch.get('nodeKeys') as string[]).length).toBe(4)
    expect((batch.get('edgeKeys') as string[]).length).toBe(1)
    expect((batch.get('changeSet') as Change[]).length).toBe(body.changeSet.length)

    client.close()
  })

  it('takes a before_ai snapshot of the state it is about to replace', async () => {
    const { projectId, client, diagrams } = await openProject()

    await apply(projectId, [{ type: 'class', diagramId: diagramOf(diagrams, 'class'), ir: modelIr, mode: 'replace' }])
    const listed = await stack.internal('GET', `/internal/docs/${projectId}/snapshots`)
    const { snapshots } = (await listed.json()) as {
      snapshots: { id: string; reason: string; jobId: string | null; diagrams: { name: string }[] }[]
    }

    expect(snapshots).toHaveLength(1)
    expect(snapshots[0]).toMatchObject({ reason: 'before_ai' })
    expect(snapshots[0]!.jobId).toMatch(/^[0-9a-f-]{36}$/)
    // Taken before the write: the class the apply added is not in it.
    expect(snapshots[0]!.diagrams).toHaveLength(2)
    client.close()
  })

  it('reports an update and a deletion once each on a second apply', async () => {
    const { projectId, client, diagrams } = await openProject()
    const classDiagram = diagramOf(diagrams, 'class')
    const first = (await (
      await apply(projectId, [{ type: 'class', diagramId: classDiagram, ir: modelIr, mode: 'replace' }])
    ).json()) as ApplyResponse

    const edited = {
      ...modelIr,
      classes: [
        {
          ...modelIr.classes[0]!,
          name: 'Publication',
          attributes: [],
        },
      ],
    }
    const second = (await (
      await apply(projectId, [
        { type: 'class', diagramId: classDiagram, ir: edited, mode: 'replace', idToKey: first.diagrams[0]!.idToKey },
      ])
    ).json()) as ApplyResponse

    expect(summary(second.changeSet)).toEqual(['updated class Publication', 'deleted attribute title'])
    client.close()
  })

  it('says nothing changed when the same diagram is applied twice', async () => {
    const { projectId, client, diagrams } = await openProject()
    const classDiagram = diagramOf(diagrams, 'class')
    const first = (await (
      await apply(projectId, [{ type: 'class', diagramId: classDiagram, ir: modelIr, mode: 'replace' }])
    ).json()) as ApplyResponse

    const again = (await (
      await apply(projectId, [
        { type: 'class', diagramId: classDiagram, ir: modelIr, mode: 'replace', idToKey: first.diagrams[0]!.idToKey },
      ])
    ).json()) as ApplyResponse

    expect(again.changeSet).toEqual([])
    client.close()
  })

  it('refuses an IR that does not pass the lint and leaves the document alone', async () => {
    const { projectId, client, diagrams } = await openProject()
    const classDiagram = diagramOf(diagrams, 'class')
    // A relation pointing at a class that is not in the diagram: the kind of thing a model produces.
    const broken = {
      ...modelIr,
      relations: [{ id: 'e1', type: 'association', from: 'c1', to: 'c9', fromMultiplicity: '1', toMultiplicity: '1' }],
    }

    const response = await apply(projectId, [{ type: 'class', diagramId: classDiagram, ir: broken, mode: 'replace' }])
    const body = (await response.json()) as { code: string; issues: { code: string; path: string }[] }

    expect(response.status).toBe(422)
    expect(body.code).toBe('invalid-ir')
    expect(body.issues.map((issue) => issue.code)).toContain('missing-endpoint')
    expect(body.issues[0]!.path).toMatch(/^diagrams\[0\]\./)

    expect(readDiagramSnapshot(client.doc, classDiagram).nodes).toEqual([])
    const listed = await stack.internal('GET', `/internal/docs/${projectId}/snapshots`)
    expect(((await listed.json()) as { snapshots: unknown[] }).snapshots).toEqual([])
    client.close()
  })

  it('refuses an unknown diagram before it writes any of the others', async () => {
    const { projectId, client, diagrams } = await openProject()
    const classDiagram = diagramOf(diagrams, 'class')

    const response = await apply(projectId, [
      { type: 'class', diagramId: classDiagram, ir: modelIr, mode: 'replace' },
      { type: 'usecase', diagramId: 'not-a-diagram', ir: libraryIr, mode: 'replace' },
    ])

    expect(response.status).toBe(404)
    // A Yjs transaction cannot be undone, so the check has to come first: the class diagram is untouched.
    expect(readDiagramSnapshot(client.doc, classDiagram).nodes).toEqual([])
    client.close()
  })

  it('refuses a body that does not match the contract', async () => {
    const { projectId, client } = await openProject()

    const response = await stack.internal('POST', `/internal/docs/${projectId}/apply`, { jobId: 'not-a-uuid' })

    expect(response.status).toBe(400)
    expect(((await response.json()) as { code: string }).code).toBe('invalid-request')
    client.close()
  })
})

describe('previewing an apply', () => {
  const preview = (projectId: string, diagrams: unknown[]) =>
    stack.internal('POST', `/internal/docs/${projectId}/preview`, {
      jobId: randomUUID(),
      userId: randomUUID(),
      diagrams,
    })

  it('reports the change set the apply then produces, and writes nothing until then', async () => {
    const { projectId, client, diagrams } = await openProject()
    const request = [
      { type: 'usecase', diagramId: diagramOf(diagrams, 'usecase'), ir: libraryIr, mode: 'replace' },
      { type: 'class', diagramId: diagramOf(diagrams, 'class'), ir: modelIr, mode: 'replace' },
    ]

    const response = await preview(projectId, request)
    const body = (await response.json()) as {
      diagrams: { diagramId: string | null; type: string }[]
      changeSet: Change[]
    }

    expect(response.status).toBe(200)
    expect(body.diagrams).toEqual([
      { diagramId: diagramOf(diagrams, 'usecase'), type: 'usecase' },
      { diagramId: diagramOf(diagrams, 'class'), type: 'class' },
    ])
    // Nothing reached the document, the snapshots or the AI batches.
    expect(readDiagramSnapshot(client.doc, diagramOf(diagrams, 'class')).nodes).toHaveLength(0)
    expect(batchesOf(client.doc)).toHaveLength(0)
    const listed = (await (await stack.internal('GET', `/internal/docs/${projectId}/snapshots`)).json()) as {
      snapshots: unknown[]
    }
    expect(listed.snapshots).toHaveLength(0)

    const applied = (await (await apply(projectId, request)).json()) as ApplyResponse
    expect(summary(body.changeSet)).toEqual(summary(applied.changeSet))
    client.close()
  })

  it('previews an edit of what is there as an update', async () => {
    const { projectId, client, diagrams } = await openProject()
    const classDiagram = diagramOf(diagrams, 'class')
    const first = (await (
      await apply(projectId, [{ type: 'class', diagramId: classDiagram, ir: modelIr, mode: 'replace' }])
    ).json()) as ApplyResponse
    const renamed = { ...modelIr, classes: [{ ...modelIr.classes[0]!, name: 'Publication' }] }

    const response = await preview(projectId, [
      { type: 'class', diagramId: classDiagram, ir: renamed, mode: 'replace', idToKey: first.diagrams[0]!.idToKey },
    ])

    expect(summary(((await response.json()) as { changeSet: Change[] }).changeSet)).toEqual([
      'updated class Publication',
    ])
    // The live diagram still has the old name.
    expect(readDiagramSnapshot(client.doc, classDiagram).nodes.map((node) => node.name)).toEqual(['Book'])
    client.close()
  })

  it('refuses what an apply refuses: a broken IR, an unknown diagram', async () => {
    const { projectId, client, diagrams } = await openProject()
    const broken = { ...modelIr, classes: [{ ...modelIr.classes[0]!, name: 'book' }, { ...modelIr.classes[0]! }] }

    const refused = await preview(projectId, [
      { type: 'class', diagramId: diagramOf(diagrams, 'class'), ir: broken, mode: 'replace' },
    ])
    expect(refused.status).toBe(422)
    const missing = await preview(projectId, [
      { type: 'class', diagramId: 'NoSuchDiagram', ir: modelIr, mode: 'replace' },
    ])
    expect(missing.status).toBe(404)
    client.close()
  })
})

describe('snapshots', () => {
  it('takes one on request and puts the document back where it was, for everyone watching', async () => {
    const { projectId, client, diagrams } = await openProject()
    const classDiagram = diagramOf(diagrams, 'class')
    const first = (await (
      await apply(projectId, [{ type: 'class', diagramId: classDiagram, ir: modelIr, mode: 'replace' }])
    ).json()) as ApplyResponse
    await waitFor(() => (readDiagramSnapshot(client.doc, classDiagram).nodes.length === 1 ? true : undefined))

    const taken = await stack.internal('POST', `/internal/docs/${projectId}/snapshots`, {
      userId: randomUUID(),
      label: 'Bản A',
    })
    const { id: manualId } = (await taken.json()) as { id: string; reason: string }

    // Someone (or the AI) moves on, then the snapshot is restored.
    const laterIr = {
      ...modelIr,
      classes: [
        { ...modelIr.classes[0]!, name: 'Publication', attributes: [] },
        { id: 'c2', name: 'Member', kind: 'class', isAbstract: false, attributes: [], methods: [] },
      ],
    }
    await apply(projectId, [
      { type: 'class', diagramId: classDiagram, ir: laterIr, mode: 'replace', idToKey: first.diagrams[0]!.idToKey },
    ])
    await waitFor(() => (readDiagramSnapshot(client.doc, classDiagram).nodes.length === 2 ? true : undefined))

    const restored = await stack.internal('POST', `/internal/docs/${projectId}/snapshots/${manualId}/restore`, {
      userId: randomUUID(),
      save: null,
    })
    const body = (await restored.json()) as {
      savedSnapshotId: string | null
      restoredFrom: string
      diagrams: unknown[]
    }

    expect(restored.status).toBe(200)
    expect(body.restoredFrom).toBe(manualId)
    expect(body.savedSnapshotId).toBeNull()

    // The editor that was open all along sees the document as it was, not a second copy merged on top.
    const { value: nodes } = await waitFor(() => {
      const found = readDiagramSnapshot(client.doc, classDiagram).nodes
      return found.length === 1 ? found : undefined
    })
    expect(nodes.map((node) => node.name)).toEqual(['Book'])

    const listed = await stack.internal('GET', `/internal/docs/${projectId}/snapshots`)
    const { snapshots } = (await listed.json()) as { snapshots: { reason: string }[] }
    // Newest first: the apply that moved on, the snapshot asked for, and the first apply. Nothing was kept of the
    // replaced state, because the restore was told not to.
    expect(snapshots.map((snapshot) => snapshot.reason)).toEqual(['before_ai', 'manual', 'before_ai'])
    client.close()
  })

  it('puts back where relations were pinned and the size given to the boundary', async () => {
    const { projectId, client, diagrams } = await openProject()
    const usecase = diagramOf(diagrams, 'usecase')
    const first = (await (
      await apply(projectId, [{ type: 'usecase', diagramId: usecase, ir: libraryIr, mode: 'replace' }])
    ).json()) as ApplyResponse
    const edge = first.diagrams[0]!.idToKey.r1!
    await waitFor(() => (readDiagramSnapshot(client.doc, usecase).edges.length === 1 ? true : undefined))
    // A second editor proves each change has gone through the server before the next request.
    const other = await openDocument(stack, projectId, await stack.auth.token({ projectId, role: 'owner' }))
    const seenByOther = (check: (snapshot: ReturnType<typeof readDiagramSnapshot>) => boolean) =>
      waitFor(() => {
        const found = listDiagrams(other.doc).some((diagram) => diagram.id === usecase)
        return found && check(readDiagramSnapshot(other.doc, usecase)) ? true : undefined
      })
    setEdgeAnchors(client.doc, usecase, edge, { from: 0.375, to: 0.875 })
    setBoundaryFrame(client.doc, usecase, { x: 0, y: 0, w: 600, h: 400 })
    await seenByOther((snapshot) => snapshot.anchors[edge] !== undefined && boundaryFrame(snapshot) !== undefined)

    const taken = await stack.internal('POST', `/internal/docs/${projectId}/snapshots`, {
      userId: randomUUID(),
      label: 'Bản A',
    })
    const { id: manualId } = (await taken.json()) as { id: string }
    unpinEdge(client.doc, usecase, edge)
    setBoundaryFrame(client.doc, usecase, null)
    await seenByOther((snapshot) => snapshot.anchors[edge] === undefined && boundaryFrame(snapshot) === undefined)

    await stack.internal('POST', `/internal/docs/${projectId}/snapshots/${manualId}/restore`, {
      userId: randomUUID(),
      save: null,
    })

    const { value: restored } = await waitFor(() => {
      const snapshot = readDiagramSnapshot(client.doc, usecase)
      return snapshot.anchors[edge] ? snapshot : undefined
    })
    expect(restored.anchors[edge]).toEqual({ from: 0.375, to: 0.875 })
    expect(boundaryFrame(restored)).toEqual({ x: 0, y: 0, w: 600, h: 400 })
    other.close()
    client.close()
  })

  it('answers 404 for a snapshot of another project', async () => {
    const { projectId, client } = await openProject()

    const response = await stack.internal('POST', `/internal/docs/${projectId}/snapshots/${randomUUID()}/restore`, {
      userId: randomUUID(),
      save: null,
    })

    expect(response.status).toBe(404)
    client.close()
  })
})

describe('closing the connections of a document', () => {
  it('refreshes only the selected member without Redis', async () => {
    const { projectId, client } = await openProject()
    const userId = randomUUID()
    let role: 'editor' | 'viewer' = 'editor'
    const member = await openDocument(stack, projectId, () => stack.auth.token({ projectId, userId, role }))
    let closed = false
    client.provider.on('close', () => {
      closed = true
    })
    try {
      for (const next of ['viewer', 'editor'] as const) {
        role = next
        const start = performance.now()
        const response = await stack.internal('POST', `/internal/docs/${projectId}/members/${userId}/disconnect`)
        expect(response.status).toBe(204)
        const scope = next === 'viewer' ? 'readonly' : 'read-write'
        await waitFor(
          () => (member.provider.authorizedScope === scope && member.provider.synced ? true : undefined),
          5000,
        )
        console.info('Local member refresh ms', next, Math.round(performance.now() - start))
        expect(closed).toBe(false)
      }
    } finally {
      member.close()
      client.close()
    }
  })

  it('hangs up on everyone open on the project', async () => {
    const { projectId, client } = await openProject()
    // The provider reconnects on its own, so what is asserted is that the socket was closed, not that it stayed
    // closed: staying out is the job of the project service, which stops minting tokens for someone it removed.
    const closed = new Promise<void>((resolve) => client.provider.on('disconnect', () => resolve()))

    const response = await stack.internal('POST', `/internal/docs/${projectId}/disconnect`)

    expect(response.status).toBe(204)
    await closed
    client.close()
  })
})
