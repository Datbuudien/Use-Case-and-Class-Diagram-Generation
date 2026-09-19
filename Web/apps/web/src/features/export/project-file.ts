// The `.json` file that carries a whole project: every diagram of the document with its IR and its layout.
// Layout is keyed by IR id, not by document key: the keys are regenerated on every export, so a file keyed by them
// would only fit the document it came from (KI-001). The file is therefore self-contained and re-importable anywhere.
import {
  listDiagrams,
  readDiagramSnapshot,
  SCHEMA_VERSION,
  snapshotToIr,
  type ClassDiagram,
  type DiagramType,
  type LayoutEntry,
  type UseCaseDiagram,
} from '@uml/diagram-core'
import type * as Y from 'yjs'
import { z } from 'zod'
import { fileNameFor } from './file-name'

export const PROJECT_FILE_FORMAT = 'uml-collab-project'
/** Version of the envelope below, not of the IR: it changes only when the shape around `ir` changes. */
export const PROJECT_FILE_VERSION = 1

const Coordinate = z.number()
const LayoutEntrySchema = z.object({
  x: Coordinate,
  y: Coordinate,
  w: Coordinate.optional(),
  h: Coordinate.optional(),
})

/** The envelope only. `ir` is left as an object on purpose: schema and lint judge it, and their errors are the ones worth showing. */
export const ProjectFile = z.object({
  format: z.literal(PROJECT_FILE_FORMAT),
  formatVersion: z.literal(PROJECT_FILE_VERSION),
  schemaVersion: z.literal(SCHEMA_VERSION),
  exportedAt: z.string(),
  /** The project name as it was, kept because the file name loses it (diacritics, punctuation). Informational. */
  name: z.string().optional(),
  diagrams: z
    .array(
      z.object({
        name: z.string().min(1),
        type: z.enum(['usecase', 'class']),
        ir: z.looseObject({}),
        layout: z.record(z.string(), LayoutEntrySchema).default({}),
      }),
    )
    .min(1),
})

export type ParsedProjectFile = z.infer<typeof ProjectFile>

export type ProjectFileDiagram = {
  name: string
  type: DiagramType
  ir: UseCaseDiagram | ClassDiagram
  /** IR id → position. Nodes the IR has no id for (the system boundary) are not stored: they follow the use cases. */
  layout: Record<string, LayoutEntry>
}

export type ProjectFileContent = {
  format: typeof PROJECT_FILE_FORMAT
  formatVersion: typeof PROJECT_FILE_VERSION
  schemaVersion: typeof SCHEMA_VERSION
  exportedAt: string
  name?: string
  diagrams: ProjectFileDiagram[]
}

/** Every diagram of the document, in tab order, with the layout of each one translated into IR ids. */
export function buildProjectFile(doc: Y.Doc, projectName?: string): ProjectFileContent {
  const diagrams = listDiagrams(doc).map((info): ProjectFileDiagram => {
    const snapshot = readDiagramSnapshot(doc, info.id)
    const { ir, idToKey } = snapshotToIr(snapshot)
    const layout: Record<string, LayoutEntry> = {}
    for (const [irId, key] of Object.entries(idToKey)) {
      const entry = snapshot.layout[key]
      if (entry) layout[irId] = entry
    }
    return { name: info.name, type: info.type, ir, layout }
  })
  const name = projectName?.trim()
  return {
    format: PROJECT_FILE_FORMAT,
    formatVersion: PROJECT_FILE_VERSION,
    schemaVersion: SCHEMA_VERSION,
    exportedAt: new Date().toISOString(),
    ...(name ? { name } : {}),
    diagrams,
  }
}

export type ProjectJsonFile = { fileName: string; text: string; diagramCount: number }

export function projectJsonFile(doc: Y.Doc, projectName?: string): ProjectJsonFile {
  const content = buildProjectFile(doc, projectName)
  return {
    fileName: fileNameFor(projectName ?? 'Dự án', 'json'),
    text: `${JSON.stringify(content, null, 2)}\n`,
    diagramCount: content.diagrams.length,
  }
}
