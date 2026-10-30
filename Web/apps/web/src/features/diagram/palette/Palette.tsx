import { useReactFlow, useStoreApi } from '@xyflow/react'
import { Circle, ListOrdered, PersonStanding, Square, SquareDashed, type LucideIcon } from 'lucide-react'
import { useCollab } from '@/features/collab'
import { messages } from '@/messages'
import { Label } from '@/shared/ui/label'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/shared/ui/select'
import { runAction } from '../actions'
import { useDiagramContext } from '../canvas/diagram-context'
import { useEditorStore, type RelationTool } from '../editor-store'
import {
  addPaletteNode,
  freeSpot,
  PALETTE_ITEMS,
  PALETTE_MIME,
  RELATION_TOOLS,
  type PaletteKind,
} from './palette-items'

const ICONS: Record<PaletteKind, LucideIcon> = {
  actor: PersonStanding,
  usecase: Circle,
  class: Square,
  interface: SquareDashed,
  enum: ListOrdered,
}

/** New elements (drag onto the canvas or click to add in the middle of the view) and the relation tool. */
export function Palette() {
  const { doc, diagramId, snapshot, canEdit } = useDiagramContext()
  const { undo } = useCollab()
  const { screenToFlowPosition, getNodes } = useReactFlow()
  const flowStore = useStoreApi()
  const tool = useEditorStore((state) => state.tool)
  const setTool = useEditorStore((state) => state.setTool)

  const addInView = (kind: PaletteKind) => {
    const pane = flowStore.getState().domNode?.getBoundingClientRect()
    if (!pane) return
    const center = screenToFlowPosition({ x: pane.left + pane.width / 2, y: pane.top + pane.height / 2 })
    const boxes = getNodes()
      .filter((node) => node.type !== 'system')
      .map((node) => ({ ...node.position, w: node.measured?.width ?? 0, h: node.measured?.height ?? 0 }))
    runAction(() => addPaletteNode(doc, diagramId, kind, freeSpot(center, boxes)))
  }

  const changeTool = (value: string) => {
    // A new tool starts a new undo step.
    undo.stopCapturing()
    setTool(value as RelationTool)
  }

  return (
    <aside aria-label={messages.palette.title} className="flex shrink-0 flex-col gap-4 p-3">
      <div className="flex flex-col gap-2">
        <h2 className="text-muted-foreground text-[11px] font-semibold tracking-wider uppercase">
          {messages.palette.title}
        </h2>
        <p className="text-[11px] text-muted-foreground">{messages.palette.hint}</p>
        <div className="grid grid-cols-2 gap-1.5">
          {PALETTE_ITEMS[snapshot.type].map((kind) => {
            const Icon = ICONS[kind]
            return (
              <button
                key={kind}
                type="button"
                draggable={canEdit}
                disabled={!canEdit}
                data-testid={`palette-${kind}`}
                onDragStart={(event) => {
                  event.dataTransfer.setData(PALETTE_MIME, kind)
                  event.dataTransfer.effectAllowed = 'copy'
                }}
                onClick={() => addInView(kind)}
                className="group/item bg-background hover:border-brand-300 hover:bg-accent/50 dark:hover:border-brand-700 flex cursor-grab items-center gap-2.5 rounded-lg border px-2 py-1.5 text-left text-xs font-medium shadow-xs transition-all duration-150 hover:-translate-y-px hover:shadow-sm active:cursor-grabbing disabled:cursor-not-allowed disabled:opacity-50 disabled:hover:translate-y-0"
              >
                <span className="bg-accent text-accent-foreground grid size-7 place-items-center rounded-md transition-colors group-hover/item:bg-brand-500 group-hover/item:text-white">
                  <Icon className="size-4" aria-hidden="true" />
                </span>
                {messages.palette.items[kind]}
              </button>
            )
          })}
        </div>
      </div>
      <div className="flex flex-col gap-2">
        <Label
          htmlFor="relation-tool"
          className="text-muted-foreground text-[11px] font-semibold tracking-wider uppercase"
        >
          {messages.palette.toolTitle}
        </Label>
        <Select value={tool} onValueChange={changeTool} disabled={!canEdit}>
          <SelectTrigger id="relation-tool" size="sm" className="bg-background w-full text-xs">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="auto">{messages.palette.toolAuto}</SelectItem>
            {RELATION_TOOLS[snapshot.type].map((type) => (
              <SelectItem key={type} value={type}>
                {messages.relation[type]}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
        <p className="text-[11px] text-muted-foreground">{messages.palette.connectHint}</p>
      </div>
    </aside>
  )
}
