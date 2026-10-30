import { useReactFlow } from '@xyflow/react'
import { useState } from 'react'
import { toast } from 'sonner'
import { useCollab } from '@/features/collab'
import { messages } from '@/messages/vi'
import { autoLayout, type MeasuredSizes } from './auto-layout'
import type { UmlFlowNode } from './canvas/flow-types'
import { useRevealStore } from './reveal/reveal-store'

/**
 * Auto layout of one diagram with the sizes measured on screen. When a generated diagram is still piled up on the
 * canvas, the new layout is written first and the pile then spreads out onto it.
 */
export function useAutoLayout(diagramId: string | undefined) {
  const { doc } = useCollab()
  const { getNodes } = useReactFlow<UmlFlowNode>()
  const arrange = useRevealStore((state) => state.arrange)
  const [busy, setBusy] = useState(false)

  const run = async () => {
    if (!diagramId) return
    const measured: MeasuredSizes = new Map(
      getNodes().flatMap((node) =>
        node.measured?.width && node.measured.height
          ? [[node.id, { w: node.measured.width, h: node.measured.height }] as const]
          : [],
      ),
    )
    setBusy(true)
    try {
      await autoLayout(doc, diagramId, measured)
    } catch (error) {
      toast.error(messages.diagram.layoutFailed)
      console.error(error)
    } finally {
      setBusy(false)
      // Spread a pile out even when the layout failed: the elements still have the places the AI gave them.
      arrange(diagramId)
    }
  }

  return { run, busy }
}
