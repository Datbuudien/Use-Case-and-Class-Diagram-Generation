import { useReactFlow, useStoreApi } from '@xyflow/react'
import type { DragEvent } from 'react'
import { useCollab } from '@/features/collab'
import { runAction } from '../actions'
import { useDiagramContext } from '../canvas/diagram-context'
import { useEditorStore, type RelationTool } from '../editor-store'
import { addPaletteNode, freeSpot, PALETTE_MIME, type PaletteKind } from './palette-items'

/** What the palette does, whichever way it is drawn: the full sidebar or the narrow rail. */
export function usePalette() {
  const { doc, diagramId } = useDiagramContext()
  const { undo } = useCollab()
  const { screenToFlowPosition, getNodes } = useReactFlow()
  const flowStore = useStoreApi()
  const setTool = useEditorStore((state) => state.setTool)
  const leaveSidebar = useEditorStore((state) => state.leaveSidebar)

  /** A click adds the element in the middle of the view, beside whatever is already there. */
  const addInView = (kind: PaletteKind) => {
    const pane = flowStore.getState().domNode?.getBoundingClientRect()
    if (!pane) return
    const center = screenToFlowPosition({ x: pane.left + pane.width / 2, y: pane.top + pane.height / 2 })
    const boxes = getNodes()
      .filter((node) => node.type !== 'system')
      .map((node) => ({ ...node.position, w: node.measured?.width ?? 0, h: node.measured?.height ?? 0 }))
    runAction(() => addPaletteNode(doc, diagramId, kind, freeSpot(center, boxes)))
    leaveSidebar()
  }

  const startDrag = (event: DragEvent, kind: PaletteKind) => {
    event.dataTransfer.setData(PALETTE_MIME, kind)
    event.dataTransfer.effectAllowed = 'copy'
  }

  const changeTool = (tool: RelationTool) => {
    // A new tool starts a new undo step.
    undo.stopCapturing()
    setTool(tool)
  }

  return { addInView, startDrag, changeTool }
}
