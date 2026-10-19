// An AI edit end to end through `/apply` mode merge: a project generated from a real sample, arranged by hand in an
// open editor, then edited from its own export. What the edit did not touch keeps its key, content and the position
// the person gave it; the batch marks exactly what was added or changed; the change set — the one description of
// the edit, computed once from the IR before and after — names every addition, update, deletion and cascade.
import { readFileSync } from 'node:fs'
import { randomUUID } from 'node:crypto'
import {
  addClassifier,
  connect,
  getAiBatches,
  listDiagrams,
  readDiagramSnapshot,
  writeLayout,
  type ClassDiagram,
  type DiagramSnapshot,
  type IdToKey,
  type LayoutEntry,
  type UseCaseDiagram,
} from '@uml/diagram-core'
import { afterAll, beforeAll, describe, expect, it } from 'vitest'
import type * as Y from 'yjs'
import type { Change } from '../src/change-set'
import { openDocument, startStack, waitFor, type CollabStack, type OpenDocument } from './support/collab-stack'

type Kind = 'usecase' | 'class'
type Ir = UseCaseDiagram | ClassDiagram

const SAMPLE = JSON.parse(
  readFileSync(new URL('../../../../ml/schema/samples/sample_001.json', import.meta.url), 'utf8'),
) as { usecase: UseCaseDiagram; class: ClassDiagram }

type Applied = {
  diagramId: string
  idToKey: IdToKey
  createdKeys: string[]
  updatedKeys: string[]
  deletedKeys: string[]
  highlight: { nodeKeys: string[]; edgeKeys: string[]; constraintKeys: string[] }
  layoutKeys: string[]
}
type ApplyResponse = { snapshotId: string; batchId: string; diagrams: Applied[]; changeSet: Change[] }

let stack: CollabStack

beforeAll(async () => {
  stack = await startStack()
}, 180_000)

afterAll(async () => stack.stop())

const sorted = (keys: Iterable<string>) => [...new Set(keys)].sort()

const apply = async (projectId: string, diagrams: unknown[], jobId = randomUUID()) => {
  const response = await stack.internal('POST', `/internal/docs/${projectId}/apply`, {
    jobId,
    userId: randomUUID(),
    diagrams,
  })
  return { response, jobId }
}

const batchOf = (doc: Y.Doc, jobId: string) => [...getAiBatches(doc).values()].find((b) => b.get('jobId') === jobId)

const serverDoc = (projectId: string) => stack.server.hocuspocus.documents.get(projectId)

type Arranged = {
  projectId: string
  client: OpenDocument
  diagramId: string
  exported: { ir: Ir; idToKey: IdToKey }
  layout: Record<string, LayoutEntry>
}

/** A project generated from the sample, its diagram then arranged by hand in the open editor, and exported. */
async function arranged(kind: Kind): Promise<Arranged> {
  const projectId = randomUUID()
  const client = await openDocument(stack, projectId, await stack.auth.token({ projectId, role: 'owner' }))
  const { value: diagramId } = await waitFor(() => listDiagrams(client.doc).find((d) => d.type === kind)?.id)

  const generated = await apply(projectId, [{ type: kind, diagramId, ir: SAMPLE[kind], mode: 'replace' }])
  expect(generated.response.status).toBe(200)
  // The batch is written with the layout, in the last transaction of the apply.
  await waitFor(() => batchOf(client.doc, generated.jobId))

  const nodes = readDiagramSnapshot(client.doc, diagramId).nodes
  const layout = Object.fromEntries(
    nodes.map((node, index) => [node.key, { x: 900 + index * 31, y: 400 + index * 17, w: 150 + index, h: 70 }]),
  )
  writeLayout(client.doc, diagramId, layout)
  await waitFor(() => {
    const doc = serverDoc(projectId)
    const placed = doc && readDiagramSnapshot(doc, diagramId).layout
    return placed && nodes.every((node) => placed[node.key]?.x === layout[node.key]!.x) ? true : undefined
  })

  const response = await stack.internal('GET', `/internal/docs/${projectId}/ir?diagramId=${diagramId}`)
  const exported = (await response.json()) as { ir: Ir; idToKey: IdToKey }
  return { projectId, client, diagramId, exported, layout }
}

/** One entry of the expected change set: `id` is the element's id in the export the edit was made from. */
type Expected = { op: Change['op']; kind: Change['kind']; name: string; id?: string }

