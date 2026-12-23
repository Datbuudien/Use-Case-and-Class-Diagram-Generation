import {
  addMethod,
  deleteMember,
  moveMember,
  uniqueName,
  updateMethod,
  type MethodInput,
  type MethodSnapshot,
  type ParamSnapshot,
} from '@uml/diagram-core'
import { Plus, Trash2 } from 'lucide-react'
import { useState } from 'react'
import { messages } from '@/messages'
import { Button } from '@/shared/ui/button'
import { IconButton } from '@/shared/ui/icon-button'
import { runAction } from '../actions'
import { useDiagramContext } from '../canvas/diagram-context'
import { namingHint } from '../naming-hints'
import { CheckField, CommitField, Section } from './fields'
import { MemberRow, VisibilityField } from './MemberRow'
import { RETURN_TYPE_LIST_ID, TYPE_LIST_ID } from './Suggestions'

const toInput = (params: readonly ParamSnapshot[]) =>
  params.map(({ name, type, isNullable }) => ({ name, type, isNullable }))

const summaryOf = (method: MethodSnapshot): string =>
  [
    `(${method.params.map((param) => `${param.name}: ${param.type}`).join(', ')})`,
    ...(method.isStatic ? ['isStatic'] : []),
  ].join(' · ')

export function MethodList({ classKey, methods }: { classKey: string; methods: readonly MethodSnapshot[] }) {
  const { doc, diagramId, canEdit } = useDiagramContext()
  const [added, setAdded] = useState<string | null>(null)
  const update = (memberKey: string, patch: MethodInput) =>
    runAction(() => updateMethod(doc, diagramId, classKey, memberKey, patch))

  return (
    <Section
      title={messages.inspector.methods}
      count={methods.length}
      addLabel={messages.inspector.addMethod}
      disabled={!canEdit}
      onAdd={() => setAdded(runAction(() => addMethod(doc, diagramId, classKey)) ?? null)}
    >
      {methods.length === 0 && <p className="text-muted-foreground text-xs">{messages.inspector.none}</p>}
      {methods.map((method, index) => (
        <MemberRow
          key={method.key}
          testId="method-row"
          index={index}
          count={methods.length}
          onMove={(offset) => runAction(() => moveMember(doc, diagramId, classKey, 'methods', method.key, offset))}
          onDelete={() => runAction(() => deleteMember(doc, diagramId, classKey, 'methods', method.key))}
          summary={summaryOf(method)}
          main={
            <>
              <VisibilityField
                value={method.visibility}
                onChange={(visibility) => update(method.key, { visibility })}
              />
              <CommitField
                label={messages.inspector.fields.name}
                hideLabel
                placeholder={messages.inspector.fields.name}
                startHere={method.key === added}
                value={method.name}
                hint={namingHint('method', method.name)}
                onCommit={(name) => update(method.key, { name })}
              />
              <CommitField
                label="returnType"
                hideLabel
                placeholder="returnType"
                value={method.returnType}
                list={RETURN_TYPE_LIST_ID}
                onCommit={(returnType) => update(method.key, { returnType })}
              />
            </>
          }
          options={
            <>
              <Params method={method} onChange={(params) => update(method.key, { params })} />
              <CheckField
                label="isStatic"
                checked={method.isStatic}
                onChange={(isStatic) => update(method.key, { isStatic })}
              />
            </>
          }
        />
      ))}
    </Section>
  )
}

/** The parameters of one method, in order. */
function Params({
  method,
  onChange,
}: {
  method: MethodSnapshot
  onChange: (params: ReturnType<typeof toInput>) => void
}) {
  const { canEdit } = useDiagramContext()
  const add = () =>
    onChange([
      ...toInput(method.params),
      {
        name: uniqueName(
          method.params.map((param) => param.name),
          (n) => `param${n}`,
        ),
        type: 'String',
        isNullable: false,
      },
    ])

  return (
    <div className="flex flex-col gap-1.5">
      <div className="flex h-6 items-center justify-between">
        <span className="text-muted-foreground text-xs">params</span>
        <Button
          type="button"
          variant="ghost"
          size="xs"
          className="text-primary hover:text-primary -mr-1"
          disabled={!canEdit}
          onClick={add}
        >
          <Plus /> {messages.inspector.addParam}
        </Button>
      </div>
      {method.params.map((param, index) => {
        const replace = (next: Partial<ParamSnapshot>) =>
          onChange(toInput(method.params).map((item, i) => (i === index ? { ...item, ...next } : item)))
        return (
          <div key={`${index}-${param.name}`} className="border-l-2 pl-2">
            <div className="grid grid-cols-[minmax(0,1fr)_minmax(0,1fr)_auto] items-start gap-1">
              <CommitField
                label={messages.inspector.fields.name}
                hideLabel
                placeholder={messages.inspector.fields.name}
                value={param.name}
                hint={namingHint('param', param.name)}
                onCommit={(name) => replace({ name })}
              />
              <CommitField
                label="type"
                hideLabel
                placeholder="type"
                value={param.type}
                list={TYPE_LIST_ID}
                onCommit={(type) => replace({ type })}
              />
              <IconButton
                size="icon-xs"
                label={messages.inspector.remove}
                disabled={!canEdit}
                className="text-destructive hover:bg-destructive/10 hover:text-destructive mt-0.5"
                onClick={() => onChange(toInput(method.params).filter((_, i) => i !== index))}
              >
                <Trash2 />
              </IconButton>
            </div>
            <CheckField
              label="isNullable"
              checked={param.isNullable}
              onChange={(isNullable) => replace({ isNullable })}
            />
          </div>
        )
      })}
    </div>
  )
}
