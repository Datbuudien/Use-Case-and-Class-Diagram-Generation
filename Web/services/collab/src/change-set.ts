// What an apply actually changed, worked out by comparing the diagram as IR before and after. It is runtime
// metadata: it is handed back to the caller and recorded in the document for the editors to highlight, and it is
// never a field of the IR itself.
//
// Elements are matched by their Yjs key, never by their IR id: ids are handed out in document order at export time,
// so inserting one actor renumbers everything after it (KI-001) and an id-based diff would report the whole diagram
// as rewritten.
import type {
  Attribute,
  ClassDiagram,
  ClassRelation,
  Classifier,
  Constraint,
  DiagramType,
  ExportedDiagram,
  IdToKey,
  Method,
  UseCaseDiagram,
  UseCaseRelation,
} from '@uml/diagram-core'

export type ChangeOp = 'added' | 'updated' | 'deleted'

export type ChangeKind =
  | 'system'
  | 'actor'
  | 'usecase'
  | 'class'
  | 'interface'
  | 'enum'
  | 'relation'
  | 'constraint'
  | 'attribute'
  | 'method'
  | 'literal'

export type Change = {
  op: ChangeOp
  diagram: DiagramType
  /** Key of the diagram inside the document (the editor's tab id). */
  diagramId: string
  kind: ChangeKind
  /**
   * The IR id of the element in the version where it exists — the new one for `added` and `updated`, the previous
   * one for `deleted` — or, for a member, its path inside that element: `c3.attributes[total]`,
   * `c3.methods[borrow(String,int)]`.
   */
  ref: string
  /** What to call it in a sentence: the element's name, or the member's. */
  name: string
  /** Key of the canvas element this is about; a member carries the key of the element it belongs to. */
  key?: string
}

/** Names the keys an editor should mark, out of a change set. */
export function batchKeys(changes: readonly Change[]): { nodeKeys: string[]; edgeKeys: string[] } {
  const nodes = new Set<string>()
  const edges = new Set<string>()
  for (const change of changes) {
    if (change.key === undefined) continue
    if (change.kind === 'relation') edges.add(change.key)
    else if (change.kind !== 'constraint') nodes.add(change.key)
  }
  return { nodeKeys: [...nodes], edgeKeys: [...edges] }
}

/** Field order of two exports of the same document is the same, but sorting makes the comparison independent of it. */
const stable = (value: unknown): string =>
  JSON.stringify(value, (_field, item: unknown) =>
    item !== null && typeof item === 'object' && !Array.isArray(item)
      ? Object.fromEntries(Object.entries(item as Record<string, unknown>).sort(([a], [b]) => (a < b ? -1 : 1)))
      : item,
  )

/** One export's view of which element is which: an element's key, by the id that export gave it. */
type Version = { idToKey: IdToKey }

/**
 * A reference as it will be compared: the key of what it points at. References travel as IR ids, which move between
 * exports, so comparing them raw would report every relation as changed whenever an element was inserted before its
 * endpoints. A reference to something that no longer exists already travels as `missing:<key>` and is left alone.
 */
const asKey = (version: Version, reference: string): string => version.idToKey[reference] ?? reference

type Element = { id: string }

type Described<T extends Element> = {
  kind: (item: T) => ChangeKind
  name: (item: T) => string
  /** The element's own fields, with references resolved to keys and the id left out. */
  body: (item: T, version: Version) => unknown
}

/** Walks one collection of elements, matching before and after by key. */
function diffCollection<T extends Element>(
  before: { items: readonly T[]; version: Version },
  after: { items: readonly T[]; version: Version },
  described: Described<T>,
  context: { diagram: DiagramType; diagramId: string },
  onMatch?: (previous: T, current: T, key: string) => void,
): Change[] {
  const changes: Change[] = []
  const byKeyBefore = new Map(before.items.map((item) => [before.version.idToKey[item.id] ?? item.id, item]))
  const seen = new Set<string>()

  for (const item of after.items) {
    const key = after.version.idToKey[item.id] ?? item.id
    seen.add(key)
    const previous = byKeyBefore.get(key)
    const entry = { diagram: context.diagram, diagramId: context.diagramId, kind: described.kind(item), key }
    if (!previous) {
      changes.push({ ...entry, op: 'added', ref: item.id, name: described.name(item) })
    } else if (stable(described.body(previous, before.version)) !== stable(described.body(item, after.version))) {
      changes.push({ ...entry, op: 'updated', ref: item.id, name: described.name(item) })
    }
    if (previous) onMatch?.(previous, item, key)
  }

  for (const item of before.items) {
    const key = before.version.idToKey[item.id] ?? item.id
    if (seen.has(key)) continue
    changes.push({
      op: 'deleted',
      diagram: context.diagram,
      diagramId: context.diagramId,
      kind: described.kind(item),
      ref: item.id,
      name: described.name(item),
      key,
    })
  }

  return changes
}

const CONSTRAINT: Described<Constraint> = {
  kind: () => 'constraint',
  name: (item) => item.text,
  // The target travels as an id, which moves between exports; what it points at does not.
  body: (item, version) => ({ category: item.category, text: item.text, target: asKey(version, item.target) }),
}

const relationBody = (item: UseCaseRelation | ClassRelation, version: Version) => ({
  ...item,
  id: undefined,
  from: asKey(version, item.from),
  to: asKey(version, item.to),
})

const relationName = (item: UseCaseRelation | ClassRelation) => item.type

/** Member identity, the same one the lint uses to decide what counts as a duplicate. */
const methodSignature = (method: Method): string => `${method.name}(${method.params.map((p) => p.type).join(',')})`

