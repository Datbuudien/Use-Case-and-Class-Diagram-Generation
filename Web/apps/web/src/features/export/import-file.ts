// Reading a diagram file back in: a project file exported here, a dataset sample file (usecase + class), or the IR
// of a single diagram. Everything that can fail — JSON, format, schema, dangling references, layout — is decided on a
// scratch document first, so a file that cannot be applied never touches the shared one. What survives that is written
// in ONE transaction with LOCAL_ORIGIN, which makes the whole import a single undo step (KI-022).
import {
  applyIr,
  createDiagram,
  deleteDiagram,
  DiagramError,
  lintDiagram,
  listDiagrams,
  LOCAL_ORIGIN,
  readDiagramSnapshot,
  writeLayout,
  type DiagramType,
  type LayoutEntry,
  type LayoutInput,
  type LintError,
} from '@uml/diagram-core'
import * as Y from 'yjs'
import { z } from 'zod'
import { messages } from '@/messages/vi'
import { ProjectFile, PROJECT_FILE_FORMAT, PROJECT_FILE_VERSION, type ParsedProjectFile } from './project-file'

/** Nothing of the scratch document is kept, but its writes must not look like the user's (they are never undone). */
const SCRATCH_ORIGIN = 'import-scratch'

export type ImportKind = 'project' | 'sample' | 'diagram'

/** A lint problem, plus which diagram of the file it came from. */
export type ImportProblem = LintError & { diagram: string }

/** Thrown while planning: the file cannot be applied at all, and no document was touched. */
export class ImportError extends Error {
  readonly problems: readonly ImportProblem[]

  constructor(message: string, problems: readonly ImportProblem[] = []) {
    super(message)
    this.name = 'ImportError'
    this.problems = problems
  }
}

export type PlannedDiagram = {
  name: string
  type: DiagramType
  ir: unknown
  /** IR id → position, taken from the file or computed with ELK when the format carries none. */
  layout: Record<string, LayoutEntry>
}

export type ImportPlan = {
  kind: ImportKind
  /** `document`: every tab is replaced. `diagram`: only the tab of that type is. */
  target: 'document' | 'diagram'
  diagrams: PlannedDiagram[]
  /** Lint problems that do not prevent the import — the user decides whether to go on. */
  warnings: readonly ImportProblem[]
}

export type ImportResult = { diagramIds: string[]; activeId: string }

const DIAGRAM_NAMES: Record<DiagramType, string> = {
  usecase: messages.diagram.defaultUseCaseName,
  class: messages.diagram.defaultClassName,
}

const isRecord = (value: unknown): value is Record<string, unknown> =>
  typeof value === 'object' && value !== null && !Array.isArray(value)

/** What the planner works on: one diagram of the file, with its layout when the format has one. */
type Entry = { name: string; type: DiagramType; ir: unknown; layout?: Record<string, LayoutEntry> }

type Detected = { kind: ImportKind; target: ImportPlan['target']; entries: Entry[] }

const SampleFile = z.looseObject({ usecase: z.unknown(), class: z.unknown() })

function detectProject(json: Record<string, unknown>): Detected {
  const version = json.formatVersion
  if (version !== PROJECT_FILE_VERSION) {
    throw new ImportError(messages.import.unsupportedVersion(typeof version === 'number' ? version : '?'))
  }
  const parsed = ProjectFile.safeParse(json)
  if (!parsed.success) throw new ImportError(messages.import.badProjectFile, envelopeProblems(parsed.error))
  const file: ParsedProjectFile = parsed.data
  return {
    kind: 'project',
    target: 'document',
    entries: file.diagrams.map((diagram) => ({
      name: diagram.name,
      type: diagram.type,
      ir: diagram.ir,
      layout: diagram.layout,
    })),
  }
}

/** Problems of the envelope itself (not of an IR), shown the same way as lint problems. */
const envelopeProblems = (error: z.ZodError): ImportProblem[] =>
  error.issues.slice(0, 20).map((issue) => ({
    diagram: '',
    code: 'file',
    path: issue.path.length > 0 ? issue.path.join('.') : 'file',
    message: issue.message,
  }))

/** A single diagram IR is recognised by the collections it must have; the two shapes cannot be confused. */
function irTypeOf(json: Record<string, unknown>): DiagramType | undefined {
  if (Array.isArray(json.classes)) return 'class'
  if (Array.isArray(json.useCases) || Array.isArray(json.actors) || isRecord(json.system)) return 'usecase'
  return undefined
}

