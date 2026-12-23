import { useReactFlow, useStore, type ReactFlowState } from '@xyflow/react'
import { Map as MapIcon, Maximize, Minus, Plus, SquareDashedMousePointer, Trash2 } from 'lucide-react'
import { messages } from '@/messages'
import { Button } from '@/shared/ui/button'
import { Hint } from '@/shared/ui/hint'
import { IconButton } from '@/shared/ui/icon-button'
import { useEditorStore } from '../editor-store'
import { deletableKeys, deleteSelection } from '../element-actions'
import { useDiagramContext } from './diagram-context'
import { FIT_VIEW } from './fit-view'

const ZOOM_MS = 150

const zoomPercent = (state: ReactFlowState) => Math.round(state.transform[2] * 100)
const atMinimum = (state: ReactFlowState) => state.transform[2] <= state.minZoom
const atMaximum = (state: ReactFlowState) => state.transform[2] >= state.maxZoom

/**
 * The status bar under the canvas: how much is drawn, and how it is looked at. Zooming re-renders this bar only, never
 * the canvas around it. The number of problems is drawn into the left of the same row by the problems panel.
 */
export function CanvasControls() {
  const { doc, diagramId, snapshot, canEdit } = useDiagramContext()
  const { zoomIn, zoomOut, zoomTo, fitView } = useReactFlow()
  const percent = useStore(zoomPercent)
  const smallest = useStore(atMinimum)
  const largest = useStore(atMaximum)
  const selection = useEditorStore((state) => state.selection)
  const selectMode = useEditorStore((state) => state.selectMode)
  const setSelectMode = useEditorStore((state) => state.setSelectMode)
  const minimapOpen = useEditorStore((state) => state.minimapOpen)
  const setMinimapOpen = useEditorStore((state) => state.setMinimapOpen)
  const deletable = deletableKeys(snapshot, selection)
  const elements = snapshot.nodes.filter((node) => node.nodeType !== 'system').length

  return (
    <div className="bg-surface col-span-full col-start-1 row-start-4 flex h-9 items-center justify-end gap-1.5 border-t pr-2">
      <p className="text-muted-foreground mr-1.5 text-xs tabular-nums max-md:hidden">
        {messages.editor.counts(elements, snapshot.edges.length)}
      </p>
      {canEdit && deletable.length > 0 && (
        <IconButton
          size="icon-sm"
          label={messages.canvas.deleteSelected(deletable.length)}
          hintSide="top"
          data-testid="delete-selected"
          className="text-destructive hover:bg-destructive/10 hover:text-destructive"
          onClick={() => deleteSelection(doc, diagramId, deletable)}
        >
          <Trash2 />
        </IconButton>
      )}
      <div className="flex items-center gap-0.5 rounded-lg border bg-background/60 px-0.5" data-testid="canvas-tools">
        <IconButton
          size="icon-sm"
          label={messages.canvas.selectMode}
          hint={selectMode ? messages.canvas.selectModeOn : messages.canvas.selectModeOff}
          hintSide="top"
          aria-pressed={selectMode}
          data-testid="toggle-select-mode"
          onClick={() => setSelectMode(!selectMode)}
        >
          <SquareDashedMousePointer />
        </IconButton>
        <IconButton
          size="icon-sm"
          label={messages.editor.fit}
          hintSide="top"
          className="react-flow__controls-fitview"
          onClick={() => void fitView(FIT_VIEW)}
        >
          <Maximize />
        </IconButton>
        <IconButton
          size="icon-sm"
          label={messages.canvas.minimap}
          hint={minimapOpen ? messages.canvas.minimapHide : messages.canvas.minimapShow}
          hintSide="top"
          aria-pressed={minimapOpen}
          data-testid="toggle-minimap"
          onClick={() => setMinimapOpen(!minimapOpen)}
        >
          <MapIcon />
        </IconButton>
      </div>
      <div className="flex items-center border-l pl-1.5">
        <IconButton
          size="icon-sm"
          label={messages.editor.zoomOut}
          hintSide="top"
          disabled={smallest}
          onClick={() => void zoomOut({ duration: ZOOM_MS })}
        >
          <Minus />
        </IconButton>
        <Hint label={messages.editor.zoomReset} side="top">
          <Button
            type="button"
            variant="ghost"
            size="sm"
            className="w-12 px-0 text-xs tabular-nums"
            data-testid="zoom-level"
            onClick={() => void zoomTo(1, { duration: ZOOM_MS })}
          >
            {messages.editor.zoomLevel(percent)}
          </Button>
        </Hint>
        <IconButton
          size="icon-sm"
          label={messages.editor.zoomIn}
          hintSide="top"
          disabled={largest}
          onClick={() => void zoomIn({ duration: ZOOM_MS })}
        >
          <Plus />
        </IconButton>
      </div>
    </div>
  )
}
