import {
  addConstraint,
  CONSTRAINT_CATEGORIES,
  updateConstraint,
  type ConstraintCategory,
  type DiagramSnapshot,
} from '@uml/diagram-core'
import { Plus, Trash2 } from 'lucide-react'
import { useState } from 'react'
import { messages } from '@/messages/vi'
import { Button } from '@/shared/ui/button'
import { Input } from '@/shared/ui/input'
import { runAction } from '../actions'
import { useDiagramContext } from '../canvas/diagram-context'
import { deleteSelection } from '../element-actions'
import { isBlank } from '../naming-hints'
import { CommitField, IconButton, Section, SelectField, type SelectOption } from './fields'

const CATEGORY_OPTIONS = CONSTRAINT_CATEGORIES.map((value) => ({ value, label: value }))

/** Every element a constraint may target: actors, use cases, classifiers and relations — not the system boundary. */
function targetOptions(snapshot: DiagramSnapshot): SelectOption[] {
  const names = new Map(snapshot.nodes.map((node) => [node.key, node.name]))
  return [
    ...snapshot.nodes.flatMap((node) => (node.nodeType === 'system' ? [] : [{ value: node.key, label: node.name }])),
    ...snapshot.edges.map((edge) => ({
      value: edge.key,
      label: `${names.get(edge.from) ?? '?'} → ${names.get(edge.to) ?? '?'} (${edge.type})`,
    })),
  ]
}

/** Constraints of one element (`target`) or of the whole diagram, with category and target pickers. */
export function ConstraintList({ target }: { target?: string }) {
  const { doc, diagramId, snapshot, canEdit } = useDiagramContext()
  const options = targetOptions(snapshot)
  const constraints = snapshot.constraints.filter((constraint) => target === undefined || constraint.target === target)

  return (
    <Section title={messages.inspector.constraints}>
      {constraints.length === 0 && <p className="text-[11px] text-muted-foreground">{messages.inspector.none}</p>}
      {constraints.map((constraint) => (
        <div key={constraint.key} data-testid="constraint-row" className="flex flex-col gap-2 rounded-md border p-2">
          <SelectField
            label="target"
            value={constraint.target}
            options={options}
            onChange={(value) => runAction(() => updateConstraint(doc, diagramId, constraint.key, { target: value }))}
          />
          <SelectField
            label="category"
            value={constraint.category}
            options={CATEGORY_OPTIONS}
            onChange={(value) =>
              runAction(() =>
                updateConstraint(doc, diagramId, constraint.key, { category: value as ConstraintCategory }),
              )
            }
          />
          <CommitField
            label="text"
            multiline
            value={constraint.text}
            onCommit={(text) => runAction(() => updateConstraint(doc, diagramId, constraint.key, { text }))}
          />
          <div className="flex justify-end">
            <IconButton
              label={messages.inspector.remove}
              disabled={!canEdit}
              onClick={() => deleteSelection(doc, diagramId, [constraint.key])}
              className="text-destructive"
            >
              <Trash2 />
            </IconButton>
          </div>
        </div>
      ))}
      {canEdit && options.length > 0 && <NewConstraint key={target ?? 'diagram'} target={target} options={options} />}
    </Section>
  )
}

function NewConstraint({ target, options }: { target?: string; options: readonly SelectOption[] }) {
  const { doc, diagramId } = useDiagramContext()
  const [chosenTarget, setChosenTarget] = useState(target ?? options[0]?.value ?? '')
  const [category, setCategory] = useState<ConstraintCategory>('invariant')
  const [text, setText] = useState('')

  const add = () => {
    const created = runAction(() => addConstraint(doc, diagramId, { target: chosenTarget, category, text }))
    if (created) setText('')
  }

  return (
    <div className="flex flex-col gap-2 rounded-md border border-dashed p-2">
      {target === undefined && (
        <SelectField label="target" value={chosenTarget} options={options} onChange={setChosenTarget} />
      )}
      <SelectField
        label="category"
        value={category}
        options={CATEGORY_OPTIONS}
        onChange={(value) => setCategory(value as ConstraintCategory)}
      />
      <Input
        aria-label={messages.inspector.newConstraintText}
        placeholder={messages.inspector.newConstraintText}
        value={text}
        className="h-7 text-xs"
        onChange={(event) => setText(event.target.value)}
        onKeyDown={(event) => {
          if (event.key === 'Enter' && !isBlank(text)) add()
        }}
      />
      <Button type="button" size="sm" variant="outline" disabled={isBlank(text)} onClick={add}>
        <Plus /> {messages.inspector.add}
      </Button>
    </div>
  )
}
