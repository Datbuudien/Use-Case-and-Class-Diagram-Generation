import { createUndoManager, exportDiagram, lintDiagram, listDiagrams, readDiagramSnapshot } from '@uml/diagram-core'
import { describe, expect, it } from 'vitest'
import * as Y from 'yjs'
import { ensureDefaultDiagrams } from '@/features/diagram'
import { messages } from '@/messages/vi'
import { sampleFile } from '@/test/diagram-fixtures'
import { applyImport, ImportError, planImport } from './import-file'
import { buildProjectFile } from './project-file'

function seededDoc() {
  const doc = new Y.Doc()
  ensureDefaultDiagrams(doc)
  return { doc, undo: createUndoManager(doc) }
}

/** Runs the whole flow the way the button does when there is nothing to confirm. */
const importText = async (doc: Y.Doc, text: string) => applyImport(doc, await planImport(text))

const irOf = (doc: Y.Doc, index: number) => exportDiagram(doc, listDiagrams(doc)[index]?.id as string).ir

describe('planImport', () => {
  it('reads a dataset sample file as two laid-out tabs', async () => {
    const plan = await planImport(JSON.stringify(sampleFile))
    expect(plan).toMatchObject({ kind: 'sample', target: 'document', warnings: [] })
    expect(plan.diagrams.map((diagram) => [diagram.type, diagram.name])).toEqual([
      ['usecase', 'Use Case'],
      ['class', 'Class'],
    ])
    // No layout in that format, so one is computed: every element of the IR has a place.
    expect(Object.keys(plan.diagrams[0]?.layout ?? {})).toEqual(expect.arrayContaining(['a1', 'a2', 'uc1', 'uc2']))
  })

  it('reads a project file and keeps the layout it carries', async () => {
    const source = new Y.Doc()
    await importText(source, JSON.stringify(sampleFile))
    const file = buildProjectFile(source, 'Thư viện')

    const plan = await planImport(JSON.stringify(file))
    expect(plan).toMatchObject({ kind: 'project', target: 'document', warnings: [] })
    expect(plan.diagrams[0]?.layout).toEqual(file.diagrams[0]?.layout)
  })

  it('reads the IR of a single diagram and aims at that tab only', async () => {
    const plan = await planImport(JSON.stringify(sampleFile.class))
    expect(plan).toMatchObject({ kind: 'diagram', target: 'diagram' })
    expect(plan.diagrams.map((diagram) => diagram.type)).toEqual(['class'])

    const useCasePlan = await planImport(JSON.stringify(sampleFile.usecase))
    expect(useCasePlan.diagrams.map((diagram) => diagram.type)).toEqual(['usecase'])
  })

  it('reports lint problems as warnings instead of refusing the file', async () => {
    const draft = structuredClone(sampleFile)
    // camelCase is what lint wants for an attribute: a real complaint, but the diagram is still drawable.
    draft.class.classes[1]!.attributes[0]!.name = 'Status'
    const plan = await planImport(JSON.stringify(draft))
    expect(plan.warnings).toEqual([
      expect.objectContaining({ code: 'naming', diagram: 'Class', path: 'class.classes[c2].attributes[Status]' }),
    ])
    expect(plan.diagrams).toHaveLength(2)
  })
})

describe('planImport refusals', () => {
  const refuse = async (text: string) => {
    const error = await planImport(text).catch((problem: unknown) => problem)
    expect(error).toBeInstanceOf(ImportError)
    return error as ImportError
  }

  it('refuses a file that is not JSON', async () => {
    expect((await refuse('{ not json')).message).toBe(messages.import.invalidJson)
  })

  it('refuses a JSON file of an unknown shape', async () => {
    for (const text of ['[]', '"text"', '{"hello":"world"}', '{"usecase":{}}']) {
      expect((await refuse(text)).message).toBe(messages.import.unknownFormat)
    }
  })

  it('refuses a project file from a newer format version', async () => {
    const file = { ...buildProjectFile(new Y.Doc()), formatVersion: 2, diagrams: [] }
    expect((await refuse(JSON.stringify(file))).message).toContain('2')
  })

  it('refuses a project file whose envelope is broken', async () => {
    const source = new Y.Doc()
    await importText(source, JSON.stringify(sampleFile))
    const file = buildProjectFile(source)

    const noDiagrams = await refuse(JSON.stringify({ ...file, diagrams: [] }))
    expect(noDiagrams.message).toBe(messages.import.badProjectFile)
    expect(noDiagrams.problems.map((problem) => problem.code)).toEqual(['file'])

    const badLayout = structuredClone(file) as { diagrams: { layout: Record<string, unknown> }[] }
    badLayout.diagrams[0]!.layout.a1 = { x: 'left', y: 0 }
    expect((await refuse(JSON.stringify(badLayout))).problems[0]?.path).toContain('layout')
  })

  it('refuses IR that breaks the schema, and says which diagram', async () => {
    const broken = structuredClone(sampleFile) as { class: { classes: { kind: string }[] } }
    broken.class.classes[0]!.kind = 'record'
    const error = await refuse(JSON.stringify(broken))
    expect(error.message).toBe(messages.import.blocked)
    expect(error.problems[0]).toMatchObject({ code: 'schema', diagram: 'Class' })
  })

  it('refuses IR whose relations point at nothing', async () => {
    const broken = structuredClone(sampleFile)
    broken.class.relations[0]!.to = 'c404'
    expect((await refuse(JSON.stringify(broken))).problems).toEqual([
      expect.objectContaining({ code: 'missing-endpoint', diagram: 'Class' }),
    ])
  })
})

