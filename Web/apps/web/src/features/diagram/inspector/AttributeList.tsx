import {
  addAttribute,
  deleteMember,
  moveMember,
  updateAttribute,
  type AttributeInput,
  type AttributeSnapshot,
} from '@uml/diagram-core'
import { useState } from 'react'
import { messages } from '@/messages'
import { runAction } from '../actions'
import { useDiagramContext } from '../canvas/diagram-context'
import { namingHint } from '../naming-hints'
import { CheckField, CommitField, Section } from './fields'
import { MemberRow, VisibilityField } from './MemberRow'
import { TYPE_LIST_ID } from './Suggestions'

const FLAGS = ['isStatic', 'isNullable', 'isDerived'] as const

const summaryOf = (attribute: AttributeSnapshot): string =>
  [
    ...FLAGS.filter((flag) => attribute[flag]),
    ...(attribute.defaultValue === undefined ? [] : [`= ${attribute.defaultValue}`]),
  ].join(' · ')

export function AttributeList({
  classKey,
  attributes,
}: {
  classKey: string
  attributes: readonly AttributeSnapshot[]
}) {
  const { doc, diagramId, canEdit } = useDiagramContext()
  const [added, setAdded] = useState<string | null>(null)
  const update = (memberKey: string, patch: AttributeInput) =>
    runAction(() => updateAttribute(doc, diagramId, classKey, memberKey, patch))

  return (
    <Section
      title={messages.inspector.attributes}
      count={attributes.length}
      addLabel={messages.inspector.addAttribute}
      disabled={!canEdit}
      onAdd={() => setAdded(runAction(() => addAttribute(doc, diagramId, classKey)) ?? null)}
    >
      {attributes.length === 0 && <p className="text-muted-foreground text-xs">{messages.inspector.none}</p>}
      {attributes.map((attribute, index) => (
        <MemberRow
          key={attribute.key}
          testId="attribute-row"
          index={index}
          count={attributes.length}
          onMove={(offset) =>
            runAction(() => moveMember(doc, diagramId, classKey, 'attributes', attribute.key, offset))
          }
          onDelete={() => runAction(() => deleteMember(doc, diagramId, classKey, 'attributes', attribute.key))}
          summary={summaryOf(attribute)}
          main={
            <>
              <VisibilityField
                value={attribute.visibility}
                onChange={(visibility) => update(attribute.key, { visibility })}
              />
              <CommitField
                label={messages.inspector.fields.name}
                hideLabel
                placeholder={messages.inspector.fields.name}
                startHere={attribute.key === added}
                value={attribute.name}
                hint={namingHint(attribute.isStatic ? 'staticAttribute' : 'attribute', attribute.name)}
                onCommit={(name) => update(attribute.key, { name })}
              />
              <CommitField
                label="type"
                hideLabel
                placeholder="type"
                value={attribute.type}
                list={TYPE_LIST_ID}
                onCommit={(type) => update(attribute.key, { type })}
              />
            </>
          }
          options={
            <>
              <div className="grid grid-cols-2 gap-x-2">
                {FLAGS.map((flag) => (
                  <CheckField
                    key={flag}
                    label={flag}
                    checked={attribute[flag]}
                    onChange={(checked) => update(attribute.key, { [flag]: checked })}
                  />
                ))}
              </div>
              <CommitField
                label="defaultValue"
                value={attribute.defaultValue ?? ''}
                disabled={!attribute.isStatic && attribute.defaultValue === undefined}
                onCommit={(value) => update(attribute.key, { defaultValue: value.trim() === '' ? null : value })}
              />
            </>
          }
        />
      ))}
    </Section>
  )
}
