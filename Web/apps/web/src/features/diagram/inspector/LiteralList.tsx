import { addLiteral, deleteLiteral, moveLiteral, renameLiteral } from '@uml/diagram-core'
import { Plus } from 'lucide-react'
import { messages } from '@/messages/vi'
import { runAction } from '../actions'
import { useDiagramContext } from '../canvas/diagram-context'
import { namingHint } from '../naming-hints'
import { MemberActions } from './AttributeList'
import { CommitField, IconButton, Section } from './fields'

/** Enum literals, addressed by value (unique by lint). */
export function LiteralList({ classKey, literals }: { classKey: string; literals: readonly string[] }) {
  const { doc, diagramId, canEdit } = useDiagramContext()
  return (
    <Section
      title={messages.inspector.literals}
      action={
        <IconButton
          label={messages.inspector.add}
          disabled={!canEdit}
          onClick={() => runAction(() => addLiteral(doc, diagramId, classKey))}
        >
          <Plus />
        </IconButton>
      }
    >
      {literals.length === 0 && <p className="text-[11px] text-muted-foreground">{messages.inspector.none}</p>}
      {literals.map((literal, index) => (
        <div key={literal} data-testid="literal-row" className="flex flex-col gap-1 rounded-md border p-2">
          <CommitField
            label="literal"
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