const ELEMENT_KINDS = new Set(['actor', 'usecase', 'class', 'interface', 'enum', 'relation', 'constraint'])

type Scenario = {
  edit: (ir: Ir) => Ir
  changes: Expected[]
  /** Ids of the export this edit changes or removes; everything else must come out untouched. */
  touched: string[]
  /** Ids of the export that end up deleted, cascades included. */
  deleted: string[]
}

/** What someone else adds after the export: every key they made, and those the edit must take down with it. */
type Concurrent = (p: Arranged) => { keys: string[]; doomed: string[] }

async function runEdit(kind: Kind, scenario: Scenario, concurrent?: Concurrent) {
  const p = await arranged(kind)
  // Elements someone else adds after the export, which the edit never saw.
  const { keys: foreign, doomed } = concurrent?.(p) ?? { keys: [], doomed: [] }
  if (foreign.length > 0) {
    await waitFor(() => {
      const doc = serverDoc(p.projectId)
      if (!doc) return undefined
      const snapshot = readDiagramSnapshot(doc, p.diagramId)
      const keys = new Set([...snapshot.nodes, ...snapshot.edges].map((item) => item.key))
      return foreign.every((key) => keys.has(key)) ? true : undefined
    })
  }
  const before = readDiagramSnapshot(p.client.doc, p.diagramId)
  const edited = scenario.edit(structuredClone(p.exported.ir))

  const { response, jobId } = await apply(p.projectId, [
    { type: kind, diagramId: p.diagramId, ir: edited, mode: 'merge', idToKey: p.exported.idToKey },
  ])
  const body = (await response.json()) as ApplyResponse
  expect(response.status, JSON.stringify(body)).toBe(200)
  const [applied] = body.diagrams as [Applied]
  const { value: batch } = await waitFor(() => batchOf(p.client.doc, jobId))
  const after = readDiagramSnapshot(p.client.doc, p.diagramId)
  const keyOf = (id: string) => p.exported.idToKey[id]!

  // The change set, exactly: operation, kind and name in order, and each entry about the right canvas element.
  expect(body.changeSet.map(({ op, kind: k, name }) => ({ op, kind: k, name }))).toEqual(
    scenario.changes.map(({ op, kind: k, name }) => ({ op, kind: k, name })),
  )
  body.changeSet.forEach((change, index) => {
    const id = scenario.changes[index]!.id
    if (id !== undefined) expect(change.key).toBe(keyOf(id))
    else expect(applied.createdKeys).toContain(change.key)
    expect(change.diagramId).toBe(p.diagramId)
  })
  expect(batch.get('changeSet')).toEqual(body.changeSet)

  // Deleted: exactly the expected elements, cascades and other people's dependants included — and the change set
  // says so for each one of them.
  const deletedKeys = [...scenario.deleted.map(keyOf), ...doomed]
  expect(sorted(applied.deletedKeys)).toEqual(sorted(deletedKeys))
  const deletedChanges = body.changeSet.filter((c) => c.op === 'deleted' && ELEMENT_KINDS.has(c.kind))
  expect(sorted(deletedChanges.map((c) => c.key!))).toEqual(sorted(applied.deletedKeys))

  // Marked: exactly what the change set calls added or updated (members mark their element), nothing deleted.
  const marked = (kinds: (k: string) => boolean) =>
    body.changeSet.filter((c) => c.op !== 'deleted' && kinds(c.kind)).map((c) => c.key!)
  const edgeKinds = (k: string) => k === 'relation'
  const nodeKinds = (k: string) => k !== 'relation' && k !== 'constraint' && k !== 'system'
  const memberOfDeleted = (c: Change) => c.op === 'deleted' && !ELEMENT_KINDS.has(c.kind)
  const nodeKeys = sorted([...marked(nodeKinds), ...body.changeSet.filter(memberOfDeleted).map((c) => c.key!)])
  expect(sorted(applied.highlight.nodeKeys)).toEqual(nodeKeys)
  expect(sorted(applied.highlight.edgeKeys)).toEqual(sorted(marked(edgeKinds)))
  expect(sorted(batch.get('nodeKeys') as string[])).toEqual(sorted(applied.highlight.nodeKeys))
  expect(sorted(batch.get('edgeKeys') as string[])).toEqual(sorted(applied.highlight.edgeKeys))
  const batchKeys = [...(batch.get('nodeKeys') as string[]), ...(batch.get('edgeKeys') as string[])]
  expect(batchKeys.some((key) => applied.deletedKeys.includes(key))).toBe(false)

  // Untouched: same key, same content (members and their keys included), same hand-made position.
  const touched = new Set(scenario.touched.map(keyOf))
  const content = (snapshot: DiagramSnapshot) =>
    new Map([...snapshot.nodes, ...snapshot.edges, ...snapshot.constraints].map((item) => [item.key, item]))
  const was = content(before)
  const now = content(after)
  for (const [key, item] of was) {
    if (touched.has(key) || applied.deletedKeys.includes(key)) continue
    if (foreign.includes(key)) continue
    expect(now.get(key), key).toEqual(item)
  }
  // Every node that had a position keeps it; the ones without one — new from the edit, or added meanwhile by
  // someone else without being placed — are placed by the layout, and nothing else is moved.
  const unplaced = before.nodes.filter((node) => before.layout[node.key] === undefined).map((node) => node.key)
  for (const node of before.nodes) {
    if (applied.deletedKeys.includes(node.key) || unplaced.includes(node.key)) continue
    expect(after.layout[node.key]).toEqual(p.layout[node.key] ?? before.layout[node.key])
  }
  const createdNodes = applied.createdKeys.filter((key) => after.nodes.some((node) => node.key === key))
  expect(sorted(applied.layoutKeys)).toEqual(sorted([...createdNodes, ...unplaced]))
  for (const key of applied.layoutKeys) expect(after.layout[key]).toBeDefined()

  p.client.close()
  return { applied, before, after, body }
}

