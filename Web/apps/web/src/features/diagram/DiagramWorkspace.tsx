import { useMemo } from 'react'
import type * as Y from 'yjs'
import { ErrorBoundary, ErrorFallback } from '@/app/ErrorBoundary'
import { useCollab, useDiagramSnapshot } from '@/features/collab'
import { CanvasControls } from './canvas/CanvasControls'
import { DiagramCanvas } from './canvas/DiagramCanvas'
import { DiagramContext } from './canvas/diagram-context'
import { Inspector } from './inspector/Inspector'
import { LintContext } from './lint/lint-context'
import { ProblemsPanel } from './lint/ProblemsPanel'
import { useDiagramLint } from './lint/use-diagram-lint'
import { EditorSidebar } from './sidebar/EditorSidebar'

export type DiagramWorkspaceProps = { doc: Y.Doc; diagramId: string }

/**
 * Everything about one diagram — drawing tools, canvas, properties, problems — sharing a single snapshot of the
 * document. It renders no element of its own: each part takes its place in the grid of the editor.
 */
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
        <ErrorBoundary
          resetKey={diagramId}
          fallback={(error, retry) => (
            <div className="col-start-2 row-start-2 flex min-h-0">
              <ErrorFallback error={error} onRetry={retry} />
            </div>
          )}
        >
          <EditorSidebar />
          <main className="relative col-start-2 row-start-2 flex min-h-0 min-w-0">
            <DiagramCanvas />
          </main>
          <Inspector />
          <CanvasControls />
          <ProblemsPanel />
        </ErrorBoundary>
      </LintContext.Provider>
    </DiagramContext.Provider>
  )
}
