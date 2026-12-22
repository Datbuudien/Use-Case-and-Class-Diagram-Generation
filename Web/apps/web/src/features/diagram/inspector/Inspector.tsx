import type { EdgeSnapshot, NodeSnapshot } from '@uml/diagram-core'
import { ChevronRight, MousePointerClick, Trash2, X } from 'lucide-react'
import type { ReactNode } from 'react'
import { messages } from '@/messages'
import { Button } from '@/shared/ui/button'
import { IconButton } from '@/shared/ui/icon-button'
import { useDiagramContext } from '../canvas/diagram-context'
import { useEditorStore } from '../editor-store'
import { deletableKeys, deleteSelection } from '../element-actions'
import { DiagramGlyph, ElementGlyph, RelationGlyph } from '../palette/UmlGlyph'
import { kindOf } from '../sidebar/structure'
import { ConstraintList } from './ConstraintList'
import { ActorForm, ClassifierForm, SystemForm, UseCaseForm } from './NodeForms'
import { RelationForm } from './RelationForm'
import { Suggestions } from './Suggestions'

/** What is open in the panel: its symbol, its kind and its name. */
function Subject({ glyph, kind, name }: { glyph: ReactNode; kind: string; name: string }) {
  return (
    <div className="flex items-center gap-2.5">
      <span
        aria-hidden
        className="bg-secondary text-foreground/80 grid h-8 min-w-8 place-items-center rounded-md px-1.5"
      >
        {glyph}
      </span>
      <div className="min-w-0">
        <p className="text-muted-foreground text-[11px] leading-tight">{kind}</p>
        <p className="truncate text-sm font-semibold" title={name}>
          {name}
        </p>
      </div>
    </div>
  )
}

/** Nothing selected: how to select something, and what there is to say about the diagram as a whole. */
function DiagramOverview() {
  const { snapshot, canEdit } = useDiagramContext()
  const elements = snapshot.nodes.filter((node) => node.nodeType !== 'system').length
  return (
    <>
      <div className="flex flex-col items-center gap-2 rounded-lg border border-dashed px-3 py-5 text-center">
        <MousePointerClick aria-hidden className="text-muted-foreground size-5" />
        <p className="text-xs font-semibold">{messages.inspector.emptyTitle}</p>
        <p className="text-muted-foreground text-xs">
          {canEdit ? messages.inspector.emptyHint : messages.inspector.emptyHintViewer}
        </p>
      </div>
      <Subject
        glyph={<DiagramGlyph type={snapshot.type} />}
        kind={messages.inspector.diagram}
        name={messages.diagram.kinds[snapshot.type]}
      />
      <dl className="grid grid-cols-[1fr_auto] gap-y-1 text-xs">
        <dt className="text-muted-foreground">{messages.inspector.elementCount}</dt>
        <dd className="tabular-nums">{elements}</dd>
        <dt className="text-muted-foreground">{messages.inspector.relationCount}</dt>
        <dd className="tabular-nums">{snapshot.edges.length}</dd>
      </dl>
      <details data-testid="diagram-constraints" className="group border-t pt-3">
        <summary className="focus-visible:ring-ring flex cursor-pointer list-none items-center gap-1 rounded-sm text-xs font-semibold outline-none select-none focus-visible:ring-2 [&::-webkit-details-marker]:hidden">
          <ChevronRight
            aria-hidden
            className="size-3.5 transition-transform duration-150 group-open:rotate-90 motion-reduce:transition-none"
          />
          {messages.inspector.diagramConstraints(snapshot.constraints.length)}
        </summary>
        <ConstraintList untitled />
      </details>
    </>
  )
}

function SelectedRelation({ edge }: { edge: EdgeSnapshot }) {
  const { snapshot } = useDiagramContext()
  const nameOf = (key: string) => snapshot.nodes.find((node) => node.key === key)?.name ?? key
  return (
    <>
      <Subject
        glyph={<RelationGlyph diagram={snapshot.type} type={edge.type} className="w-7" />}
        kind={messages.inspector.relation}
        name={`${nameOf(edge.from)} → ${nameOf(edge.to)}`}
      />
      <RelationForm edge={edge} />
      <ConstraintList target={edge.key} />
    </>
  )
}

