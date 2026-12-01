import { useMemo } from 'react'
import type * as Y from 'yjs'
import { ErrorBoundary } from '@/app/ErrorBoundary'
import { useCollab, useDiagramSnapshot } from '@/features/collab'
import { DiagramCanvas } from './canvas/DiagramCanvas'
import { DiagramContext } from './canvas/diagram-context'
import { Inspector } from './inspector/Inspector'
import { LintContext } from './lint/lint-context'
import { ProblemsPanel } from './lint/ProblemsPanel'
import { useDiagramLint } from './lint/use-diagram-lint'
import { Palette } from './palette/Palette'

export type DiagramWorkspaceProps = { doc: Y.Doc; diagramId: string }

/** Palette and inspector, canvas and problems of one diagram, sharing a single snapshot of the document. */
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
        {/* A view that throws is contained here: the document, the tabs and the toolbar above stay as they are.
            Opening another diagram remounts this whole subtree anyway (the editor keys it by diagram), so the
            reset key only matters if that ever changes. */}
        <ErrorBoundary resetKey={diagramId}>
          <div className="flex min-h-0 flex-1">
            {/* Palette and inspector share one column, so the canvas keeps its width beside the AI panel. */}
            <div className="bg-card flex w-72 shrink-0 flex-col overflow-y-auto border-r">
              <Palette />
              <Inspector />
            </div>
            <div className="relative flex min-h-0 min-w-0 flex-1 flex-col">
              <DiagramCanvas />
              <ProblemsPanel />
            </div>
          </div>
        </ErrorBoundary>
      </LintContext.Provider>
    </DiagramContext.Provider>
  )
}
