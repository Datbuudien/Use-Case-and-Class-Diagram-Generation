import { formatAttribute, formatMethod, stereotypeOf, type MemberLine } from '@uml/diagram-core'
import type { NodeProps } from '@xyflow/react'
import { memo, type ReactNode } from 'react'
import { cn } from '@/shared/lib/utils'
import type { ClassFlowNode } from '../canvas/flow-types'
import { useElementProblems } from '../lint/lint-context'
import { LintBadge } from '../lint/LintBadge'
import { ConnectionHandles } from './ConnectionHandles'
import { InlineName } from './InlineName'
import { lintState, nodeFrame } from './node-frame'

function Compartment({ label, children }: { label: string; children: ReactNode }) {
  return (
    <ul aria-label={label} className="min-h-3 border-t border-foreground px-2 py-1">
      {children}
    </ul>
  )
}

function Member({ line, testId }: { line: MemberLine; testId: string }) {
  return (
    <li data-testid={testId} className={cn('whitespace-nowrap', line.isStatic && 'underline underline-offset-2')}>
      {line.text}
    </li>
  )
}

/** UML class box: header, attributes, methods — or literals for an enumeration. */
export const ClassNode = memo(function ClassNode({ id, data, selected, isConnectable }: NodeProps<ClassFlowNode>) {
  const { classifier } = data
  const stereotype = stereotypeOf(classifier.kind)
  const isEnum = classifier.kind === 'enum'
  const problems = useElementProblems(id)
  return (
    <div
      data-testid="node-classifier"
      data-lint={lintState(problems)}
      className={cn(
        'group min-w-40 rounded-sm border border-foreground bg-background font-mono text-[11px] leading-4',
        nodeFrame(selected, problems),
      )}
    >
      <div className="px-2 py-1 text-center">
        {stereotype && <div className="text-[10px] text-muted-foreground">{stereotype}</div>}
        <div
          data-testid="class-name"
          className={cn(
            'font-sans text-xs font-semibold',
            classifier.isAbstract && classifier.kind === 'class' && 'italic',
          )}
        >
          <InlineName nodeKey={id} value={classifier.name} role="classifier" />
        </div>
      </div>
      {isEnum && (
        <Compartment label="literals">
          {classifier.literals.map((literal) => (
            <li key={literal} data-testid="literal">
              {literal}
            </li>
          ))}
        </Compartment>
      )}
      {(!isEnum || classifier.attributes.length > 0) && (
        <Compartment label="attributes">
          {classifier.attributes.map((attribute) => (
            <Member key={attribute.key} line={formatAttribute(attribute)} testId="attribute" />
          ))}
        </Compartment>
      )}
      {(!isEnum || classifier.methods.length > 0) && (
        <Compartment label="methods">
          {classifier.methods.map((method) => (
            <Member key={method.key} line={formatMethod(method)} testId="method" />
          ))}
        </Compartment>
      )}
      <ConnectionHandles connectable={isConnectable} />
      <LintBadge problems={problems} className="-top-2 -right-2" />
    </div>
  )
})
