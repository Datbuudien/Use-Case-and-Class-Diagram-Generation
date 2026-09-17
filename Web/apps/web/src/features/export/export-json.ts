import { exportDiagram, lintDiagram } from '@uml/diagram-core'
import type * as Y from 'yjs'
import { fileNameFor } from './file-name'

export type IrJsonFile = { fileName: string; text: string; problemCount: number }

/** The IR of one diagram exactly as `exportDiagram` produces it, plus how many lint errors it still has. */
export function irJsonFile(doc: Y.Doc, diagram: { id: string; name: string }): IrJsonFile {
  const { type, ir } = exportDiagram(doc, diagram.id)
  return {
    fileName: fileNameFor(diagram.name, 'json'),
    text: `${JSON.stringify(ir, null, 2)}\n`,
    problemCount: lintDiagram(type, ir).length,
  }
}
