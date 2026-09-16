// Opens a dataset sample file (usecase + class IR) as two fresh tabs in ONE undoable transaction.
// Everything that can fail (JSON, schema, references, layout) runs on a scratch document first,
// so an invalid file never touches the shared document.
import {
  applyIr,
  createDiagram,
  deleteDiagram,
  DiagramError,
  listDiagrams,
  LOCAL_ORIGIN,
  readDiagramSnapshot,
  writeLayout,
  type DiagramType,
  type IdToKey,
  type LayoutInput,
} from '@uml/diagram-core'
import * as Y from 'yjs'
import { z } from 'zod'
import { messages } from '@/messages/vi'

const SampleFile = z.looseObject({ usecase: z.unknown(), class: z.unknown() })

export class SampleFileError extends Error {
  constructor(message: string) {
    super(message)
    this.name = 'SampleFileError'
  }
}

export type OpenedSample = { usecaseId: string; classId: string }

const DIAGRAM_NAMES: Record<DiagramType, string> = {
  usecase: messages.diagram.defaultUseCaseName,
  class: messages.diagram.defaultClassName,
}

function parseSample(text: string) {
  let json: unknown
  try {
    json = JSON.parse(text)
  } catch {
    throw new SampleFileError(messages.diagram.invalidJson)
  }
  const parsed = SampleFile.safeParse(json)
  if (!parsed.success) throw new SampleFileError(messages.diagram.notASample)
  return parsed.data
}

type Prepared = { type: DiagramType; ir: unknown; layoutById: Record<string, LayoutInput[string]> }

/** Validates one diagram on a scratch document and computes its layout keyed by IR id. */
async function prepare(scratch: Y.Doc, type: DiagramType, ir: unknown): Promise<Prepared> {
  const id = createDiagram(scratch, { type, name: DIAGRAM_NAMES[type] }, 'scratch')
  let idToKey: IdToKey
  try {
    idToKey = applyIr(scratch, id, ir, { mode: 'replace', origin: 'scratch' }).idToKey
  } catch (error) {
    if (!(error instanceof DiagramError)) throw error
    const detail = error.errors
      .slice(0, 3)
      .map((problem) => `${problem.code} (${problem.path})`)
      .join(', ')
    throw new SampleFileError(messages.diagram.invalidDiagram(DIAGRAM_NAMES[type], detail || error.message))
  }
  const { layoutDiagram } = await import('@uml/diagram-core/layout')
  const layout = await layoutDiagram(readDiagramSnapshot(scratch, id))
  const layoutById: Prepared['layoutById'] = {}
  for (const [irId, key] of Object.entries(idToKey)) {
    const box = layout[key]
    if (box) layoutById[irId] = box
  }
  return { type, ir, layoutById }
}

export async function openSample(doc: Y.Doc, text: string): Promise<OpenedSample> {
  const sample = parseSample(text)
  const scratch = new Y.Doc()
  let prepared: Prepared[]
  try {
    prepared = [await prepare(scratch, 'usecase', sample.usecase), await prepare(scratch, 'class', sample.class)]
  } finally {
    scratch.destroy()
  }

  const ids: Partial<Record<DiagramType, string>> = {}
  doc.transact(() => {
    for (const diagram of listDiagrams(doc)) deleteDiagram(doc, diagram.id)
    for (const { type, ir, layoutById } of prepared) {
      const id = createDiagram(doc, { type, name: DIAGRAM_NAMES[type] })
      const { idToKey } = applyIr(doc, id, ir, { mode: 'replace' })
      const layout: LayoutInput = {}
      for (const [irId, box] of Object.entries(layoutById)) {
        const key = idToKey[irId]
        if (key) layout[key] = box
      }
      writeLayout(doc, id, layout)
      ids[type] = id
    }
  }, LOCAL_ORIGIN)
  return { usecaseId: ids.usecase as string, classId: ids.class as string }
}