// --- scenarios on sample_001 --------------------------------------------------------------------------------------

const uc = (ir: Ir) => ir as UseCaseDiagram
const cl = (ir: Ir) => ir as ClassDiagram
const constraintText = (id: string) => SAMPLE.class.constraints.find((k) => k.id === id)!.text

const author = {
  id: 'c7',
  name: 'Author',
  kind: 'class' as const,
  isAbstract: false,
  attributes: [{ name: 'name', type: 'String', visibility: 'private' as const }],
  methods: [],
}
const writtenBy = {
  id: 'e6',
  type: 'association' as const,
  from: 'c2',
  to: 'c7',
  fromMultiplicity: '0..*',
  toMultiplicity: '1..*',
  label: 'authors',
}

/** The edit as the AI service hands it over: Fine is gone, with the composition and the constraints on it. */
const withoutFine = (ir: ClassDiagram) => {
  ir.classes = ir.classes.filter((c) => c.id !== 'c5')
  ir.relations = ir.relations.filter((r) => r.id !== 'e4')
  ir.constraints = ir.constraints.filter((k) => k.target !== 'c5')
  return ir
}
const fineDeleted: Expected[] = [{ op: 'deleted', kind: 'class', name: 'Fine', id: 'c5' }]
const fineCascade: Expected[] = [
  { op: 'deleted', kind: 'relation', name: 'composition', id: 'e4' },
  { op: 'deleted', kind: 'constraint', name: constraintText('k10'), id: 'k10' },
  { op: 'deleted', kind: 'constraint', name: constraintText('k11'), id: 'k11' },
  { op: 'deleted', kind: 'constraint', name: constraintText('k12'), id: 'k12' },
]

