import { DiagramError, relationTypesBetween, reverseEdge, unpinEdge, type RelationType } from '@uml/diagram-core'
import { messages } from '@/messages'
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuRadioGroup,
  DropdownMenuRadioItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from '@/shared/ui/dropdown-menu'
import { runAction } from '../actions'
import { useDiagramContext } from '../canvas/diagram-context'
import { useEditorStore } from '../editor-store'
import { changeEdgeType, deleteSelection } from '../element-actions'

export type EdgeMenuState = { edgeKey: string; x: number; y: number }

export type EdgeContextMenuProps = { state: EdgeMenuState | null; onClose: () => void }

function legalTypes(...args: Parameters<typeof relationTypesBetween>): RelationType[] {
  try {
    return relationTypesBetween(...args)
  } catch (error) {
    if (error instanceof DiagramError) return []
    throw error
  }
}

/** Right-click menu of a relation: change its type (legal types only), reverse it, unpin its ends, delete it. */
export function EdgeContextMenu({ state, onClose }: EdgeContextMenuProps) {
  const { doc, diagramId, snapshot } = useDiagramContext()
  const requestCondition = useEditorStore((store) => store.requestCondition)
  const edge = state ? snapshot.edges.find((candidate) => candidate.key === state.edgeKey) : undefined
  if (!state || !edge) return null
  const types = legalTypes(doc, diagramId, edge.from, edge.to)
  const pinned = snapshot.anchors[edge.key] !== undefined

  return (
    <DropdownMenu open onOpenChange={(open) => !open && onClose()}>
      <DropdownMenuTrigger asChild>
        <span aria-hidden="true" className="fixed size-0" style={{ left: state.x, top: state.y }} />
      </DropdownMenuTrigger>
      <DropdownMenuContent align="start" className="export-exclude min-w-52" data-testid="edge-context-menu">
        <DropdownMenuLabel>{messages.edgeMenu.changeType}</DropdownMenuLabel>
        <DropdownMenuRadioGroup
          value={edge.type}
          onValueChange={(value) => changeEdgeType(doc, diagramId, edge, value as RelationType, requestCondition)}
        >
          {types.map((type) => (
            <DropdownMenuRadioItem key={type} value={type}>
              {messages.relation[type]}
            </DropdownMenuRadioItem>
          ))}
        </DropdownMenuRadioGroup>
        <DropdownMenuSeparator />
        <DropdownMenuItem onSelect={() => runAction(() => reverseEdge(doc, diagramId, edge.key))}>
          {messages.edgeMenu.reverse}
        </DropdownMenuItem>
        <DropdownMenuItem
          disabled={!pinned}
          data-testid="edge-unpin"
          onSelect={() => runAction(() => unpinEdge(doc, diagramId, edge.key))}
        >
          {messages.edgeMenu.unpin}
        </DropdownMenuItem>
        <DropdownMenuItem variant="destructive" onSelect={() => deleteSelection(doc, diagramId, [edge.key])}>
          {messages.edgeMenu.delete}
        </DropdownMenuItem>
      </DropdownMenuContent>
    </DropdownMenu>
  )
}
