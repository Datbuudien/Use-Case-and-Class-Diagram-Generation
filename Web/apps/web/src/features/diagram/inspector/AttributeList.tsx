import {
  addAttribute,
  deleteMember,
  moveMember,
  updateAttribute,
  VISIBILITIES,
  type AttributeInput,
  type AttributeSnapshot,
} from '@uml/diagram-core'
import { ArrowDown, ArrowUp, Plus, Trash2 } from 'lucide-react'
import { messages } from '@/messages/vi'
import { runAction } from '../actions'
import { useDiagramContext } from '../canvas/diagram-context'
import { namingHint } from '../naming-hints'
import { CheckField, CommitField, IconButton, Section, SelectField } from './fields'
import { TYPE_LIST_ID } from './Suggestions'

const VISIBILITY_OPTIONS = VISIBILITIES.map((value) => ({ value, label: value }))

export function AttributeList({
  classKey,
  attributes,
}: {
  classKey: string
  attributes: readonly AttributeSnapshot[]
}) {
  const { doc, diagramId, canEdit } = useDiagramContext()
  const update = (memberKey: string, patch: AttributeInput) =>
    runAction(() => updateAttribute(doc, diagramId, classKey, memberKey, patch))

  return (
    <Section
      title={messages.inspector.attributes}
      action={
        <IconButton
          label={messages.inspector.add}
          disabled={!canEdit}
          onClick={() => runAction(() => addAttribute(doc, diagramId, classKey))}
        >
          <Plus />
        </IconButton>
      }
    >
      {attributes.length === 0 && <p className="text-[11px] text-muted-foreground">{messages.inspector.none}</p>}
      {attributes.map((attribute, index) => (
        <div key={attribute.key} data-testid="attribute-row" className="flex flex-col gap-2 rounded-md border p-2">
          <div className="grid grid-cols-2 gap-2">
            <CommitField
              label="name"
              value={attribute.name}
              hint={namingHint(attribute.isStatic ? 'staticAttribute' : 'attribute', attribute.name)}
              onCommit={(name) => update(attribute.key, { name })}
            />
            <CommitField
              label="type"
              value={attribute.type}
              list={TYPE_LIST_ID}
              onCommit={(type) => update(attribute.key, { type })}
            />
          </div>
          <SelectField
            label="visibility"
            value={attribute.visibility}
            options={VISIBILITY_OPTIONS}
            onChange={(value) => update(attribute.key, { visibility: value as AttributeSnapshot['visibility'] })}
          />
          <div className="flex flex-wrap gap-x-3 gap-y-1">
            <CheckField
              label="isStatic"
              checked={attribute.isStatic}
              onChange={(isStatic) => update(attribute.key, { isStatic })}
            />
            <CheckField
              label="isNullable"
              checked={attribute.isNullable}
              onChange={(isNullable) => update(attribute.key, { isNullable })}
            />
            <CheckField
              label="isDerived"
              checked={attribute.isDerived}
              onChange={(isDerived) => update(attribute.key, { isDerived })}
            />
          </div>
          <CommitField
            label="defaultValue"
            value={attribute.defaultValue ?? ''}
            disabled={!attribute.isStatic && attribute.defaultValue === undefined}
            onCommit={(value) => update(attribute.key, { defaultValue: value.trim() === '' ? null : value })}
          />
          <MemberActions
            index={index}
            count={attributes.length}
            onMove={(offset) =>
              runAction(() => moveMember(doc, diagramId, classKey, 'attributes', attribute.key, offset))
            }
            onDelete={() => runAction(() => deleteMember(doc, diagramId, classKey, 'attributes', attribute.key))}
          />
        </div>
      ))}
    </Section>
  )
}

export function MemberActions({
  index,
  count,
  onMove,
  onDelete,
}: {
  index: number
  count: number
  onMove: (offset: -1 | 1) => void
  onDelete: () => void
}) {
  const { canEdit } = useDiagramContext()
  return (
    <div className="flex justify-end gap-1">
      <IconButton label={messages.inspector.moveUp} disabled={!canEdit || index === 0} onClick={() => onMove(-1)}>
        <ArrowUp />
      </IconButton>
      <IconButton
        label={messages.inspector.moveDown}
        disabled={!canEdit || index === count - 1}
        onClick={() => onMove(1)}
      >
        <ArrowDown />
      </IconButton>
      <IconButton label={messages.inspector.remove} disabled={!canEdit} onClick={onDelete} className="text-destructive">
        <Trash2 />
      </IconButton>
    </div>
  )
}
