import { addClassifier, listDiagrams, readDiagramSnapshot, writeLayout } from '@uml/diagram-core'
import { describe, expect, it } from 'vitest'
import * as Y from 'yjs'
import { docFromIr, sampleFile } from '@/test/diagram-fixtures'
import { applyImport, planImport } from './import-file'
import { buildProjectFile, projectJsonFile, type ProjectFileContent } from './project-file'

/** The timestamp is the one thing that cannot repeat; everything else must. */
const withoutTime = (file: ProjectFileContent) => ({ ...file, exportedAt: '' })

async function importedDoc(text: string) {
  const doc = new Y.Doc()
  applyImport(doc, await planImport(text))
  return doc
}

describe('project file', () => {
  it('names the layout by IR id, and has no entry for the system boundary', () => {
    const { doc, diagramId, idToKey } = docFromIr('usecase', sampleFile.usecase)
    writeLayout(doc, diagramId, {
      [idToKey.a1 as string]: { x: 10, y: 20, w: 100, h: 50 },
      [idToKey.uc1 as string]: { x: 300, y: 20 },
    })

    const file = buildProjectFile(doc, 'Thư viện  ')
    expect(file).toMatchObject({
      format: 'uml-collab-project',
      formatVersion: 1,
      schemaVersion: '1.2',
      name: 'Thư viện',
    })
    expect(file.diagrams).toHaveLength(1)
    expect(file.diagrams[0]).toMatchObject({ name: 'Library', type: 'usecase' })
    expect(file.diagrams[0]?.layout).toEqual({
      a1: { x: 10, y: 20, w: 100, h: 50 },
      uc1: { x: 300, y: 20 },
    })
    // The boundary follows the use cases and has no IR id, so it is in neither the IR nor the layout of the file.
    expect(readDiagramSnapshot(doc, diagramId).nodes.some((node) => node.nodeType === 'system')).toBe(true)
  })

  it('survives export → import → export unchanged', async () => {
    const source = await importedDoc(JSON.stringify(sampleFile))
    const first = buildProjectFile(source, 'Thư viện')

    const target = await importedDoc(JSON.stringify(first))
    const second = buildProjectFile(target, 'Thư viện')

    expect(withoutTime(second)).toEqual(withoutTime(first))
    expect(listDiagrams(target).map((diagram) => [diagram.type, diagram.name])).toEqual([
      ['usecase', 'Use Case'],
      ['class', 'Class'],
    ])
    // Not an empty comparison: the file really carries the diagrams and their positions.
    expect(first.diagrams).toHaveLength(2)
    expect(Object.keys(first.diagrams[0]?.layout ?? {}).length).toBeGreaterThan(0)
  })

  it('round-trips a diagram whose nodes were never given a position', async () => {
    const doc = new Y.Doc()
    applyImport(doc, await planImport(JSON.stringify(sampleFile)))
    // Added from the palette, so it has no layout entry: the file must not invent one.
    const classId = listDiagrams(doc)[1]?.id as string
    addClassifier(doc, classId, { name: 'Loan' })

    const first = buildProjectFile(doc)
    expect(first.name).toBeUndefined()
    const classFile = first.diagrams[1]
    expect((classFile?.ir as { classes: unknown[] }).classes).toHaveLength(4)
    expect(classFile?.layout.c4).toBeUndefined()

    const target = await importedDoc(JSON.stringify(first))
    expect(withoutTime(buildProjectFile(target))).toEqual(withoutTime(first))
  })

  it('writes a downloadable file named after the project', () => {
    const { doc } = docFromIr('class', sampleFile.class)
    const file = projectJsonFile(doc, 'Quản lý thư viện')
    expect(file.fileName).toBe('quan-ly-thu-vien.json')
    expect(file.diagramCount).toBe(1)
    expect(file.text.endsWith('\n')).toBe(true)
    expect(JSON.parse(file.text)).toMatchObject({ format: 'uml-collab-project', name: 'Quản lý thư viện' })
    expect(projectJsonFile(doc).fileName).toBe('du-an.json')
  })
})

/**
 * The dataset samples themselves, read where they live — never copied (they belong to the AI track). Vite inlines
 * them at transform time, so this needs no file system access and works in the browser-like test environment.
 */
const sampleFiles = Object.entries(
  import.meta.glob('../../../../../../ml/schema/samples/sample_*.json', {
    eager: true,
    query: '?raw',
    import: 'default',
  }) as Record<string, string>,
).map(([path, text]) => [path.slice(path.lastIndexOf('/') + 1), text] as const)

describe('project file, on the dataset samples', () => {
  it('finds the sample files', () => expect(sampleFiles.length).toBeGreaterThan(0))

  it.each(sampleFiles)('round-trips %s', async (name, text) => {
    const source = await importedDoc(text)
    const first = buildProjectFile(source, name)
    const target = await importedDoc(JSON.stringify(first))

    expect(withoutTime(buildProjectFile(target, name))).toEqual(withoutTime(first))
    expect(first.diagrams).toHaveLength(2)
  })
})
