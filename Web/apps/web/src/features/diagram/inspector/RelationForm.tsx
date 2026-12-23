import {
  DiagramError,
  relationRule,
  relationTypesBetween,
  reverseEdge,
  updateEdge,
  type EdgeSnapshot,
  type RelationType,
} from '@uml/diagram-core'
import { ArrowLeftRight, Trash2 } from 'lucide-react'
import { messages } from '@/messages'
import { Button } from '@/shared/ui/button'
import { runAction } from '../actions'
import { useDiagramContext } from '../canvas/diagram-context'
import { useEditorStore } from '../editor-store'
import { changeEdgeType, deleteSelection } from '../element-actions'
import { CommitField, SelectField } from './fields'
import { MULTIPLICITY_LIST_ID } from './Suggestions'

function legalTypes(...args: Parameters<typeof relationTypesBetween>): RelationType[] {
  try {
    return relationTypesBetween(...args)
  } catch (error) {
    if (error instanceof DiagramError) return []
    throw error
  }
}

/** Relation fields; the type list only offers types RELATION_RULES allows between the two nodes. */
export function RelationForm({ edge }: { edge: EdgeSnapshot }) {
  const { doc, diagramId, snapshot, canEdit } = useDiagramContext()
  const requestCondition = useEditorStore((state) => state.requestCondition)
  const nameOf = (key: string) => snapshot.nodes.find((node) => node.key === key)?.name ?? key
  const rule = relationRule(snapshot.type, edge.type)
  const types = legalTypes(doc, diagramId, edge.from, edge.to)
  const typeOptions = (types.includes(edge.type) ? types : [edge.type, ...types]).map((type) => ({
    value: type,
    label: messages.relation[type],
  }))
  const showMultiplicity =
    rule?.multiplicity === 'required' || edge.fromMultiplicity !== undefined || edge.toMultiplicity !== undefined
  const optional = (value: string) => (value.trim() === '' ? null : value)

  return (
    <div className="flex flex-col gap-3" data-testid="relation-form">
      <dl className="grid grid-cols-[auto_minmax(0,1fr)] gap-x-3 gap-y-1 text-xs">
        <dt className="text-muted-foreground">{messages.inspector.from}</dt>
        <dd className="truncate font-medium">{nameOf(edge.from)}</dd>
        <dt className="text-muted-foreground">{messages.inspector.to}</dt>
        <dd className="truncate font-medium">{nameOf(edge.to)}</dd>
      </dl>
      <SelectField
        label={messages.inspector.fields.relationType}
        value={edge.type}
        options={typeOptions}
        onChange={(value) => changeEdgeType(doc, diagramId, edge, value as RelationType, requestCondition)}
      />
      {snapshot.type === 'class' && (
        <CommitField
          label="label"
          value={edge.label ?? ''}
          onCommit={(value) => runAction(() => updateEdge(doc, diagramId, edge.key, { label: optional(value) }))}
        />
      )}
      {showMultiplicity && (
        <div className="grid grid-cols-2 gap-2">
          <CommitField
            label="fromMultiplicity"
            value={edge.fromMultiplicity ?? ''}
            list={MULTIPLICITY_LIST_ID}
            onCommit={(value) =>
              runAction(() => updateEdge(doc, diagramId, edge.key, { fromMultiplicity: optional(value) }))
            }
          />
          <CommitField
            label="toMultiplicity"
            value={edge.toMultiplicity ?? ''}
            list={MULTIPLICITY_LIST_ID}
            onCommit={(value) =>
              runAction(() => updateEdge(doc, diagramId, edge.key, { toMultiplicity: optional(value) }))
            }
          />
        </div>
      )}
      {edge.type === 'extend' && (
        <CommitField
          label="condition"
          value={edge.condition ?? ''}
          onCommit={(condition) => runAction(() => updateEdge(doc, diagramId, edge.key, { condition }))}
        />
      )}
      <div className="grid grid-cols-2 gap-2">
        <Button
          type="button"
          variant="outline"
          disabled={!canEdit}
          onClick={() => runAction(() => reverseEdge(doc, diagramId, edge.key))}
        >
          <ArrowLeftRight /> {messages.inspector.reverse}
        </Button>
        <Button
          type="button"
          variant="destructive"
          disabled={!canEdit}
          onClick={() => deleteSelection(doc, diagramId, [edge.key])}
        >
          <Trash2 /> {messages.edgeMenu.delete}
        </Button>
      </div>
    </div>
  )
}
