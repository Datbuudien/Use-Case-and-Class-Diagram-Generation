import type { DiagramInfo } from '@uml/diagram-core'
import { useReactFlow } from '@xyflow/react'
import { Keyboard, LayoutGrid, Redo2, Sparkles, Undo2 } from 'lucide-react'
import { useState } from 'react'
import { toast } from 'sonner'
import { useCollab, useUndoState } from '@/features/collab'
import { ExportMenu, ImportButton, type ImportResult } from '@/features/export'
import { SnapshotsDialog } from '@/features/snapshots'
import { messages } from '@/messages/vi'
import { Button } from '@/shared/ui/button'
import { autoLayout, type MeasuredSizes } from './auto-layout'
import type { UmlFlowNode } from './canvas/flow-types'
import { useEditorStore } from './editor-store'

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
      <ImportButton onImported={onImported} />
      <Button
        variant="outline"
        size="sm"
        disabled={busy || !canEdit || !activeDiagramId}
        onClick={() => void handleAutoLayout()}
      >
        <LayoutGrid /> {messages.diagram.autoLayout}
      </Button>
      <Button variant="ghost" size="sm" disabled={!canEdit || !canUndo} onClick={() => undo.undo()}>
        <Undo2 /> {messages.diagram.undo}
      </Button>
      <Button variant="ghost" size="sm" disabled={!canEdit || !canRedo} onClick={() => undo.redo()}>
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
      {projectId && <SnapshotsDialog projectId={projectId} />}
      <ExportMenu diagram={activeDiagram} projectName={projectName} projectId={projectId} />
      <Button
        variant={aiPanelOpen ? 'secondary' : 'outline'}
        size="sm"
        aria-pressed={aiPanelOpen}
        title={messages.ai.openHint}
        data-testid="ai-panel-toggle"
        onClick={() => setAiPanelOpen(!aiPanelOpen)}
      >
        <Sparkles /> {messages.ai.open}
      </Button>
    </div>
  )
}
