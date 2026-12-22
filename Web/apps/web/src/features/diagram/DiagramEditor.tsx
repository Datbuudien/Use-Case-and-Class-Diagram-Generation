import { ReactFlowProvider } from '@xyflow/react'
import { ArrowLeft, Info, Shapes, X } from 'lucide-react'
import { useEffect, useState, type ReactNode } from 'react'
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
import { ExportMenu } from '@/features/export'
import { messages } from '@/messages'
import { BrandLogo } from '@/shared/ui/brand-mark'
import { Button } from '@/shared/ui/button'
import { Hint } from '@/shared/ui/hint'
import { IconButton } from '@/shared/ui/icon-button'
import { EmptyState } from '@/shared/ui/state-view'
import { AiPanelToggle } from './AiPanelToggle'
import { ConditionDialog } from './ConditionDialog'
import { DiagramTabs } from './DiagramTabs'
import { DiagramToolbar } from './DiagramToolbar'
import { DiagramWorkspace } from './DiagramWorkspace'
import { INSPECTOR_DOCKED, SIDEBAR_DOCKED, useEditorStore } from './editor-store'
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
  /** What somebody has to know about this editor before drawing in it, such as that nothing is kept. */
  notice?: string
}

/** Side panels follow the window: beside the canvas while there is room, over it and closed when there is not. */
function usePanelsFollowWidth() {
  const fitPanelsToWidth = useEditorStore((state) => state.fitPanelsToWidth)
  useEffect(() => {
    const widths = [SIDEBAR_DOCKED, INSPECTOR_DOCKED].flatMap((query) => window.matchMedia?.(query) ?? [])
    for (const width of widths) width.addEventListener('change', fitPanelsToWidth)
    return () => {
      for (const width of widths) width.removeEventListener('change', fitPanelsToWidth)
    }
  }, [fitPanelsToWidth])
}

/**
 * The editor of one shared document. A top bar for the project, then a grid: drawing tools on the left, the tabs and
 * the canvas in the middle, one panel on the right (the properties or the assistant), and a status bar across.
 */
export function DiagramEditor({ title, titleHint, projectId, projectName, headerActions, notice }: DiagramEditorProps) {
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
  const [noticeClosed, setNoticeClosed] = useState(false)
  usePanelsFollowWidth()

  const select = (diagramId: string) => {
    // A tab switch closes the current undo step so it never merges with edits made in another diagram.
    undo.stopCapturing()
    setActiveDiagram(diagramId)
  }

  return (
    <ReactFlowProvider>
      <AiHighlightProvider doc={doc}>
        <div className="bg-background text-foreground flex h-svh flex-col overflow-hidden">
          <header className="bg-surface flex h-12 shrink-0 items-center gap-3 border-b px-2 sm:px-3">
            <div className="flex min-w-0 flex-1 items-center gap-2">
              {/* Only for a project: the playground is reached by its own address and has no dashboard behind it. */}
              {projectId && (
                <Hint label={messages.collab.backToProjects}>
                  <Button
                    asChild
                    variant="ghost"
                    size="icon"
                    aria-label={messages.collab.backToProjects}
                    data-testid="back-to-projects"
                  >
                    <Link to="/">
                      <ArrowLeft />
                    </Link>
                  </Button>
                </Hint>
              )}
              <BrandLogo className="size-6 max-md:hidden" />
              {title && (
                <h1 className="min-w-0 truncate text-sm font-semibold" title={titleHint ?? title}>
                  {title}
                </h1>
              )}
              {active && (
                <p className="text-muted-foreground flex min-w-0 shrink-[2] items-center gap-2 text-sm max-lg:hidden">
                  <span aria-hidden>/</span>
                  <span className="truncate">{active.name}</span>
                </p>
              )}
              <CollabStatusBadge state={collab} />
            </div>
            <div className="flex shrink-0 items-center gap-1.5 sm:gap-2">
              <PresenceAvatars peers={people} />
              {headerActions}
              <ExportMenu diagram={active} projectName={projectName} projectId={projectId} />
              <AiPanelToggle />
            </div>
          </header>
          <ReconnectBanner state={collab} />
          {notice && !noticeClosed && (
            <div
              role="note"
              className="bg-accent text-accent-foreground flex shrink-0 items-center gap-2 border-b px-3 py-1 text-xs"
            >
              <Info aria-hidden className="size-3.5 shrink-0" />
              <p className="min-w-0 flex-1">{notice}</p>
              <IconButton size="icon-xs" label={messages.app.close} onClick={() => setNoticeClosed(true)}>
                <X />
              </IconButton>
            </div>
          )}
          <div className="relative grid min-h-0 flex-1 grid-cols-[auto_minmax(0,1fr)_auto_auto] grid-rows-[auto_minmax(0,1fr)_auto_auto]">
            <div className="bg-surface col-start-2 row-start-1 flex min-h-10 min-w-0 flex-wrap items-center justify-between gap-x-3 gap-y-1 border-b px-2 py-1">
              <div className="min-w-60 flex-1">
                <DiagramTabs diagrams={diagrams} activeId={active?.id} onSelect={select} />
              </div>
              <DiagramToolbar
                activeDiagram={active}
                projectId={projectId}
                onImported={({ activeId }) => activeId && select(activeId)}
              />
            </div>
            {active ? (
              <DiagramWorkspace key={active.id} doc={doc} diagramId={active.id} />
            ) : (
              <div className="col-start-2 row-start-2 grid place-items-center">
                <EmptyState
                  compact
                  icon={Shapes}
                  title={messages.diagram.none}
                  description={collab.role === 'viewer' ? undefined : messages.diagram.noneHint}
                />
              </div>
            )}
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
