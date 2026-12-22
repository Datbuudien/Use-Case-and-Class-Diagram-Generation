import { addLiteral, deleteLiteral, moveLiteral, renameLiteral } from '@uml/diagram-core'
import { messages } from '@/messages'
import { runAction } from '../actions'
import { useDiagramContext } from '../canvas/diagram-context'
import { namingHint } from '../naming-hints'
import { CommitField, Section } from './fields'
import { MemberActions } from './MemberRow'

/** Enum literals, addressed by value (unique by lint). */
export function LiteralList({ classKey, literals }: { classKey: string; literals: readonly string[] }) {
  const { doc, diagramId, canEdit } = useDiagramContext()
  return (
    <Section
      title={messages.inspector.literals}
      count={literals.length}
      addLabel={messages.inspector.addLiteral}
      disabled={!canEdit}
      onAdd={() => runAction(() => addLiteral(doc, diagramId, classKey))}
    >
      {literals.length === 0 && <p className="text-muted-foreground text-xs">{messages.inspector.none}</p>}
      {literals.map((literal, index) => (
        <div
          key={literal}
          data-testid="literal-row"
          className="grid grid-cols-[minmax(0,1fr)_auto] items-start gap-1 [&>:last-child]:h-7"
        >
          <CommitField
            label="literal"
            hideLabel
            value={literal}
            hint={namingHint('literal', literal)}
            onCommit={(next) => runAction(() => renameLiteral(doc, diagramId, classKey, literal, next))}
          />
          <MemberActions
            index={index}
            count={literals.length}
            onMove={(offset) => runAction(() => moveLiteral(doc, diagramId, classKey, literal, offset))}
            onDelete={() => runAction(() => deleteLiteral(doc, diagramId, classKey, literal))}
          />
        </div>
      ))}
    </Section>
  )
}
