import { ReactFlowProvider } from '@xyflow/react'
import { ArrowLeft, Workflow } from 'lucide-react'
import type { ReactNode } from 'react'
import { Link } from 'react-router'
import {
  AiHighlightProvider,
  CollabStatusBadge,
  PresenceAvatars,
  ReconnectBanner,
  usePresencePeople,
  useCollab,
  useDiagramList,
} from '@/features/collab'
import { AiPanel } from '@/features/ai'
import { messages } from '@/messages'
import { Button } from '@/shared/ui/button'
import { Hint } from '@/shared/ui/hint'
import { ThemeToggle } from '@/shared/ui/theme-toggle'
import { ConditionDialog } from './ConditionDialog'
import { DiagramTabs } from './DiagramTabs'
import { DiagramToolbar } from './DiagramToolbar'
import { DiagramWorkspace } from './DiagramWorkspace'
import { useEditorStore } from './editor-store'
import { useRevealStore } from './reveal/reveal-store'
import { ShortcutsDialog } from './shortcuts/ShortcutsDialog'

export type DiagramEditorProps = {
  title?: string
  /** A line about the title, shown on hover. */
  titleHint?: string
  /** The project this document belongs to, when there is one: what the snapshot calls need. */
  projectId?: string
  /** The project name on its own, for the exported project file (the title may be a sentence). */
  projectName?: string
  /** What the page adds to the header, next to the people who are here (sharing the project). */
  headerActions?: ReactNode
}

/** Tabs over the diagrams of the shared document, a toolbar, and the workspace of the active diagram. */
export function DiagramEditor({ title, titleHint, projectId, projectName, headerActions }: DiagramEditorProps) {
  const collab = useCollab()
  const { doc, undo, provider } = collab
  const diagrams = useDiagramList(doc)
  const people = usePresencePeople(provider)
  const chosenId = useEditorStore((state) => state.activeDiagramId)
  const setActiveDiagram = useEditorStore((state) => state.setActiveDiagram)
  const active = diagrams.find((diagram) => diagram.id === chosenId) ?? diagrams[0]
  const aiPanelOpen = useEditorStore((state) => state.aiPanelOpen)
  const setAiPanelOpen = useEditorStore((state) => state.setAiPanelOpen)
  const requestReveal = useRevealStore((state) => state.request)

  const select = (diagramId: string) => {
    // A tab switch closes the current undo step so it never merges with edits made in another diagram.
    undo.stopCapturing()
    setActiveDiagram(diagramId)
  }

  return (
    <ReactFlowProvider>
      <AiHighlightProvider doc={doc}>
        <div className="bg-background text-foreground flex h-svh flex-col">
          <header className="bg-card relative z-10 flex flex-wrap items-center justify-between gap-2 border-b px-3 py-1.5">
            <div className="flex min-w-0 items-center gap-3">
              {/* Only for a project: the playground is reached by its own address and has no dashboard behind it. */}
              {projectId && (
                <Hint label={messages.collab.backToProjects}>
                  <Button
                    asChild
                    variant="ghost"
                    size="icon-sm"
                    aria-label={messages.collab.backToProjects}
                    data-testid="back-to-projects"
                  >
                    <Link to="/">
                      <ArrowLeft />
                    </Link>
                  </Button>
                </Hint>
              )}
              {title && (
                <h1 className="flex min-w-0 items-center gap-2 text-sm font-semibold" title={titleHint}>
                  <span
                    aria-hidden
                    className="bg-primary text-primary-foreground grid size-6 shrink-0 place-items-center rounded-md"
                  >
                    <Workflow className="size-3.5" />
                  </span>
                  <span className="truncate">{title}</span>
                </h1>
              )}
              <DiagramTabs diagrams={diagrams} activeId={active?.id} onSelect={select} />
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <PresenceAvatars peers={people} />
              {headerActions}
              <CollabStatusBadge state={collab} />
              <ThemeToggle />
              <DiagramToolbar
                activeDiagram={active}
                projectId={projectId}
                projectName={projectName}
                onImported={({ activeId }) => activeId && select(activeId)}
              />
            </div>
          </header>
          <ReconnectBanner state={collab} />
          <div className="flex min-h-0 flex-1">
            {active ? <DiagramWorkspace key={active.id} doc={doc} diagramId={active.id} /> : <div className="flex-1" />}
            <AiPanel
              open={aiPanelOpen}
              projectId={projectId}
              activeDiagram={active}
              onShowDiagram={select}
              onGenerated={({ jobId, diagramIds }) => {
                // The staging is all motion; somebody who asked the system for less of it gets the diagram as is.
                if (!window.matchMedia?.('(prefers-reduced-motion: reduce)').matches) requestReveal(diagramIds, jobId)
              }}
              onClose={() => setAiPanelOpen(false)}
            />
          </div>
          <ConditionDialog />
          <ShortcutsDialog />
        </div>
      </AiHighlightProvider>
    </ReactFlowProvider>
  )
}
