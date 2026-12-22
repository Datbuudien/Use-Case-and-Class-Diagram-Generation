import { messages } from '@/messages'
import { useDiagramContext } from '../canvas/diagram-context'
import { useEditorStore } from '../editor-store'
import { SidebarSection } from '../sidebar/SidebarSection'
import { PALETTE_ITEMS } from './palette-items'
import { RelationPicker } from './RelationPicker'
import { ElementGlyph } from './UmlGlyph'
import { usePalette } from './use-palette'

/** New elements (drag onto the canvas, or click to add in the middle of the view) and the relation tool. */
export function Palette() {
  const { snapshot, canEdit } = useDiagramContext()
  const tool = useEditorStore((state) => state.tool)
  const { addInView, startDrag, changeTool } = usePalette()
  const kinds = PALETTE_ITEMS[snapshot.type]

  return (
    <aside aria-label={messages.palette.title} className="shrink-0">
      <SidebarSection title={messages.palette.title} storageKey="uml-sidebar-elements">
        <div className={kinds.length > 2 ? 'grid grid-cols-3 gap-1.5' : 'grid grid-cols-2 gap-1.5'}>
          {kinds.map((kind) => (
            <button
              key={kind}
              type="button"
              draggable={canEdit}
              disabled={!canEdit}
              title={canEdit ? messages.palette.hint : messages.palette.viewerHint}
              data-testid={`palette-${kind}`}
              onDragStart={(event) => startDrag(event, kind)}
              onClick={() => addInView(kind)}
              className="bg-card hover:border-primary/50 hover:bg-accent hover:text-accent-foreground focus-visible:ring-ring flex h-15 cursor-grab flex-col items-center justify-center gap-1 rounded-md border text-xs font-medium transition-colors duration-150 outline-none focus-visible:ring-2 active:cursor-grabbing disabled:pointer-events-none disabled:opacity-50"
            >
              <ElementGlyph kind={kind} className="size-6" />
              {messages.palette.items[kind]}
            </button>
          ))}
        </div>
      </SidebarSection>
      <SidebarSection title={messages.palette.toolTitle} storageKey="uml-sidebar-relations">
        <RelationPicker diagram={snapshot.type} value={tool} onChange={changeTool} disabled={!canEdit} />
      </SidebarSection>
    </aside>
  )
}
