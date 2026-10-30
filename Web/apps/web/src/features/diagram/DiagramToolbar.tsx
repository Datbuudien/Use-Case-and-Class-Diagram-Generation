import type { DiagramInfo } from '@uml/diagram-core'
import { useReactFlow } from '@xyflow/react'
import { Keyboard, LayoutGrid, Loader2, Redo2, Sparkles, Undo2 } from 'lucide-react'
import { useState } from 'react'
import { toast } from 'sonner'
import { useCollab, useUndoState } from '@/features/collab'
import { ExportMenu, ImportButton, type ImportResult } from '@/features/export'
import { SnapshotsDialog } from '@/features/snapshots'
import { messages } from '@/messages/vi'
import { cn } from '@/shared/lib/utils'
import { Button } from '@/shared/ui/button'
import { autoLayout, type MeasuredSizes } from './auto-layout'
import type { UmlFlowNode } from './canvas/flow-types'
import { useEditorStore } from './editor-store'

/** A cluster of related actions, set off from its neighbours like a segmented control. */
const GROUP = 'bg-muted/60 flex items-center gap-0.5 rounded-lg border p-0.5'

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
  const { doc, undo, role } = useCollab()
  const { canUndo, canRedo } = useUndoState(undo)
  // A viewer must not write even locally: the server drops the update and only acknowledges what it applied, so a
  // rejected change would leave this tab reporting unsynced work forever (KI-033).
  const canEdit = role !== 'viewer'
  const { getNodes } = useReactFlow<UmlFlowNode>()
  const openShortcuts = useEditorStore((state) => state.setShortcutsOpen)
  const aiPanelOpen = useEditorStore((state) => state.aiPanelOpen)
  const setAiPanelOpen = useEditorStore((state) => state.setAiPanelOpen)
  const [busy, setBusy] = useState(false)

  const handleAutoLayout = async () => {
    if (!activeDiagramId) return
    const measured: MeasuredSizes = new Map(
      getNodes().flatMap((node) =>
        node.measured?.width && node.measured.height
          ? [[node.id, { w: node.measured.width, h: node.measured.height }] as const]
          : [],
      ),
    )
    setBusy(true)
    try {
      await autoLayout(doc, activeDiagramId, measured)
    } catch (error) {
      toast.error(messages.diagram.layoutFailed)
      console.error(error)
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="flex flex-wrap items-center gap-2" role="toolbar">
      <div className={GROUP}>
        <ImportButton onImported={onImported} />
        <Button
          variant="ghost"
          size="sm"
          disabled={busy || !canEdit || !activeDiagramId}
          title={messages.diagram.autoLayoutHint}
          onClick={() => void handleAutoLayout()}
        >
          {busy ? <Loader2 className="animate-spin" /> : <LayoutGrid />} {messages.diagram.autoLayout}
        </Button>
      </div>
      <div className={GROUP}>
        <Button
          variant="ghost"
          size="sm"
          disabled={!canEdit || !canUndo}
          title={messages.diagram.undoHint}
          onClick={() => undo.undo()}
        >
          <Undo2 /> {messages.diagram.undo}
        </Button>
        <Button
          variant="ghost"
          size="sm"
          disabled={!canEdit || !canRedo}
          title={messages.diagram.redoHint}
          onClick={() => undo.redo()}
        >
          <Redo2 /> {messages.diagram.redo}
        </Button>
        {/* Reading the keyboard map changes nothing, so it stays open to a viewer. */}
        <Button
          variant="ghost"
          size="icon-sm"
          aria-label={messages.shortcuts.open}
          title={messages.shortcuts.open}
          data-testid="open-shortcuts"
          onClick={() => openShortcuts(true)}
        >
          <Keyboard />
        </Button>
      </div>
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
          'from-brand-500 to-brand-700 bg-gradient-to-r text-white shadow-sm hover:opacity-90',
          aiPanelOpen && 'ring-brand-300 ring-2 ring-offset-1 ring-offset-card',
        )}
        onClick={() => setAiPanelOpen(!aiPanelOpen)}
      >
        <Sparkles /> {messages.ai.open}
      </Button>
    </div>
  )
}