describe('applyImport', () => {
  it('replaces the whole document from a sample file in one undo step', async () => {
    const { doc, undo } = seededDoc()
    const before = listDiagrams(doc)

    const result = await importText(doc, JSON.stringify(sampleFile))
    expect(result.diagramIds).toHaveLength(2)
    expect(result.activeId).toBe(result.diagramIds[0])
    expect(listDiagrams(doc).map((diagram) => diagram.id)).toEqual(result.diagramIds)
    for (const [index, id] of result.diagramIds.entries()) {
      const { type, ir } = exportDiagram(doc, id)
      expect(lintDiagram(type, ir)).toEqual([])
      const snapshot = readDiagramSnapshot(doc, id)
      const placed = snapshot.nodes.filter((node) => node.nodeType !== 'system')
      expect(placed.every((node) => snapshot.layout[node.key] !== undefined)).toBe(true)
      expect(snapshot.type).toBe(index === 0 ? 'usecase' : 'class')
    }

    expect(undo.undoStack).toHaveLength(1)
    undo.undo()
    expect(listDiagrams(doc)).toEqual(before)
    undo.redo()
    expect(readDiagramSnapshot(doc, listDiagrams(doc)[1]!.id).nodes).toHaveLength(3)
  })

  it('replaces only its own tab when the file holds one diagram', async () => {
    const { doc, undo } = seededDoc()
    await importText(doc, JSON.stringify(sampleFile))
    const [useCaseTab, classTab] = listDiagrams(doc)
    const useCaseBefore = irOf(doc, 0)

    const result = await importText(
      doc,
      JSON.stringify({
        schemaVersion: '1.2',
        classes: [{ id: 'c1', name: 'Loan', kind: 'class', isAbstract: false, attributes: [], methods: [] }],
        relations: [],
        constraints: [],
      }),
    )

    expect(result.diagramIds).toEqual([classTab?.id])
    // Same tabs, same names, same use case diagram: only the class diagram changed.
    expect(listDiagrams(doc)).toEqual([useCaseTab, classTab])
    expect(irOf(doc, 0)).toEqual(useCaseBefore)
    expect(irOf(doc, 1)).toMatchObject({ classes: [expect.objectContaining({ name: 'Loan' })] })
    expect(undo.undoStack).toHaveLength(2)
    undo.undo()
    expect((irOf(doc, 1) as { classes: { name: string }[] }).classes.map((item) => item.name)).toEqual([
      'Item',
      'Book',
      'Status',
    ])
  })

  it('creates the tab when the document has none of that type', async () => {
    const doc = new Y.Doc()
    const result = await importText(doc, JSON.stringify(sampleFile.usecase))
    expect(listDiagrams(doc).map((diagram) => [diagram.id, diagram.type])).toEqual([[result.activeId, 'usecase']])
    expect(irOf(doc, 0)).toMatchObject({ system: { name: 'Library' } })
  })

  it('leaves the document untouched when the file is refused', async () => {
    const { doc, undo } = seededDoc()
    const state = Y.encodeStateAsUpdate(doc)
    const broken = structuredClone(sampleFile)
    broken.usecase.relations[0]!.from = 'a404'

    await expect(planImport(JSON.stringify(broken))).rejects.toThrowError(ImportError)
    expect(Y.encodeStateAsUpdate(doc)).toEqual(state)
    expect(undo.undoStack).toHaveLength(0)
  })
})
