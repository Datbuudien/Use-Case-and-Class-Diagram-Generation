// Snapshots as a tree (F12): names and notes, the snapshot each one was taken on top of, the one the document stands
// on now, and the one rule about overwriting — only the newest manual snapshot, never an automatic one.
import { addClassifier, listDiagrams, type DiagramInfo } from '@uml/diagram-core'
import { randomUUID } from 'node:crypto'
import { copyFile, mkdtemp, rm } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { afterAll, beforeAll, describe, expect, it } from 'vitest'
import { createPool, migrate } from '../src/db'
import { openDocument, startStack, waitFor, type CollabStack, type OpenDocument } from './support/collab-stack'

let stack: CollabStack

beforeAll(async () => {
  stack = await startStack()
}, 180_000)

afterAll(async () => stack.stop())

type Summary = {
  id: string
  reason: string
  label: string | null
  note: string | null
  parentId: string | null
  head: boolean
  createdAt: string
  updatedAt: string
  diagrams: { name: string }[]
}

async function openProject(): Promise<{ projectId: string; client: OpenDocument; classDiagram: string }> {
  const projectId = randomUUID()
  const client = await openDocument(stack, projectId, await stack.auth.token({ projectId, role: 'owner' }))
  const { value: diagrams } = await waitFor(() => {
    const found = listDiagrams(client.doc)
    return found.length === 2 ? found : undefined
  })
  const classDiagram = diagrams.find((diagram: DiagramInfo) => diagram.type === 'class')!.id
  return { projectId, client, classDiagram }
}

/** Adds a class in the browser and waits until the server's live document has it, so a snapshot will contain it. */
async function addClass(projectId: string, client: OpenDocument, diagramId: string, name: string): Promise<void> {
  addClassifier(client.doc, diagramId, { name })
  await waitFor(async () => {
    const response = await stack.internal('GET', `/internal/docs/${projectId}/ir?diagramId=${diagramId}`)
    const { ir } = (await response.json()) as { ir: { classes: { name: string }[] } }
    return ir.classes.some((found) => found.name === name) ? true : undefined
  })
}

const base = (projectId: string) => `/internal/docs/${projectId}/snapshots`

async function create(projectId: string, label: string, note?: string): Promise<Summary> {
  const response = await stack.internal('POST', base(projectId), { userId: randomUUID(), label, note })
  expect(response.status).toBe(200)
  return (await response.json()) as Summary
}

const restore = (projectId: string, snapshotId: string, save: { label: string } | null) =>
  stack.internal('POST', `${base(projectId)}/${snapshotId}/restore`, { userId: randomUUID(), save })

async function list(projectId: string): Promise<Summary[]> {
  const response = await stack.internal('GET', base(projectId))
  return ((await response.json()) as { snapshots: Summary[] }).snapshots
}

const byLabel = (snapshots: Summary[], label: string) => snapshots.find((snapshot) => snapshot.label === label)!

describe('taking a snapshot', () => {
  it('needs a name, keeps it with the note, and refuses one that is too long', async () => {
    const { projectId, client } = await openProject()

    const unnamed = await stack.internal('POST', base(projectId), { userId: randomUUID() })
    const blank = await stack.internal('POST', base(projectId), { userId: randomUUID(), label: '   ' })
    const long = await stack.internal('POST', base(projectId), { userId: randomUUID(), label: 'x'.repeat(81) })
    const longNote = await stack.internal('POST', base(projectId), {
      userId: randomUUID(),
      label: 'A',
      note: 'x'.repeat(501),
    })
    for (const refused of [unnamed, blank, long, longNote]) expect(refused.status).toBe(400)

    const taken = await create(projectId, '  Bản đầu  ', 'Trước buổi họp')

    expect(taken).toMatchObject({ reason: 'manual', label: 'Bản đầu', note: 'Trước buổi họp', head: true })
    expect(taken.parentId).toBeNull()
    expect(taken.updatedAt).toBe(taken.createdAt)
    client.close()
  })

  it('serves the IR of one snapshot for a preview, without its Yjs state', async () => {
    const { projectId, client, classDiagram } = await openProject()
    await addClass(projectId, client, classDiagram, 'Book')
    const taken = await create(projectId, 'Có Book')

    const response = await stack.internal('GET', `${base(projectId)}/${taken.id}`)
    const detail = (await response.json()) as Summary & { ir: { diagrams: { ir: { classes?: { name: string }[] } }[] } }

    expect(response.status).toBe(200)
    expect(detail.label).toBe('Có Book')
    expect(detail.ir.diagrams.flatMap((diagram) => diagram.ir.classes ?? []).map((found) => found.name)).toEqual([
      'Book',
    ])
    expect(detail).not.toHaveProperty('state')
    expect((await stack.internal('GET', `${base(projectId)}/${randomUUID()}`)).status).toBe(404)
    client.close()
  })
})

