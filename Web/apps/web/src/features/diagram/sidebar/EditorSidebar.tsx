import { PanelLeftClose, PanelLeftOpen } from 'lucide-react'
import { messages } from '@/messages'
import { Button } from '@/shared/ui/button'
import { Hint } from '@/shared/ui/hint'
import { IconButton } from '@/shared/ui/icon-button'
import { useDiagramContext } from '../canvas/diagram-context'
import { useEditorStore } from '../editor-store'
import { Palette } from '../palette/Palette'
import { PALETTE_ITEMS } from '../palette/palette-items'
import { relationToolName } from '../palette/relation-tool'
import { DiagramGlyph, ElementGlyph, RelationGlyph } from '../palette/UmlGlyph'
import { usePalette } from '../palette/use-palette'
import { StructureList } from './StructureList'

/**
 * Left of the canvas: what can be drawn on this kind of diagram and what is already there. Folded it becomes a rail
 * that still adds elements. On a narrow window it opens over the canvas, and the rail keeps its place underneath so
 * the canvas does not change size.
 */
export function EditorSidebar() {
  const { snapshot } = useDiagramContext()
  const open = useEditorStore((state) => state.sidebarOpen)
  const setOpen = useEditorStore((state) => state.setSidebarOpen)

  if (!open) return <EditorRail />
  return (
    <div className="relative z-20 col-start-1 row-span-3 row-start-1 flex min-h-0 max-xl:w-11">
      <div
        role="group"
        aria-label={messages.editor.sidebar}
        data-testid="editor-sidebar"
        className="bg-surface flex w-56 shrink-0 flex-col border-r max-xl:absolute max-xl:inset-y-0 max-xl:left-0 max-xl:shadow-lg"
      >
        <div className="flex h-10 shrink-0 items-center gap-2 border-b pr-1.5 pl-4">
          <DiagramGlyph type={snapshot.type} className="text-primary" />
          <h2 className="min-w-0 flex-1 truncate text-xs font-semibold">{messages.diagram.kinds[snapshot.type]}</h2>
          <IconButton
            size="icon-sm"
            label={messages.editor.sidebarCollapse}
            data-testid="sidebar-collapse"
            onClick={() => setOpen(false)}
          >
            <PanelLeftClose />
          </IconButton>
        </div>
        <div className="min-h-0 flex-1 overflow-y-auto">
          <Palette />
          <StructureList />
        </div>
      </div>
    </div>
  )
}

function EditorRail() {
  const { snapshot, canEdit } = useDiagramContext()
  const tool = useEditorStore((state) => state.tool)
  const setOpen = useEditorStore((state) => state.setSidebarOpen)
  const { addInView, startDrag } = usePalette()
  return (
    <div
      role="group"
      aria-label={messages.editor.sidebar}
      className="bg-surface col-start-1 row-span-3 row-start-1 flex w-11 flex-col items-center gap-1 border-r py-1.5"
    >
      <IconButton
        size="icon-sm"
        label={messages.editor.sidebarExpand}
        hintSide="right"
        data-testid="sidebar-expand"
        onClick={() => setOpen(true)}
      >
        <PanelLeftOpen />
      </IconButton>
      <span aria-hidden className="bg-border my-1 h-px w-6" />
      <aside aria-label={messages.palette.title} className="flex flex-col items-center gap-1">
        {PALETTE_ITEMS[snapshot.type].map((kind) => (
          <IconButton
            key={kind}
            label={messages.palette.items[kind]}
            hint={`${messages.palette.items[kind]} — ${messages.palette.hint}`}
            hintSide="right"
            draggable={canEdit}
            disabled={!canEdit}
            data-testid={`palette-${kind}`}
            className="cursor-grab active:cursor-grabbing"
            onDragStart={(event) => startDrag(event, kind)}
            onClick={() => addInView(kind)}
          >
            <ElementGlyph kind={kind} className="size-5" />
          </IconButton>
        ))}
      </aside>
      <span aria-hidden className="bg-border my-1 h-px w-6" />
      <Hint label={messages.palette.toolCurrent(relationToolName(tool))} side="right">
        <Button
          type="button"
          variant="ghost"
          size="icon"
          aria-label={messages.palette.toolCurrent(relationToolName(tool))}
          className={tool === 'auto' ? undefined : 'bg-accent text-accent-foreground'}
          onClick={() => setOpen(true)}
        >
          <RelationGlyph diagram={snapshot.type} type={tool} className="w-6" />
        </Button>
      </Hint>
    </div>
  )
}
