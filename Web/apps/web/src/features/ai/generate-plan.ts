// Where a generation goes. "Replace" writes into the diagrams that are there — the open one when it is of the right
// kind, otherwise the first of that kind, or a new one the collaboration service creates when there is none. "New
// tabs" creates empty diagrams first and names them in the request, so the old ones stay as they were.
import { createDiagram, deleteDiagram, findDiagram, listDiagrams, readDiagramSnapshot } from '@uml/diagram-core'
import type * as Y from 'yjs'
import { messages } from '@/messages'
import type { DiagramKind } from './api'

export type Placement = 'replace' | 'new-tabs'

/** Which diagram kinds a generation writes, as the composer's toggles hold them. */
export type GenerateTargets = Record<DiagramKind, boolean>

export const chosenTargets = (targets: GenerateTargets): DiagramKind[] =>
  (['usecase', 'class'] as const).filter((kind) => targets[kind])

export type GeneratePlan = {
  diagramIds: Partial<Record<DiagramKind, string>>
  /** Tabs created for this run, to remove again if it fails or is cancelled. */
  createdTabs: string[]
  /** Diagrams with content the run would overwrite: the user is asked first. */
  overwrites: string[]
}

/**
 * Tabs made for the AI are not the user's own edit: this origin keeps them out of the undo history (the undo manager
 * tracks the local origin only) — the way back from a generation is "Hoàn tác lần AI", not Ctrl+Z.
 */
export const AI_TAB_ORIGIN = 'ai-tabs'

const hasContent = (doc: Y.Doc, diagramId: string): boolean =>
  readDiagramSnapshot(doc, diagramId).nodes.some((node) => node.nodeType !== 'system')

/** What replacing would write into, without changing anything. */
export function planReplace(doc: Y.Doc, targets: DiagramKind[], activeDiagramId?: string): GeneratePlan {
  const diagrams = listDiagrams(doc)
  const diagramIds: Partial<Record<DiagramKind, string>> = {}
  for (const kind of targets) {
    const active = diagrams.find((d) => d.id === activeDiagramId && d.type === kind)
    const chosen = active ?? diagrams.find((d) => d.type === kind)
    if (chosen) diagramIds[kind] = chosen.id
  }
  const overwrites = Object.values(diagramIds).filter((id) => hasContent(doc, id))
  return { diagramIds, createdTabs: [], overwrites }
}

/** Creates one empty tab per target. */
export function planNewTabs(doc: Y.Doc, targets: DiagramKind[]): GeneratePlan {
  const diagramIds: Partial<Record<DiagramKind, string>> = {}
  for (const kind of targets) {
    diagramIds[kind] = createDiagram(doc, { type: kind, name: messages.ai.newTabName[kind] }, AI_TAB_ORIGIN)
  }
  return { diagramIds, createdTabs: Object.values(diagramIds), overwrites: [] }
}

/** Removes tabs made for a run that did not write into them (still empty: nobody drew there meanwhile). */
export function removeUnusedTabs(doc: Y.Doc, tabs: string[]): void {
  for (const id of tabs) {
    if (findDiagram(doc, id) && !hasContent(doc, id)) deleteDiagram(doc, id, AI_TAB_ORIGIN)
  }
}