describe('the branch tree', () => {
  it('hangs a snapshot taken after a restore under the restored one: A → B, restore A, C is a sibling of B', async () => {
    const { projectId, client, classDiagram } = await openProject()
    const a = await create(projectId, 'A')
    await addClass(projectId, client, classDiagram, 'Book')
    const b = await create(projectId, 'B')
    expect(b.parentId).toBe(a.id)

    const restored = await restore(projectId, a.id, null)
    expect(restored.status).toBe(200)
    expect(((await restored.json()) as { savedSnapshotId: string | null }).savedSnapshotId).toBeNull()
    // The document stands on A now.
    expect((await list(projectId)).find((snapshot) => snapshot.head)!.id).toBe(a.id)

    await addClass(projectId, client, classDiagram, 'Member')
    const c = await create(projectId, 'C')

    expect(c.parentId).toBe(a.id)
    const snapshots = await list(projectId)
    expect(snapshots.map((snapshot) => snapshot.label)).toEqual(['C', 'B', 'A'])
    expect(byLabel(snapshots, 'B').parentId).toBe(a.id)
    expect(snapshots.filter((snapshot) => snapshot.head).map((snapshot) => snapshot.id)).toEqual([c.id])
    client.close()
  })

  it('keeps the replaced state only when asked, named, under the snapshot it was standing on', async () => {
    const { projectId, client, classDiagram } = await openProject()
    const a = await create(projectId, 'A')
    await addClass(projectId, client, classDiagram, 'Book')
    const b = await create(projectId, 'B')
    await addClass(projectId, client, classDiagram, 'Loan')

    const response = await restore(projectId, a.id, { label: 'Trước khi quay về A' })
    const { savedSnapshotId } = (await response.json()) as { savedSnapshotId: string }

    const snapshots = await list(projectId)
    const saved = snapshots.find((snapshot) => snapshot.id === savedSnapshotId)!
    expect(saved).toMatchObject({ reason: 'before_restore', label: 'Trước khi quay về A', parentId: b.id, head: false })
    expect(snapshots.find((snapshot) => snapshot.head)!.id).toBe(a.id)
    client.close()
  })

  it('puts a snapshot taken before an AI turn in the tree like any other, and lets it be renamed', async () => {
    const { projectId, client, classDiagram } = await openProject()
    const a = await create(projectId, 'A')
    await stack.internal('POST', `/internal/docs/${projectId}/apply`, {
      jobId: randomUUID(),
      userId: randomUUID(),
      diagrams: [
        {
          type: 'class',
          diagramId: classDiagram,
          mode: 'replace',
          ir: {
            schemaVersion: '1.2',
            classes: [{ id: 'c1', name: 'Book', kind: 'class', isAbstract: false, attributes: [], methods: [] }],
            relations: [],
            constraints: [],
          },
        },
      ],
    })
    const automatic = (await list(projectId)).find((snapshot) => snapshot.reason === 'before_ai')!
    expect(automatic).toMatchObject({ label: null, parentId: a.id, head: true })

    const renamed = await stack.internal('POST', `${base(projectId)}/${automatic.id}/rename`, {
      userId: randomUUID(),
      label: 'Trước lượt AI đầu tiên',
      note: 'Sinh sơ đồ lớp',
    })

    expect(renamed.status).toBe(200)
    expect(await renamed.json()).toMatchObject({
      id: automatic.id,
      label: 'Trước lượt AI đầu tiên',
      note: 'Sinh sơ đồ lớp',
      updatedAt: automatic.updatedAt,
    })
    client.close()
  })
})

