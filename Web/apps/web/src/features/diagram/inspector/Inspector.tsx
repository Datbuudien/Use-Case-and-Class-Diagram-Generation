import { ChevronRight, Trash2 } from 'lucide-react'
import { messages } from '@/messages'
import { Button } from '@/shared/ui/button'
import { useDiagramContext } from '../canvas/diagram-context'
import { useEditorStore } from '../editor-store'
import { deleteSelection } from '../element-actions'
import { ConstraintList } from './ConstraintList'
import { ActorForm, ClassifierForm, SystemForm, UseCaseForm } from './NodeForms'
import { RelationForm } from './RelationForm'
import { Suggestions } from './Suggestions'

function SelectedElement() {
  const { doc, diagramId, snapshot, canEdit } = useDiagramContext()
  const selection = useEditorStore((state) => state.selection)
  const nodes = snapshot.nodes.filter((node) => selection.nodes.includes(node.key))
  const edges = snapshot.edges.filter((edge) => selection.edges.includes(edge.key))
  const count = nodes.length + edges.length

  if (count === 0) {
    return (
      <details data-testid="diagram-constraints" className="group">
        <summary className="hover:text-foreground text-muted-foreground flex cursor-pointer list-none items-center gap-1 text-xs font-semibold select-none [&::-webkit-details-marker]:hidden">
          <ChevronRight aria-hidden className="size-3.5 transition-transform group-open:rotate-90" />
          {messages.inspector.diagramConstraints(snapshot.constraints.length)}
        </summary>
        <ConstraintList untitled />
      </details>
    )
  }
  if (count > 1) {
    const keys = [
      ...nodes.filter((node) => node.nodeType !== 'system').map((node) => node.key),
      ...edges.map((e) => e.key),
    ]
    return (
      <div className="flex flex-col gap-2">
        <p className="text-xs">{messages.inspector.manySelected(count)}</p>
        <Button
          type="button"
          size="sm"
          variant="destructive"
          disabled={!canEdit || keys.length === 0}
          onClick={() => deleteSelection(doc, diagramId, keys)}
        >
          <Trash2 /> {messages.inspector.deleteSelection}
        </Button>
      </div>
    )
  }

  const edge = edges[0]
  if (edge) {
    return (
      <div key={edge.key} className="flex flex-col gap-3">
        <RelationForm edge={edge} />
        <ConstraintList target={edge.key} />
      </div>
    )
  }
  const node = nodes[0]
  if (!node) return null
  return (
    <div key={node.key} className="flex flex-col gap-3">
      {node.nodeType === 'actor' && <ActorForm node={node} />}
      {node.nodeType === 'usecase' && <UseCaseForm node={node} />}
      {node.nodeType === 'system' && <SystemForm node={node} />}
      {node.nodeType === 'classifier' && <ClassifierForm node={node} />}
      {node.nodeType !== 'system' && <ConstraintList target={node.key} />}
      {node.nodeType !== 'system' && (
        <Button
          type="button"
          size="sm"
          variant="outline"
          className="text-destructive"
          disabled={!canEdit}
          onClick={() => deleteSelection(doc, diagramId, [node.key])}
        >
          <Trash2 /> {messages.inspector.deleteElement}
        </Button>
      )}
    </div>
  )
}

/** Right panel: forms of the selected element, using the IR schema field names. */
export function Inspector() {
  const { snapshot, canEdit } = useDiagramContext()
  return (
    <aside
      aria-label={messages.inspector.title}
      data-testid="inspector"
      className="flex shrink-0 flex-col gap-3 border-t p-3"
    >
      <h2 className="text-muted-foreground text-[11px] font-semibold tracking-wider uppercase">
        {messages.inspector.title}
      </h2>
      <Suggestions snapshot={snapshot} />
      <fieldset disabled={!canEdit} className="flex min-w-0 flex-col gap-3">
        <SelectedElement />
      </fieldset>
    </aside>
  )
}