type MemberChange = { kind: ChangeKind; identity: string; name: string; body: unknown }

const attributeMember = (attribute: Attribute): MemberChange => ({
  kind: 'attribute',
  identity: attribute.name,
  name: attribute.name,
  body: attribute,
})

const methodMember = (method: Method): MemberChange => ({
  kind: 'method',
  identity: methodSignature(method),
  name: method.name,
  body: method,
})

const literalMember = (literal: string): MemberChange => ({
  kind: 'literal',
  identity: literal,
  name: literal,
  body: literal,
})

const membersOf = (classifier: Classifier): MemberChange[] => [
  ...classifier.attributes.map(attributeMember),
  ...classifier.methods.map(methodMember),
  ...(classifier.literals ?? []).map(literalMember),
]

const COLLECTION_OF: Record<string, string> = { attribute: 'attributes', method: 'methods', literal: 'literals' }

const memberRef = (classifierId: string, member: MemberChange): string =>
  `${classifierId}.${COLLECTION_OF[member.kind]}[${member.identity}]`

/** Members of one classifier that survived the apply; a classifier that appeared or vanished reports itself only. */
function diffMembers(
  previous: Classifier,
  current: Classifier,
  key: string,
  context: { diagram: DiagramType; diagramId: string },
): Change[] {
  const changes: Change[] = []
  const before = new Map(membersOf(previous).map((member) => [`${member.kind}:${member.identity}`, member]))
  const after = membersOf(current)
  const seen = new Set<string>()

  for (const member of after) {
    const identity = `${member.kind}:${member.identity}`
    seen.add(identity)
    const was = before.get(identity)
    const entry = { ...context, kind: member.kind, ref: memberRef(current.id, member), name: member.name, key }
    if (!was) changes.push({ ...entry, op: 'added' })
    else if (stable(was.body) !== stable(member.body)) changes.push({ ...entry, op: 'updated' })
  }

  for (const [identity, member] of before) {
    if (seen.has(identity)) continue
    changes.push({
      ...context,
      op: 'deleted',
      kind: member.kind,
      ref: memberRef(previous.id, member),
      name: member.name,
      key,
    })
  }

  return changes
}

function diffUseCase(before: UseCaseDiagram, after: UseCaseDiagram, versions: [Version, Version], diagramId: string) {
  const [from, to] = versions
  const context = { diagram: 'usecase' as const, diagramId }
  const changes: Change[] = []

  if (before.system.name !== after.system.name) {
    changes.push({ ...context, op: 'updated', kind: 'system', ref: 'system', name: after.system.name })
  }

  changes.push(
    ...diffCollection(
      { items: before.actors, version: from },
      { items: after.actors, version: to },
      {
        kind: () => 'actor',
        name: (item) => item.name,
        body: (item) => ({ name: item.name, kind: item.kind }),
      } satisfies Described<UseCaseDiagram['actors'][number]>,
      context,
    ),
    ...diffCollection(
      { items: before.useCases, version: from },
      { items: after.useCases, version: to },
      {
        kind: () => 'usecase',
        name: (item) => item.name,
        body: (item) => ({ name: item.name, description: item.description }),
      } satisfies Described<UseCaseDiagram['useCases'][number]>,
      context,
    ),
    ...diffCollection(
      { items: before.relations, version: from },
      { items: after.relations, version: to },
      {
        kind: () => 'relation',
        name: relationName,
        body: relationBody,
      } satisfies Described<UseCaseRelation>,
      context,
    ),
    ...diffCollection(
      { items: before.constraints, version: from },
      { items: after.constraints, version: to },
      CONSTRAINT,
      context,
    ),
  )
  return changes
}

function diffClass(before: ClassDiagram, after: ClassDiagram, versions: [Version, Version], diagramId: string) {
  const [from, to] = versions
  const context = { diagram: 'class' as const, diagramId }
  const members: Change[] = []

  const classes = diffCollection(
    { items: before.classes, version: from },
    { items: after.classes, version: to },
    {
      kind: (item) => item.kind,
      name: (item) => item.name,
      // Members are reported on their own, so a class is only "updated" when something about the class itself is.
      body: (item) => ({ name: item.name, kind: item.kind, isAbstract: item.isAbstract }),
    } satisfies Described<Classifier>,
    context,
    (previous, current, key) => members.push(...diffMembers(previous, current, key, context)),
  )

  return [
    ...classes,
    ...members,
    ...diffCollection(
      { items: before.relations, version: from },
      { items: after.relations, version: to },
      {
        kind: () => 'relation',
        name: relationName,
        body: relationBody,
      } satisfies Described<ClassRelation>,
      context,
    ),
    ...diffCollection(
      { items: before.constraints, version: from },
      { items: after.constraints, version: to },
      CONSTRAINT,
      context,
    ),
  ]
}

/**
 * Compares two exports of the same diagram. Both must be of the same type — an apply never turns a use case diagram
 * into a class diagram.
 */
export function diffDiagram(before: ExportedDiagram, after: ExportedDiagram, diagramId: string): Change[] {
  if (before.type !== after.type) throw new Error('cannot compare diagrams of different types')
  const versions: [Version, Version] = [{ idToKey: before.idToKey }, { idToKey: after.idToKey }]
  return after.type === 'usecase'
    ? diffUseCase(before.ir as UseCaseDiagram, after.ir, versions, diagramId)
    : diffClass(before.ir as ClassDiagram, after.ir, versions, diagramId)
}
