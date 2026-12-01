import type { DiagramInfo } from '@uml/diagram-core'
import { Keyboard, LayoutGrid, Loader2, Redo2, Sparkles, Undo2 } from 'lucide-react'
import { useCollab, useUndoState } from '@/features/collab'
import { ExportMenu, ImportButton, type ImportResult } from '@/features/export'
import { SnapshotsDialog } from '@/features/snapshots'
import { messages } from '@/messages'
import { cn } from '@/shared/lib/utils'
import { Button } from '@/shared/ui/button'
import { Hint } from '@/shared/ui/hint'
import { useEditorStore } from './editor-store'
import { useAutoLayout } from './use-auto-layout'

/** A cluster of related actions: icons side by side, a hairline between clusters. */
const GROUP = 'flex items-center gap-0.5'
const DIVIDER = 'bg-border h-5 w-px'

export type DiagramToolbarProps = {
  activeDiagram: DiagramInfo | undefined
  onImported: (result: ImportResult) => void
  /** Set when the document belongs to a project on the server; the playground has no snapshots to offer. */
  projectId?: string
  /** Project name, for the exported project file. */
  projectName?: string
}

export function DiagramToolbar({ activeDiagram, onImported, projectId, projectName }: DiagramToolbarProps) {
  const activeDiagramId = activeDiagram?.id
  const { undo, role } = useCollab()
  const { canUndo, canRedo } = useUndoState(undo)
  // A viewer must not write even locally: the server drops the update and only acknowledges what it applied, so a
  // rejected change would leave this tab reporting unsynced work forever (KI-033).
  const canEdit = role !== 'viewer'
  const openShortcuts = useEditorStore((state) => state.setShortcutsOpen)
  const aiPanelOpen = useEditorStore((state) => state.aiPanelOpen)
  const setAiPanelOpen = useEditorStore((state) => state.setAiPanelOpen)
  const layout = useAutoLayout(activeDiagramId)

  return (
    <div className="flex flex-wrap items-center gap-1.5" role="toolbar">
      <div className={GROUP}>
        <ImportButton onImported={onImported} />
        <Hint label={messages.diagram.autoLayoutHint}>
          <Button
            variant="ghost"
            size="icon-sm"
            aria-label={messages.diagram.autoLayout}
            disabled={layout.busy || !canEdit || !activeDiagramId}
            onClick={() => void layout.run()}
          >
            {layout.busy ? <Loader2 className="animate-spin" /> : <LayoutGrid />}
          </Button>
        </Hint>
      </div>
      <span className={DIVIDER} aria-hidden />
      <div className={GROUP}>
        <Hint label={messages.diagram.undoHint}>
          <Button
            variant="ghost"
            size="icon-sm"
            aria-label={messages.diagram.undo}
            disabled={!canEdit || !canUndo}
            onClick={() => undo.undo()}
          >
            <Undo2 />
          </Button>
        </Hint>
        <Hint label={messages.diagram.redoHint}>
          <Button
            variant="ghost"
            size="icon-sm"
            aria-label={messages.diagram.redo}
            disabled={!canEdit || !canRedo}
            onClick={() => undo.redo()}
          >
            <Redo2 />
          </Button>
        </Hint>
        {/* Reading the keyboard map changes nothing, so it stays open to a viewer. */}
        <Hint label={`${messages.shortcuts.open} (?)`}>
          <Button
            variant="ghost"
            size="icon-sm"
            aria-label={messages.shortcuts.open}
            data-testid="open-shortcuts"
            onClick={() => openShortcuts(true)}
          >
            <Keyboard />
          </Button>
        </Hint>
      </div>
      <span className={DIVIDER} aria-hidden />
      <div className={GROUP}>
        {projectId && <SnapshotsDialog projectId={projectId} />}
        <ExportMenu diagram={activeDiagram} projectName={projectName} projectId={projectId} />
      </div>
      <Button
        size="sm"
        aria-pressed={aiPanelOpen}
        title={messages.ai.openHint}
        data-testid="ai-panel-toggle"
        className={cn(
          'bg-primary text-primary-foreground ml-1 shadow-xs hover:opacity-90',
          aiPanelOpen && 'ring-ring ring-2 ring-offset-1 ring-offset-card',
        )}
        onClick={() => setAiPanelOpen(!aiPanelOpen)}
      >
        <Sparkles /> {messages.ai.open}
      </Button>
    </div>
  )
}
