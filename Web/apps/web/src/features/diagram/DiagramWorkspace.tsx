import { useMemo } from 'react'
import type * as Y from 'yjs'
import { useCollab, useDiagramSnapshot } from '@/features/collab'
import { DiagramCanvas } from './canvas/DiagramCanvas'
import { DiagramContext } from './canvas/diagram-context'
import { Inspector } from './inspector/Inspector'
import { LintContext } from './lint/lint-context'
import { ProblemsPanel } from './lint/ProblemsPanel'
import { useDiagramLint } from './lint/use-diagram-lint'
import { Palette } from './palette/Palette'

export type DiagramWorkspaceProps = { doc: Y.Doc; diagramId: string }

/** Palette, canvas, problems and inspector of one diagram, sharing a single snapshot of the document. */
export function DiagramWorkspace({ doc, diagramId }: DiagramWorkspaceProps) {
  const snapshot = useDiagramSnapshot(doc, diagramId)
  const lint = useDiagramLint(snapshot)
  const { role } = useCollab()
  const canEdit = role !== 'viewer'
  const context = useMemo(
    () => (snapshot ? { doc, diagramId, snapshot, canEdit } : null),
    [doc, diagramId, snapshot, canEdit],
  )
  if (!context) return null
  return (
    <DiagramContext.Provider value={context}>
      <LintContext.Provider value={lint}>
        <div className="flex min-h-0 flex-1">
          <Palette />
          <div className="flex min-h-0 min-w-0 flex-1 flex-col">
            <DiagramCanvas />
            <ProblemsPanel />
          </div>
          <Inspector />
        </div>
      </LintContext.Provider>
    </DiagramContext.Provider>
  )
}