describe('overwriting', () => {
  it('replaces the newest manual snapshot in place: same id, new content, updated_at moves', async () => {
    const { projectId, client, classDiagram } = await openProject()
    const a = await create(projectId, 'A', 'ghi chú cũ')
    await addClass(projectId, client, classDiagram, 'Book')

    const response = await stack.internal('POST', `${base(projectId)}/${a.id}/overwrite`, { userId: randomUUID() })
    const overwritten = (await response.json()) as Summary

    expect(response.status).toBe(200)
    expect(overwritten).toMatchObject({ id: a.id, label: 'A', note: 'ghi chú cũ', head: true, createdAt: a.createdAt })
    expect(Date.parse(overwritten.updatedAt)).toBeGreaterThan(Date.parse(a.updatedAt))
    const detail = (await (await stack.internal('GET', `${base(projectId)}/${a.id}`)).json()) as {
      ir: { diagrams: { ir: { classes?: { name: string }[] } }[] }
    }
    expect(detail.ir.diagrams.flatMap((diagram) => diagram.ir.classes ?? []).map((found) => found.name)).toEqual([
      'Book',
    ])
    expect(await list(projectId)).toHaveLength(1)
    client.close()
  })

  it('never overwrites a before_ai snapshot, nor an older manual one', async () => {
    const { projectId, client, classDiagram } = await openProject()
    const older = await create(projectId, 'Cũ')
    await create(projectId, 'Mới')
    await stack.internal('POST', `/internal/docs/${projectId}/apply`, {
      jobId: randomUUID(),
      userId: randomUUID(),
      diagrams: [
        {
          type: 'class',
          diagramId: classDiagram,
          mode: 'replace',
          ir: {
            schemaVersion: '1.2',
            classes: [{ id: 'c1', name: 'Loan', kind: 'class', isAbstract: false, attributes: [], methods: [] }],
            relations: [],
            constraints: [],
          },
        },
      ],
    })
    const beforeAi = (await list(projectId)).find((snapshot) => snapshot.reason === 'before_ai')!

    const automatic = await stack.internal('POST', `${base(projectId)}/${beforeAi.id}/overwrite`, {
      userId: randomUUID(),
      label: 'X',
    })
    const stale = await stack.internal('POST', `${base(projectId)}/${older.id}/overwrite`, { userId: randomUUID() })

    expect(automatic.status).toBe(409)
    expect(((await automatic.json()) as { code: string }).code).toBe('snapshot-not-overwritable')
    expect(stale.status).toBe(409)
    expect(((await stale.json()) as { code: string }).code).toBe('snapshot-not-latest')
    // Neither refusal changed anything, the head included.
    const after = (await list(projectId)).find((snapshot) => snapshot.id === beforeAi.id)!
    expect(after).toMatchObject({ label: null, updatedAt: beforeAi.updatedAt, head: true })
    client.close()
  })
})

describe('the migration that adds names and the tree', () => {
  it('chains the snapshots taken before it by time and stands each project on its newest one', async () => {
    const database = `migration_${randomUUID().replaceAll('-', '')}`
    await stack.db.query(`CREATE DATABASE ${database}`)
    const url = new URL(stack.config.DATABASE_URL)
    url.pathname = `/${database}`
    const setup = createPool(url.toString())
    const before = await mkdtemp(path.join(tmpdir(), 'collab-migrations-'))
    try {
      await setup.query('CREATE SCHEMA collab')
      const migrations = fileURLToPath(new URL('../migrations', import.meta.url))
      for (const file of ['001_init.sql', '002_snapshots.sql']) {
        await copyFile(path.join(migrations, file), path.join(before, file))
      }
      await migrate(setup, before)

      const projectId = randomUUID()
      const ids = [randomUUID(), randomUUID(), randomUUID()]
      for (const [index, id] of ids.entries()) {
        await setup.query(
          `INSERT INTO collab.snapshots (id, project_id, reason, created_at, state, ir_json)
           VALUES ($1, $2, $3, now() - make_interval(mins => $4), '\\x00', '{"diagrams":[]}')`,
          [id, projectId, index === 1 ? 'before_ai' : 'manual', 10 - index],
        )
      }

      expect(await migrate(setup)).toEqual(['003_snapshot_meta.sql'])

      const rows = (
        await setup.query<{ id: string; parent_id: string | null; label: string | null; same: boolean }>(
          `SELECT id, parent_id, label, updated_at = created_at AS same FROM collab.snapshots ORDER BY created_at`,
        )
      ).rows
      expect(rows.map((row) => row.parent_id)).toEqual([null, ids[0], ids[1]])
      expect(rows.every((row) => row.label === null && row.same)).toBe(true)
      const head = await setup.query('SELECT snapshot_id FROM collab.snapshot_heads WHERE project_id = $1', [projectId])
      expect(head.rows).toEqual([{ snapshot_id: ids[2] }])
    } finally {
      await setup.end()
      await rm(before, { recursive: true, force: true })
      await stack.db.query(`DROP DATABASE ${database}`)
    }
  })
})