function SelectedNode({ node }: { node: NodeSnapshot }) {
  const { doc, diagramId, canEdit } = useDiagramContext()
  const kind = kindOf(node)
  return (
    <>
      <Subject
        glyph={<ElementGlyph kind={kind} />}
        kind={kind === 'system' ? messages.editor.groups.system : messages.palette.items[kind]}
        name={node.name}
      />
      {node.nodeType === 'actor' && <ActorForm node={node} />}
      {node.nodeType === 'usecase' && <UseCaseForm node={node} />}
      {node.nodeType === 'system' && <SystemForm node={node} />}
      {node.nodeType === 'classifier' && <ClassifierForm node={node} />}
      {node.nodeType !== 'system' && (
        <>
          <ConstraintList target={node.key} />
          <div className="border-t pt-3">
            <Button
              type="button"
              variant="destructive"
              className="w-full"
              disabled={!canEdit}
              onClick={() => deleteSelection(doc, diagramId, [node.key])}
            >
              <Trash2 /> {messages.inspector.deleteElement}
            </Button>
          </div>
        </>
      )}
    </>
  )
}

function SelectedElement() {
  const { doc, diagramId, snapshot, canEdit } = useDiagramContext()
  const selection = useEditorStore((state) => state.selection)
  const nodes = snapshot.nodes.filter((node) => selection.nodes.includes(node.key))
  const edges = snapshot.edges.filter((edge) => selection.edges.includes(edge.key))
  const [node] = nodes
  const [edge] = edges
  const count = nodes.length + edges.length

  if (count > 1) {
    const keys = deletableKeys(snapshot, { nodes: nodes.map(({ key }) => key), edges: edges.map(({ key }) => key) })
    return (
      <div className="flex flex-col gap-3">
        <p className="text-sm font-semibold">{messages.inspector.manySelected(count)}</p>
        <Button
          type="button"
          variant="destructive"
          disabled={!canEdit || keys.length === 0}
          onClick={() => deleteSelection(doc, diagramId, keys)}
        >
          <Trash2 /> {messages.inspector.deleteSelection}
        </Button>
      </div>
    )
  }
  return (
    <div key={edge?.key ?? node?.key ?? 'diagram'} className="flex min-w-0 flex-col gap-3">
      {edge ? <SelectedRelation edge={edge} /> : node ? <SelectedNode node={node} /> : <DiagramOverview />}
    </div>
  )
}

/**
 * Right of the canvas: the forms of the selected element, using the IR schema field names. It stays mounted while the
 * assistant has its place, so a half-typed field is still there afterwards.
 */
export function Inspector() {
  const { snapshot, canEdit } = useDiagramContext()
  const shown = useEditorStore((state) => state.inspectorOpen && !state.aiPanelOpen)
  const setOpen = useEditorStore((state) => state.setInspectorOpen)
  return (
    <aside
      aria-label={messages.inspector.title}
      data-testid="inspector"
      hidden={!shown}
      className="bg-surface z-20 col-start-3 row-span-3 row-start-1 flex w-76 min-w-0 flex-col border-l max-lg:absolute max-lg:inset-y-0 max-lg:right-0 max-lg:w-[min(19rem,88vw)] max-lg:shadow-lg [&[hidden]]:hidden"
    >
      <div className="flex h-10 shrink-0 items-center justify-between gap-2 border-b pr-1.5 pl-4">
        <h2 className="text-xs font-semibold">{messages.inspector.title}</h2>
        <IconButton size="icon-sm" label={messages.editor.inspectorHide} onClick={() => setOpen(false)}>
          <X />
        </IconButton>
      </div>
      <div className="min-h-0 flex-1 overflow-y-auto p-3">
        <Suggestions snapshot={snapshot} />
        <fieldset disabled={!canEdit} className="flex min-w-0 flex-col gap-3">
          <SelectedElement />
        </fieldset>
      </div>
    </aside>
  )
}
