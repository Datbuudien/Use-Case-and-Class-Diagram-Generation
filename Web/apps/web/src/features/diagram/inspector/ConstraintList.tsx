import {
  addConstraint,
  CONSTRAINT_CATEGORIES,
  updateConstraint,
  type ConstraintCategory,
  type DiagramSnapshot,
  type DiagramType,
} from '@uml/diagram-core'
import { Plus, Trash2 } from 'lucide-react'
import { useState, type ReactNode } from 'react'
import { messages } from '@/messages'
import { Button } from '@/shared/ui/button'
import { IconButton } from '@/shared/ui/icon-button'
import { Input } from '@/shared/ui/input'
import { runAction } from '../actions'
import { useDiagramContext } from '../canvas/diagram-context'
import { deleteSelection } from '../element-actions'
import { isBlank } from '../naming-hints'
import { CommitField, NativeSelectField, Section, type SelectGroup } from './fields'

/**
 * The categories to choose from. `derivation` says how a derived attribute is computed, and a use case diagram has no
 * attributes, so it is not offered there — unless `current` already is one (imported, or written by the AI): the row
 * has to show what the document holds.
 */
const categoryOptions = (type: DiagramType, current?: ConstraintCategory) =>
  CONSTRAINT_CATEGORIES.filter((value) => value !== 'derivation' || type === 'class' || value === current).map(
    (value) => ({ value, label: value }),
  )

const categoryHint = (category: ConstraintCategory) => messages.inspector.constraintCategories[category]

/**
 * Every element a constraint may target, in two groups — the elements of the diagram and its relations, never the
 * system boundary (it has no id in the IR, so a constraint could not name it).
 */
function targetGroups(snapshot: DiagramSnapshot): SelectGroup[] {
  const names = new Map(snapshot.nodes.map((node) => [node.key, node.name]))
  const nodes = snapshot.nodes.flatMap((node) =>
    node.nodeType === 'system' ? [] : [{ value: node.key, label: node.name }],
  )
  const edges = snapshot.edges.map((edge) => ({
    value: edge.key,
    label: `${names.get(edge.from) ?? '?'} → ${names.get(edge.to) ?? '?'} (${edge.type})`,
  }))
  return [
    ...(nodes.length > 0 ? [{ label: messages.inspector.constraintTargets, options: nodes }] : []),
    ...(edges.length > 0 ? [{ label: messages.inspector.constraintRelationTargets, options: edges }] : []),
  ]
}

const firstTarget = (groups: readonly SelectGroup[]) => groups[0]?.options[0]?.value ?? ''

/**
 * Constraints of one element (`target`) or of the whole diagram, with category and target pickers. `untitled` drops
 * the section heading, for a place that already names the list.
 */
export function ConstraintList({ target, untitled = false }: { target?: string; untitled?: boolean }) {
  const { doc, diagramId, snapshot, canEdit } = useDiagramContext()
  const groups = targetGroups(snapshot)
  const constraints = snapshot.constraints.filter((constraint) => target === undefined || constraint.target === target)
  const Frame = untitled ? UntitledFrame : Section

  return (
    <Frame title={messages.inspector.constraints} count={constraints.length}>
      {constraints.length === 0 && <p className="text-xs text-muted-foreground">{messages.inspector.none}</p>}
      {constraints.map((constraint) => (
        <div key={constraint.key} data-testid="constraint-row" className="flex flex-col gap-2 rounded-md border p-2">
          <div className="grid grid-cols-2 gap-2">
            <NativeSelectField
              label={messages.inspector.fields.target}
              value={constraint.target}
              groups={groups}
              disabled={!canEdit}
              // A constraint whose element was deleted elsewhere keeps showing that, until it is pointed somewhere
              // else or removed: the lint panel reports it as `missing-target`.
              unknownLabel={messages.inspector.constraintTargetMissing}
              onChange={(value) => runAction(() => updateConstraint(doc, diagramId, constraint.key, { target: value }))}
            />
            <NativeSelectField
              label={messages.inspector.fields.category}
              value={constraint.category}
              options={categoryOptions(snapshot.type, constraint.category)}
              disabled={!canEdit}
              onChange={(value) =>
                runAction(() =>
                  updateConstraint(doc, diagramId, constraint.key, { category: value as ConstraintCategory }),
                )
              }
            />
          </div>
          <CommitField
            label={messages.inspector.fields.text}
            multiline
            disabled={!canEdit}
            value={constraint.text}
            onCommit={(text) => runAction(() => updateConstraint(doc, diagramId, constraint.key, { text }))}
          />
          <div className="flex items-start justify-between gap-2">
            <p className="text-muted-foreground text-[11px] leading-snug">{categoryHint(constraint.category)}</p>
            <IconButton
              size="icon-xs"
              label={messages.inspector.remove}
              disabled={!canEdit}
              onClick={() => deleteSelection(doc, diagramId, [constraint.key])}
              className="text-destructive hover:bg-destructive/10 hover:text-destructive"
            >
              <Trash2 />
            </IconButton>
          </div>
        </div>
      ))}
      {canEdit &&
        (groups.length > 0 ? (
          // One form per diagram: what was picked in a class diagram may not be on offer in a use case diagram.
          <NewConstraint key={`${diagramId}:${target ?? ''}`} target={target} groups={groups} />
        ) : (
          <p className="text-xs text-muted-foreground">{messages.inspector.constraintNoTarget}</p>
        ))}
    </Frame>
  )
}

function UntitledFrame({ children }: { title: string; count: number; children: ReactNode }) {
  return <div className="flex flex-col gap-2 pt-2">{children}</div>
}

function NewConstraint({ target, groups }: { target?: string; groups: readonly SelectGroup[] }) {
  const { doc, diagramId, snapshot } = useDiagramContext()
  const [chosenTarget, setChosenTarget] = useState(target ?? firstTarget(groups))
  const [category, setCategory] = useState<ConstraintCategory>('invariant')
  const [text, setText] = useState('')

  const add = () => {
    const created = runAction(() => addConstraint(doc, diagramId, { target: chosenTarget, category, text }))
    if (created) setText('')
  }

  return (
    <div className="flex flex-col gap-2 rounded-md border border-dashed p-2">
      {target === undefined && (
        <NativeSelectField
          label={messages.inspector.fields.target}
          value={chosenTarget}
          groups={groups}
          unknownLabel={messages.inspector.constraintTargetMissing}
          onChange={setChosenTarget}
        />
      )}
      <NativeSelectField
        label={messages.inspector.fields.category}
        value={category}
        options={categoryOptions(snapshot.type)}
        hint={categoryHint(category)}
        onChange={(value) => setCategory(value as ConstraintCategory)}
      />
      <Input
        aria-label={messages.inspector.newConstraintText}
        placeholder={messages.inspector.newConstraintText}
        value={text}
        className="h-7 rounded-md px-2 text-xs md:text-xs"
        onChange={(event) => setText(event.target.value)}
        onKeyDown={(event) => {
          if (event.key === 'Enter' && !isBlank(text)) add()
        }}
      />
      <Button type="button" size="sm" variant="outline" disabled={isBlank(text)} onClick={add}>
        <Plus /> {messages.inspector.addConstraint}
      </Button>
    </div>
  )
}