const USECASE: Record<string, Scenario> = {
  create: {
    edit: (ir) => {
      uc(ir).actors.push({ id: 'a3', name: 'Administrator', kind: 'secondary' })
      uc(ir).relations.push({ id: 'r8', type: 'association', from: 'a3', to: 'uc6' })
      return ir
    },
    changes: [
      { op: 'added', kind: 'actor', name: 'Administrator' },
      { op: 'added', kind: 'relation', name: 'association' },
    ],
    touched: [],
    deleted: [],
  },
  update: {
    edit: (ir) => {
      Object.assign(uc(ir).useCases[0]!, { name: 'Browse Catalog', description: 'A member browses the catalogue.' })
      return ir
    },
    changes: [{ op: 'updated', kind: 'usecase', name: 'Browse Catalog', id: 'uc1' }],
    touched: ['uc1'],
    deleted: [],
  },
  delete: {
    edit: (ir) => {
      uc(ir).useCases = uc(ir).useCases.filter((u) => u.id !== 'uc6')
      uc(ir).relations = uc(ir).relations.filter((r) => r.id !== 'r5')
      return ir
    },
    changes: [
      { op: 'deleted', kind: 'usecase', name: 'Manage Catalog', id: 'uc6' },
      { op: 'deleted', kind: 'relation', name: 'association', id: 'r5' },
    ],
    touched: ['uc6', 'r5'],
    deleted: ['uc6', 'r5'],
  },
  mixed: {
    edit: (ir) => {
      const u = uc(ir)
      u.useCases = u.useCases.filter((x) => x.id !== 'uc1')
      u.relations = u.relations.filter((r) => r.id !== 'r1')
      u.useCases.push({ id: 'uc7', name: 'Renew Loan', description: 'A member extends a loan.' })
      u.relations.push({ id: 'r8', type: 'association', from: 'a1', to: 'uc7' })
      u.actors[1]!.name = 'Staff Librarian'
      return ir
    },
    changes: [
      { op: 'updated', kind: 'actor', name: 'Staff Librarian', id: 'a2' },
      { op: 'added', kind: 'usecase', name: 'Renew Loan' },
      { op: 'deleted', kind: 'usecase', name: 'Search Catalog', id: 'uc1' },
      { op: 'added', kind: 'relation', name: 'association' },
      { op: 'deleted', kind: 'relation', name: 'association', id: 'r1' },
    ],
    touched: ['a2', 'uc1', 'r1'],
    deleted: ['uc1', 'r1'],
  },
}

const CLASS: Record<string, Scenario> = {
  create: {
    edit: (ir) => {
      cl(ir).classes.push(structuredClone(author))
      cl(ir).relations.push({ ...writtenBy })
      return ir
    },
    // A class that is new reports itself only, not each of its members.
    changes: [
      { op: 'added', kind: 'class', name: 'Author' },
      { op: 'added', kind: 'relation', name: 'association' },
    ],
    touched: [],
    deleted: [],
  },
  update: {
    edit: (ir) => {
      cl(ir).classes[1]!.attributes[2]!.name = 'authorName'
      cl(ir).relations[1]!.toMultiplicity = '0..5'
      return ir
    },
    changes: [
      { op: 'added', kind: 'attribute', name: 'authorName', id: 'c2' },
      { op: 'deleted', kind: 'attribute', name: 'author', id: 'c2' },
      { op: 'updated', kind: 'relation', name: 'association', id: 'e2' },
    ],
    touched: ['c2', 'e2'],
    deleted: [],
  },
  delete: {
    edit: (ir) => withoutFine(cl(ir)),
    changes: [...fineDeleted, ...fineCascade],
    touched: ['c5', 'e4', 'k10', 'k11', 'k12'],
    deleted: ['c5', 'e4', 'k10', 'k11', 'k12'],
  },
  mixed: {
    edit: (ir) => {
      const c = withoutFine(cl(ir))
      c.classes.push(structuredClone(author))
      c.relations.push({ ...writtenBy })
      c.classes[0]!.attributes[2]!.name = 'emailAddress'
      return ir
    },
    changes: [
      { op: 'added', kind: 'class', name: 'Author' },
      ...fineDeleted,
      { op: 'added', kind: 'attribute', name: 'emailAddress', id: 'c1' },
      { op: 'deleted', kind: 'attribute', name: 'email', id: 'c1' },
      { op: 'added', kind: 'relation', name: 'association' },
      ...fineCascade,
    ],
    touched: ['c1', 'c5', 'e4', 'k10', 'k11', 'k12'],
    deleted: ['c5', 'e4', 'k10', 'k11', 'k12'],
  },
}

