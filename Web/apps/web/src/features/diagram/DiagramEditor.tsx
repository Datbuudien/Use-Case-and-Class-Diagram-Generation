import { ReactFlowProvider } from '@xyflow/react'
import { useCollab, useDiagramList } from '@/features/collab'
import { ConditionDialog } from './ConditionDialog'
import { DiagramTabs } from './DiagramTabs'
import { DiagramToolbar } from './DiagramToolbar'
import { DiagramWorkspace } from './DiagramWorkspace'
import { useEditorStore } from './editor-store'

export type DiagramEditorProps = { title?: string }

/** Tabs over the diagrams of the shared document, a toolbar, and the workspace of the active diagram. */
export function DiagramEditor({ title }: DiagramEditorProps) {
  const { doc, undo } = useCollab()
  const diagrams = useDiagramList(doc)
  const chosenId = useEditorStore((state) => state.activeDiagramId)
  const setActiveDiagram = useEditorStore((state) => state.setActiveDiagram)
  const active = diagrams.find((diagram) => diagram.id === chosenId) ?? diagrams[0]

  const select = (diagramId: string) => {
    // A tab switch closes the current undo step so it never merges with edits made in another diagram.
    undo.stopCapturing()
    setActiveDiagram(diagramId)
  }

  return (
    <ReactFlowProvider>
      <div className="flex h-svh flex-col bg-background text-foreground">
        <header className="flex flex-wrap items-center justify-between gap-2 border-b px-3 py-2">
          <div className="flex min-w-0 items-center gap-3">
            {title && <h1 className="truncate text-sm font-semibold">{title}</h1>}
            <DiagramTabs diagrams={diagrams} activeId={active?.id} onSelect={select} />
          </div>
          <DiagramToolbar activeDiagramId={active?.id} onSampleOpened={({ usecaseId }) => select(usecaseId)} />
        </header>
        {active && <DiagramWorkspace key={active.id} doc={doc} diagramId={active.id} />}
        <ConditionDialog />
      </div>
    </ReactFlowProvider>
  )
}
