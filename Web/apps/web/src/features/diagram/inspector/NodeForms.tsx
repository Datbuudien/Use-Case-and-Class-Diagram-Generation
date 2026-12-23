import {
  ACTOR_KINDS,
  CLASSIFIER_KINDS,
  renameNode,
  updateActor,
  updateClassifier,
  updateUseCase,
  type ActorKind,
  type ActorNodeSnapshot,
  type ClassifierKind,
  type ClassifierNodeSnapshot,
  type SystemNodeSnapshot,
  type UseCaseNodeSnapshot,
} from '@uml/diagram-core'
import { messages } from '@/messages'
import { runAction } from '../actions'
import { useDiagramContext } from '../canvas/diagram-context'
import { namingHint, type NameRole } from '../naming-hints'
import { AttributeList } from './AttributeList'
import { CheckField, CommitField, SelectField } from './fields'
import { LiteralList } from './LiteralList'
import { MethodList } from './MethodList'

function NameField({ nodeKey, value, role }: { nodeKey: string; value: string; role: NameRole }) {
  const { doc, diagramId } = useDiagramContext()
  return (
    <CommitField
      label={messages.inspector.fields.name}
      value={value}
      hint={namingHint(role, value)}
      onCommit={(name) => runAction(() => renameNode(doc, diagramId, nodeKey, name))}
    />
  )
}

export function ActorForm({ node }: { node: ActorNodeSnapshot }) {
  const { doc, diagramId } = useDiagramContext()
  return (
    <div className="flex flex-col gap-3">
      <NameField nodeKey={node.key} value={node.name} role="free" />
      <SelectField
        label="kind"
        value={node.kind}
        options={ACTOR_KINDS.map((value) => ({ value, label: value }))}
        onChange={(kind) => runAction(() => updateActor(doc, diagramId, node.key, { kind: kind as ActorKind }))}
      />
    </div>
  )
}

export function UseCaseForm({ node }: { node: UseCaseNodeSnapshot }) {
  const { doc, diagramId } = useDiagramContext()
  return (
    <div className="flex flex-col gap-3">
      <NameField nodeKey={node.key} value={node.name} role="free" />
      <CommitField
        label={messages.inspector.fields.description}
        multiline
        value={node.description}
        onCommit={(description) => runAction(() => updateUseCase(doc, diagramId, node.key, { description }))}
      />
    </div>
  )
}

export function SystemForm({ node }: { node: SystemNodeSnapshot }) {
  return <NameField nodeKey={node.key} value={node.name} role="free" />
}

export function ClassifierForm({ node }: { node: ClassifierNodeSnapshot }) {
  const { doc, diagramId } = useDiagramContext()
  const update = (patch: { kind?: ClassifierKind; isAbstract?: boolean }) =>
    runAction(() => updateClassifier(doc, diagramId, node.key, patch))
  const isEnum = node.kind === 'enum'
  return (
    <div className="flex flex-col gap-3">
      <NameField nodeKey={node.key} value={node.name} role="classifier" />
      <div className="grid grid-cols-2 items-end gap-2">
        <SelectField
          label="kind"
          value={node.kind}
          options={CLASSIFIER_KINDS.map((value) => ({ value, label: value }))}
          onChange={(kind) => update({ kind: kind as ClassifierKind })}
        />
        <CheckField label="isAbstract" checked={node.isAbstract} onChange={(isAbstract) => update({ isAbstract })} />
      </div>
      {isEnum && <LiteralList classKey={node.key} literals={node.literals} />}
      {(!isEnum || node.attributes.length > 0) && (node.kind !== 'interface' || node.attributes.length > 0) && (
        <AttributeList classKey={node.key} attributes={node.attributes} />
      )}
      {(!isEnum || node.methods.length > 0) && <MethodList classKey={node.key} methods={node.methods} />}
    </div>
  )
}