describe('an AI edit applied with mode merge', () => {
  for (const [name, scenario] of Object.entries(USECASE)) {
    it(`use case ${name}: keeps what it did not touch, marks what it added or changed, reports all of it`, async () => {
      await runEdit('usecase', scenario)
    })
  }

  for (const [name, scenario] of Object.entries(CLASS)) {
    it(`class ${name}: keeps what it did not touch, marks what it added or changed, reports all of it`, async () => {
      await runEdit('class', scenario)
    })
  }

  it('a renamed attribute keeps its member key', async () => {
    const { before, after } = await runEdit('class', CLASS.update!)
    const book = (snapshot: DiagramSnapshot) => {
      const node = snapshot.nodes.find((n) => n.nodeType === 'classifier' && n.name === 'Book')
      return node?.nodeType === 'classifier' ? node.attributes.map((a) => a.key) : []
    }
    expect(book(after)).toEqual(book(before))
  })

  it('a use case the edit dropped takes the association someone drew to it meanwhile', async () => {
    let drawn = ''
    const { body } = await runEdit(
      'usecase',
      {
        edit: (ir) => {
          uc(ir).useCases = uc(ir).useCases.filter((u) => u.id !== 'uc3')
          uc(ir).relations = uc(ir).relations.filter((r) => r.id !== 'r6')
          return ir
        },
        changes: [
          { op: 'deleted', kind: 'usecase', name: 'Check Copy Availability', id: 'uc3' },
          { op: 'deleted', kind: 'relation', name: 'include', id: 'r6' },
          { op: 'deleted', kind: 'relation', name: 'association', id: '__drawn' },
        ],
        touched: ['uc3', 'r6'],
        deleted: ['uc3', 'r6'],
      },
      (p) => {
        drawn = connect(p.client.doc, p.diagramId, p.exported.idToKey.a2!, p.exported.idToKey.uc3!)
        p.exported.idToKey.__drawn = drawn
        return { keys: [drawn], doomed: [drawn] }
      },
    )
    expect(body.changeSet.at(-1)!.key).toBe(drawn)
  })

  it('a class the edit dropped takes the relation someone tied to it meanwhile, and leaves their class alone', async () => {
    let stranger = ''
    const { after } = await runEdit(
      'class',
      {
        edit: (ir) => withoutFine(cl(ir)),
        changes: [
          ...fineDeleted,
          { op: 'deleted', kind: 'relation', name: 'composition', id: 'e4' },
          { op: 'deleted', kind: 'relation', name: 'association', id: '__tie' },
          ...fineCascade.slice(1),
        ],
        touched: ['c5', 'e4', 'k10', 'k11', 'k12'],
        deleted: ['c5', 'e4', 'k10', 'k11', 'k12'],
      },
      (p) => {
        stranger = addClassifier(p.client.doc, p.diagramId, { name: 'Stranger' })
        const tie = connect(p.client.doc, p.diagramId, stranger, p.exported.idToKey.c5!, {
          type: 'association',
          fromMultiplicity: '1',
          toMultiplicity: '0..*',
          label: 'watches',
        })
        p.exported.idToKey.__tie = tie
        return { keys: [stranger, tie], doomed: [tie] }
      },
    )
    expect(after.nodes.some((node) => node.key === stranger)).toBe(true)
  })
})

describe('lint codes the caller accepts', () => {
  // Nobody reaches Pay Late Fee once its extend is gone: orphan-usecase, which the AI may accept as a warning.
  const orphaned = (ir: UseCaseDiagram) => ({ ...ir, relations: ir.relations.filter((r) => r.id !== 'r7') })

  async function project() {
    const projectId = randomUUID()
    const client = await openDocument(stack, projectId, await stack.auth.token({ projectId, role: 'owner' }))
    const { value: diagramId } = await waitFor(() => listDiagrams(client.doc).find((d) => d.type === 'usecase')?.id)
    return { projectId, client, diagramId }
  }

  it('applies an IR whose only problems are codes the caller accepted', async () => {
    const { projectId, client, diagramId } = await project()
    const ir = orphaned(SAMPLE.usecase)

    const refused = await apply(projectId, [{ type: 'usecase', diagramId, ir, mode: 'replace' }])
    const accepted = await apply(projectId, [
      { type: 'usecase', diagramId, ir, mode: 'replace', acceptedLint: ['orphan-usecase'] },
    ])

    expect(refused.response.status).toBe(422)
    expect(accepted.response.status).toBe(200)
    client.close()
  })

  it('still refuses the codes it did not accept, and any code outside the published list', async () => {
    const { projectId, client, diagramId } = await project()
    const ir = orphaned(SAMPLE.usecase)

    const otherCode = await apply(projectId, [
      { type: 'usecase', diagramId, ir, mode: 'replace', acceptedLint: ['naming'] },
    ])
    const notTolerable = await apply(projectId, [
      { type: 'usecase', diagramId, ir, mode: 'replace', acceptedLint: ['missing-endpoint'] },
    ])

    expect(otherCode.response.status).toBe(422)
    expect(notTolerable.response.status).toBe(400)
    client.close()
  })
})
