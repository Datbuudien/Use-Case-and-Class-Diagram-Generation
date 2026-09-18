import { addClassifier, getDiagrams, listDiagrams } from '@uml/diagram-core'
import { randomUUID } from 'node:crypto'
import { afterAll, beforeAll, describe, expect, it } from 'vitest'
import type * as Y from 'yjs'
import type { DocumentSnapshot } from '../src/document'
import { openDocument, startStack, waitFor, type CollabStack } from './support/collab-stack'

/** PLAN §9.3 asks for a synchronisation delay under 300 ms; this is the same bar, on one machine. */
const CONVERGENCE_BUDGET_MS = 300

let stack: CollabStack

beforeAll(async () => {
  stack = await startStack()
}, 180_000)

afterAll(async () => stack.stop())

const classDiagramOf = (doc: Y.Doc) => {
  const diagram = listDiagrams(doc).find((candidate) => candidate.type === 'class')
  if (!diagram) throw new Error('the document has no class diagram')
  return diagram.id
}

describe('two people editing one project', () => {
  it('gives a new project one diagram of each kind', async () => {
    const projectId = randomUUID()
    const owner = await openDocument(stack, projectId, await stack.auth.token({ projectId, role: 'owner' }))

    const { value: diagrams } = await waitFor(() => {
      const found = listDiagrams(owner.doc)
      return found.length === 2 ? found : undefined
    })

    expect(diagrams.map((diagram) => diagram.type).sort()).toEqual(['class', 'usecase'])
    owner.close()
  })

  it('carries a change from one editor to the other within the budget', async () => {
    const projectId = randomUUID()
    const [a, b] = await Promise.all([
      openDocument(stack, projectId, await stack.auth.token({ projectId, role: 'owner' })),
      openDocument(stack, projectId, await stack.auth.token({ projectId, role: 'editor' })),
    ])
    await waitFor(() => (listDiagrams(b.doc).length === 2 ? true : undefined))
    const diagramId = classDiagramOf(a.doc)

    addClassifier(a.doc, diagramId, { name: 'HoaDon' })

    const { value, ms } = await waitFor(() => {
      const names = classNames(b.doc, diagramId)
      return names.includes('HoaDon') ? names : undefined
    })
    expect(value).toContain('HoaDon')
    expect(ms, `took ${Math.round(ms)} ms`).toBeLessThan(CONVERGENCE_BUDGET_MS)

    a.close()
    b.close()
  })

  /** Both sides edit at once, which is the case a CRDT exists for: nothing is lost and both see the same thing. */
  it('keeps both edits when they happen at the same moment', async () => {
    const projectId = randomUUID()
    const [a, b] = await Promise.all([
      openDocument(stack, projectId, await stack.auth.token({ projectId, role: 'owner' })),
      openDocument(stack, projectId, await stack.auth.token({ projectId, role: 'editor' })),
    ])
    await waitFor(() => (listDiagrams(b.doc).length === 2 ? true : undefined))
    const diagramId = classDiagramOf(a.doc)

    addClassifier(a.doc, diagramId, { name: 'DonHang' })
    addClassifier(b.doc, diagramId, { name: 'ThanhToan' })

    const both = ['DonHang', 'ThanhToan']
    await waitFor(() => (both.every((name) => classNames(a.doc, diagramId).includes(name)) ? true : undefined))
    await waitFor(() => (both.every((name) => classNames(b.doc, diagramId).includes(name)) ? true : undefined))

    expect(classNames(a.doc, diagramId).sort()).toEqual(classNames(b.doc, diagramId).sort())

    a.close()
    b.close()
  })
})

describe('a viewer', () => {
  it('may read the project but cannot change it', async () => {
    const projectId = randomUUID()
    const owner = await openDocument(stack, projectId, await stack.auth.token({ projectId, role: 'owner' }))
    await waitFor(() => (listDiagrams(owner.doc).length === 2 ? true : undefined))
    const diagramId = classDiagramOf(owner.doc)
    const viewer = await openDocument(stack, projectId, await stack.auth.token({ projectId, role: 'viewer' }))
    await waitFor(() => (listDiagrams(viewer.doc).length === 2 ? true : undefined))

    // The viewer's own document accepts the change; the server must not pass it on to anybody else.
    addClassifier(viewer.doc, diagramId, { name: 'KhongDuocPhep' })
    await new Promise((resume) => setTimeout(resume, 300))

    expect(classNames(owner.doc, diagramId)).not.toContain('KhongDuocPhep')

    owner.close()
    viewer.close()
  })
})