function detect(json: unknown): Detected {
  if (!isRecord(json)) throw new ImportError(messages.import.unknownFormat)
  if (json.format === PROJECT_FILE_FORMAT) return detectProject(json)

  const sample = SampleFile.safeParse(json)
  if (sample.success && isRecord(sample.data.usecase) && isRecord(sample.data.class)) {
    return {
      kind: 'sample',
      target: 'document',
      entries: [
        { name: DIAGRAM_NAMES.usecase, type: 'usecase', ir: sample.data.usecase },
        { name: DIAGRAM_NAMES.class, type: 'class', ir: sample.data.class },
      ],
    }
  }

  const type = irTypeOf(json)
  if (type) return { kind: 'diagram', target: 'diagram', entries: [{ name: DIAGRAM_NAMES[type], type, ir: json }] }
  throw new ImportError(messages.import.unknownFormat)
}

const problemsOf = (diagram: string, errors: readonly LintError[]): ImportProblem[] =>
  errors.map((error) => ({ ...error, diagram }))

/** Layout of the elements of `diagramId`, translated from document keys into the IR ids of this export. */
const byIrId = (boxes: Record<string, LayoutEntry>, idToKey: Record<string, string>): Record<string, LayoutEntry> => {
  const layout: Record<string, LayoutEntry> = {}
  for (const [irId, key] of Object.entries(idToKey)) {
    const box = boxes[key]
    if (box) layout[irId] = box
  }
  return layout
}

/**
 * Applies every diagram of the file to a scratch document. Schema errors and dangling references stop the import
 * here — `applyIr` refuses them, and a document that kept them could not be drawn. Everything else lint has to say is
 * a warning: an unfinished diagram is still worth importing and fixing in the editor.
 */
async function planDiagrams(detected: Detected): Promise<ImportPlan> {
  const scratch = new Y.Doc()
  const diagrams: PlannedDiagram[] = []
  const warnings: ImportProblem[] = []
  try {
    for (const entry of detected.entries) {
      const id = createDiagram(scratch, { type: entry.type, name: entry.name }, SCRATCH_ORIGIN)
      let idToKey: Record<string, string>
      try {
        idToKey = applyIr(scratch, id, entry.ir, { mode: 'replace', origin: SCRATCH_ORIGIN }).idToKey
      } catch (error) {
        if (!(error instanceof DiagramError)) throw error
        throw new ImportError(messages.import.blocked, problemsOf(entry.name, error.errors))
      }
      warnings.push(...problemsOf(entry.name, lintDiagram(entry.type, entry.ir)))
      // A format that carries no layout gets one now, so an imported diagram is readable straight away. A project
      // file keeps its own, including the gaps: a node that had no stored position gets back the place it had.
      let layout = entry.layout
      if (!layout) {
        const { layoutDiagram } = await import('@uml/diagram-core/layout')
        layout = byIrId(await layoutDiagram(readDiagramSnapshot(scratch, id)), idToKey)
      }
      diagrams.push({ name: entry.name, type: entry.type, ir: entry.ir, layout })
    }
  } finally {
    scratch.destroy()
  }
  return { kind: detected.kind, target: detected.target, diagrams, warnings }
}

/** Reads a file and decides what it would do — throws `ImportError` when it cannot be applied at all. */
export async function planImport(text: string): Promise<ImportPlan> {
  let json: unknown
  try {
    json = JSON.parse(text)
  } catch {
    throw new ImportError(messages.import.invalidJson)
  }
  return planDiagrams(detect(json))
}

const writeInto = (doc: Y.Doc, diagramId: string, diagram: PlannedDiagram) => {
  const { idToKey } = applyIr(doc, diagramId, diagram.ir, { mode: 'replace' })
  const layout: LayoutInput = {}
  for (const [irId, box] of Object.entries(diagram.layout)) {
    const key = idToKey[irId]
    if (key) layout[key] = box
  }
  writeLayout(doc, diagramId, layout)
}

const addDiagram = (doc: Y.Doc, diagram: PlannedDiagram): string => {
  const id = createDiagram(doc, { type: diagram.type, name: diagram.name })
  writeInto(doc, id, diagram)
  return id
}

/** Writes a plan into the document: one transaction, so one undo step, and every client sees it arrive at once. */
export function applyImport(doc: Y.Doc, plan: ImportPlan): ImportResult {
  const ids: string[] = []
  if (plan.diagrams.length === 0) return { diagramIds: ids, activeId: '' }
  doc.transact(() => {
    if (plan.target === 'document') {
      for (const existing of listDiagrams(doc)) deleteDiagram(doc, existing.id)
      for (const diagram of plan.diagrams) ids.push(addDiagram(doc, diagram))
      return
    }
    const [diagram] = plan.diagrams
    if (!diagram) return
    // A single IR replaces the tab it belongs to, keeping that tab's name; there is one when the document was seeded.
    const existing = listDiagrams(doc).find((info) => info.type === diagram.type)
    if (!existing) {
      ids.push(addDiagram(doc, diagram))
      return
    }
    writeInto(doc, existing.id, diagram)
    ids.push(existing.id)
  }, LOCAL_ORIGIN)
  return { diagramIds: ids, activeId: ids[0] ?? '' }
}
