import type { DiagramInfo } from '@uml/diagram-core'
import { useReactFlow } from '@xyflow/react'
import { FolderOpen, LayoutGrid, Redo2, Undo2 } from 'lucide-react'
import { useRef, useState, type ChangeEvent } from 'react'
import { toast } from 'sonner'
import { useCollab, useUndoState } from '@/features/collab'
import { ExportMenu } from '@/features/export'
import { SnapshotsDialog } from '@/features/snapshots'
import { messages } from '@/messages/vi'
import { Button } from '@/shared/ui/button'
import { autoLayout, type MeasuredSizes } from './auto-layout'
import type { UmlFlowNode } from './canvas/flow-types'
import { openSample, SampleFileError, type OpenedSample } from './open-sample'

export type DiagramToolbarProps = {
  activeDiagram: DiagramInfo | undefined
  onSampleOpened: (opened: OpenedSample) => void
  /** Set when the document belongs to a project on the server; the playground has no snapshots to offer. */
  projectId?: string
}

export function DiagramToolbar({ activeDiagram, onSampleOpened, projectId }: DiagramToolbarProps) {
  const activeDiagramId = activeDiagram?.id
  const { doc, undo, role } = useCollab()
  const { canUndo, canRedo } = useUndoState(undo)
  // A viewer must not write even locally: the server drops the update and only acknowledges what it applied, so a
  // rejected change would leave this tab reporting unsynced work forever (KI-033).
  const canEdit = role !== 'viewer'
  const { getNodes } = useReactFlow<UmlFlowNode>()
  const fileInput = useRef<HTMLInputElement>(null)
  const [busy, setBusy] = useState(false)

  const handleFile = async (event: ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0]
    event.target.value = ''
    if (!file) return
    setBusy(true)
    try {
      onSampleOpened(await openSample(doc, await file.text()))
      toast.success(messages.diagram.sampleOpened(file.name))
    } catch (error) {
      toast.error(error instanceof SampleFileError ? error.message : messages.app.unexpectedError)
      if (!(error instanceof SampleFileError)) console.error(error)
    } finally {
      setBusy(false)
    }
  }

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
      <input
        ref={fileInput}
        type="file"
        accept=".json,application/json"
        className="hidden"
        data-testid="open-sample-input"
        onChange={(event) => void handleFile(event)}
      />
      <Button
        variant="outline"
        size="sm"
        disabled={busy || !canEdit}
        title={canEdit ? messages.diagram.openSampleHint : messages.collab.viewerHint}
        onClick={() => fileInput.current?.click()}
      >
        <FolderOpen /> {messages.diagram.openSample}
      </Button>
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
      {projectId && <SnapshotsDialog projectId={projectId} />}
      <ExportMenu diagram={activeDiagram} />
    </div>
  )
}