describe('a socket that should not be opened', () => {
  it('is refused when the token names another project', async () => {
    const projectId = randomUUID()
    const token = await stack.auth.token({ projectId: randomUUID() })

    await expect(openDocument(stack, projectId, token, 3_000)).rejects.toThrow()
  })

  it('is refused when the token has expired', async () => {
    const projectId = randomUUID()

    await expect(openDocument(stack, projectId, await stack.auth.expiredToken(projectId), 3_000)).rejects.toThrow()
  })

  it('is refused when the document name is not a project id', async () => {
    const token = await stack.auth.token({ projectId: randomUUID() })

    await expect(openDocument(stack, 'scratch-pad', token, 3_000)).rejects.toThrow()
  })
})

describe('what is written to the database', () => {
  it('reloads the document after the server restarts', async () => {
    const projectId = randomUUID()
    const before = await openDocument(stack, projectId, await stack.auth.token({ projectId, role: 'owner' }))
    await waitFor(() => (listDiagrams(before.doc).length === 2 ? true : undefined))
    const diagramId = classDiagramOf(before.doc)
    addClassifier(before.doc, diagramId, { name: 'SongSot' })
    // Wait for the server to have written it, not merely for the local document to show it: closing earlier would
    // test how fast this machine is rather than whether the document survives.
    await waitFor(() => storedSnapshot(stack, projectId, 'SongSot'), 5_000)
    before.close()

    await stack.restartServer()

    const after = await openDocument(stack, projectId, await stack.auth.token({ projectId, role: 'owner' }))
    const { value } = await waitFor(() => {
      const names = classNames(after.doc, diagramId)
      return names.includes('SongSot') ? names : undefined
    }, 5_000)

    expect(value).toContain('SongSot')
    after.close()
  })

  /** The point of snapshot_json: the export, AI and statistics services read a project without speaking Yjs. */
  it('stores the diagrams as IR that plain SQL can read', async () => {
    const projectId = randomUUID()
    const editor = await openDocument(stack, projectId, await stack.auth.token({ projectId, role: 'owner' }))
    await waitFor(() => (listDiagrams(editor.doc).length === 2 ? true : undefined))
    addClassifier(editor.doc, classDiagramOf(editor.doc), { name: 'NguoiDung' })
    editor.close()

    const { value: found } = await waitFor(() => storedSnapshot(stack, projectId, 'NguoiDung'), 5_000)

    expect(found.schemaVersion).toBe('1.2')
    expect(found.diagrams.map((diagram) => diagram.type).sort()).toEqual(['class', 'usecase'])
    const classes = found.diagrams.find((diagram) => diagram.type === 'class')?.ir as { classes: { name: string }[] }
    expect(classes.classes.map((entry) => entry.name)).toContain('NguoiDung')
  })
})

const classNames = (doc: Y.Doc, diagramId: string): string[] => {
  const diagram = getDiagrams(doc).get(diagramId)
  const nodes = diagram?.get('nodes') as Y.Map<Y.Map<unknown>> | undefined
  if (!nodes) return []
  const names: string[] = []
  nodes.forEach((node) => {
    const name = node.get('name')
    if (typeof name === 'string') names.push(name)
  })
  return names
}

/**
 * The stored export, or undefined while the debounced write has not caught up. `expectedClass` lets a caller wait
 * for a particular change to have reached the database rather than for any write at all.
 */
async function storedSnapshot(
  stack: CollabStack,
  projectId: string,
  expectedClass?: string,
): Promise<DocumentSnapshot | undefined> {
  const result = await stack.db.query<{ snapshot_json: DocumentSnapshot }>(
    'SELECT snapshot_json FROM collab.documents WHERE project_id = $1',
    [projectId],
  )
  const snapshot = result.rows[0]?.snapshot_json
  if (!snapshot || snapshot.diagrams.length === 0) return undefined
  if (expectedClass === undefined) return snapshot
  return JSON.stringify(snapshot.diagrams).includes(expectedClass) ? snapshot : undefined
}
