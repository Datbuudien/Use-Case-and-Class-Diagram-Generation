import {
  addMethod,
  deleteMember,
  moveMember,
  uniqueName,
  updateMethod,
  VISIBILITIES,
  type MethodInput,
  type MethodSnapshot,
  type ParamSnapshot,
} from '@uml/diagram-core'
import { Plus, Trash2 } from 'lucide-react'
import { messages } from '@/messages/vi'
import { runAction } from '../actions'
import { useDiagramContext } from '../canvas/diagram-context'
import { namingHint } from '../naming-hints'
import { MemberActions } from './AttributeList'
import { CheckField, CommitField, IconButton, Section, SelectField } from './fields'
import { RETURN_TYPE_LIST_ID, TYPE_LIST_ID } from './Suggestions'

const VISIBILITY_OPTIONS = VISIBILITIES.map((value) => ({ value, label: value }))

const toInput = (params: readonly ParamSnapshot[]) =>
  params.map(({ name, type, isNullable }) => ({ name, type, isNullable }))

export function MethodList({ classKey, methods }: { classKey: string; methods: readonly MethodSnapshot[] }) {
  const { doc, diagramId, canEdit } = useDiagramContext()
  const update = (memberKey: string, patch: MethodInput) =>
    runAction(() => updateMethod(doc, diagramId, classKey, memberKey, patch))

  return (
    <Section
      title={messages.inspector.methods}
      action={
        <IconButton
          label={messages.inspector.add}
          disabled={!canEdit}
          onClick={() => runAction(() => addMethod(doc, diagramId, classKey))}
        >
          <Plus />
        </IconButton>
      }
    >
      {methods.length === 0 && <p className="text-[11px] text-muted-foreground">{messages.inspector.none}</p>}
      {methods.map((method, index) => {
        const setParams = (params: ReturnType<typeof toInput>) => update(method.key, { params })
        return (
          <div key={method.key} data-testid="method-row" className="flex flex-col gap-2 rounded-md border p-2">
            <div className="grid grid-cols-2 gap-2">
              <CommitField
                label="name"
                value={method.name}
                hint={namingHint('method', method.name)}
                onCommit={(name) => update(method.key, { name })}
              />
              <CommitField
                label="returnType"
                value={method.returnType}
                list={RETURN_TYPE_LIST_ID}
                onCommit={(returnType) => update(method.key, { returnType })}
              />
            </div>
            <div className="grid grid-cols-2 items-end gap-2">
              <SelectField
                label="visibility"
                value={method.visibility}
                options={VISIBILITY_OPTIONS}
                onChange={(value) => update(method.key, { visibility: value as MethodSnapshot['visibility'] })}
              />
              <CheckField
                label="isStatic"
                checked={method.isStatic}
                onChange={(isStatic) => update(method.key, { isStatic })}
              />
            </div>
            <div className="flex flex-col gap-1.5 rounded-sm bg-muted/40 p-1.5">
              <div className="flex items-center justify-between">
                <span className="font-mono text-[11px] text-muted-foreground">params</span>
                <IconButton
                  label={messages.inspector.addParam}
                  disabled={!canEdit}
                  onClick={() =>
                    setParams([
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
                  }
                >
                  <Plus />
                </IconButton>
              </div>
              {method.params.map((param, paramIndex) => {
                const replace = (next: Partial<ParamSnapshot>) =>
                  setParams(toInput(method.params).map((item, i) => (i === paramIndex ? { ...item, ...next } : item)))
                return (
                  <div key={`${paramIndex}-${param.name}`} className="grid grid-cols-[1fr_1fr_auto] items-end gap-1.5">
                    <CommitField
                      label="name"
                      value={param.name}
                      hint={namingHint('param', param.name)}
                      onCommit={(name) => replace({ name })}
                    />
                    <CommitField
                      label="type"
                      value={param.type}
                      list={TYPE_LIST_ID}
                      onCommit={(type) => replace({ type })}
                    />
                    <IconButton
                      label={messages.inspector.remove}
                      disabled={!canEdit}
                      onClick={() => setParams(toInput(method.params).filter((_, i) => i !== paramIndex))}
                      className="text-destructive"
                    >
                      <Trash2 />
                    </IconButton>
                    <CheckField
                      label="isNullable"
                      checked={param.isNullable}
                      onChange={(isNullable) => replace({ isNullable })}
                    />
                  </div>
                )
              })}
            </div>
            <MemberActions
              index={index}
              count={methods.length}
              onMove={(offset) => runAction(() => moveMember(doc, diagramId, classKey, 'methods', method.key, offset))}
              onDelete={() => runAction(() => deleteMember(doc, diagramId, classKey, 'methods', method.key))}
            />
          </div>
        )
      })}
    </Section>
  )
}
