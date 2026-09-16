// IR → Yjs. Validates first (nothing is written for invalid input), then applies everything in ONE transaction.
// Elements whose IR id is found in `idToKey` are updated in place, so their keys, members and layout survive.
import * as Y from 'yjs'
import {
  attachMap,
  childMap,
  getDiagram,
  readString,
  setOptional,
  type DiagramParts,
  type YCollection,
  type YRecord,
} from '../doc/doc-schema'
import { DiagramError } from '../doc/errors'
import { comparePositioned, LOCAL_ORIGIN, newKey, orderedPositions, positionAfter } from '../doc/keys'
import { readParams } from '../doc/snapshot'
import type { IdToKey } from './from-doc'
import { lintDiagram, type LintError } from './lint'
import {
  ClassDiagram,
  UseCaseDiagram,
  type Attribute,
  type ClassRelation,
  type Classifier,
  type Constraint,
  type Method,
  type UseCaseRelation,
} from './schema'

export type ApplyMode = 'replace' | 'merge'

export type ApplyIrOptions = {
  /** `replace`: elements missing from the IR are deleted. `merge`: they are kept. */
  mode: ApplyMode
  /** Mapping returned by a previous export; ids found here update the existing elements. */
  idToKey?: IdToKey
  origin?: unknown
}

export type ApplyIrResult = {
  /** IR id → key after the apply. */
  idToKey: IdToKey
  createdKeys: string[]
  updatedKeys: string[]
  deletedKeys: string[]
}

/** Integrity problems that would leave dangling keys in the document. */
const REFERENCE_CODES = new Set(['dup-id', 'missing-endpoint', 'missing-target'])

function validate(parts: DiagramParts, ir: unknown): UseCaseDiagram | ClassDiagram {
  const errors = lintDiagram(parts.type, ir)
  const blocking = errors.some((error) => error.code === 'schema')
    ? errors
    : errors.filter((error) => REFERENCE_CODES.has(error.code))
  if (blocking.length > 0) {
    const summary = blocking
      .slice(0, 3)
      .map((error: LintError) => `${error.code} at ${error.path}`)
      .join('; ')
    throw new DiagramError('invalid-ir', `IR rejected: ${summary}`, blocking)
  }
  return parts.type === 'usecase' ? UseCaseDiagram.parse(ir) : ClassDiagram.parse(ir)
}

type Change = { changed: boolean }

const assign = (map: YRecord, field: string, value: string | number | boolean, change: Change) => {
  if (map.get(field) === value) return
  map.set(field, value)
  change.changed = true
}

const assignOptional = (map: YRecord, field: string, value: string | boolean | null | undefined, change: Change) => {
  const present = !(value === undefined || value === null || value === false)
  if (present ? map.get(field) === value : !map.has(field)) return
  setOptional(map, field, value)
  change.changed = true
}

/** A nested collection of `map`, created when missing. */
const ensureCollection = (map: YRecord, field: string, change: Change): YCollection => {
  const existing = childMap<YRecord>(map, field)
  if (existing) return existing
  const created = new Y.Map<YRecord>()
  map.set(field, created)
  change.changed = true
  return created
}

type Planned<T> = { item: T; key: string; existing: YRecord | undefined }

/** Picks the key for every IR element: the mapped key when it still exists with the right shape, else a new key. */
function planKeys<T extends { id: string }>(
  items: readonly T[],
  collection: YCollection,
  accepts: (item: T, existing: YRecord) => boolean,
  idToKey: IdToKey | undefined,
  used: Set<string>,
): Planned<T>[] {
  return items.map((item) => {
    const mapped = idToKey?.[item.id]
    const existing = mapped === undefined || used.has(mapped) ? undefined : collection.get(mapped)
    const key = existing && accepts(item, existing) ? (mapped as string) : newKey()
    used.add(key)
    return { item, key, existing: key === mapped ? existing : undefined }
  })
}

/** Writes planned elements in IR order, keeping existing positions that are already in order. */
function writePlanned<T>(
  collection: YCollection,
  planned: readonly Planned<T>[],
  write: (map: YRecord, item: T, change: Change) => void,
  result: ApplyIrResult,
) {
  const positions = orderedPositions(
    planned.map(({ existing }) => (existing ? (readString(existing, 'pos') ?? null) : null)),
  )
  planned.forEach(({ item, key, existing }, index) => {
    const change: Change = { changed: false }
    let map = existing
    if (!map) {
      map = new Y.Map<unknown>()
      collection.set(key, map)
      result.createdKeys.push(key)
    }
    assign(map, 'pos', positions[index] as string, change)
    write(map, item, change)
    if (existing && change.changed) result.updatedKeys.push(key)
  })
}

const attributeFields = (map: YRecord, attribute: Attribute, change: Change) => {
  assign(map, 'name', attribute.name, change)
  assign(map, 'type', attribute.type, change)
  assign(map, 'visibility', attribute.visibility, change)
  assignOptional(map, 'isStatic', attribute.isStatic, change)
  assignOptional(map, 'isNullable', attribute.isNullable, change)
  assignOptional(map, 'isDerived', attribute.isDerived, change)
  assignOptional(map, 'defaultValue', attribute.defaultValue, change)
}

const canonicalParams = (method: Method) =>
  method.params.map((param) =>
    param.isNullable
      ? { name: param.name, type: param.type, isNullable: true }
      : { name: param.name, type: param.type },
  )

const methodSignature = (name: string, paramTypes: readonly string[]) => JSON.stringify([name, paramTypes])

const methodFields = (map: YRecord, method: Method, change: Change) => {
  assign(map, 'name', method.name, change)
  assign(map, 'returnType', method.returnType, change)
  assign(map, 'visibility', method.visibility, change)
  assignOptional(map, 'isStatic', method.isStatic, change)
  const params = canonicalParams(method)
  if (JSON.stringify(map.get('params') ?? null) !== JSON.stringify(params)) {
    map.set('params', params)
    change.changed = true
  }
}

/** Members have no IR id: attributes match by name, methods by signature, first unused match wins. */
function syncMembers<T>(
  container: YCollection,
  desired: readonly T[],
  identityOfItem: (item: T) => string,
  identityOfMap: (map: YRecord) => string,
  write: (map: YRecord, item: T, change: Change) => void,
  change: Change,
) {
  const buckets = new Map<string, { key: string; map: YRecord; pos: string }[]>()
  container.forEach((map, key) => {
    const identity = identityOfMap(map)
    buckets.set(identity, [...(buckets.get(identity) ?? []), { key, map, pos: readString(map, 'pos') ?? '' }])
  })
  for (const bucket of buckets.values()) bucket.sort(comparePositioned)

  const planned = desired.map((item) => {
    const match = buckets.get(identityOfItem(item))?.shift()
    return { item, key: match?.key ?? newKey(), existing: match?.map }
  })
  const positions = orderedPositions(
    planned.map(({ existing }) => (existing ? (readString(existing, 'pos') ?? null) : null)),
  )
  const kept = new Set(planned.map(({ key }) => key))
  for (const key of [...container.keys()]) {
    if (!kept.has(key)) {
      container.delete(key)
      change.changed = true
    }
  }
  planned.forEach(({ item, key, existing }, index) => {
    let map = existing
    if (!map) {
      map = new Y.Map<unknown>()
      container.set(key, map)
      change.changed = true
    }
    assign(map, 'pos', positions[index] as string, change)
    write(map, item, change)
  })
}

function classifierFields(map: YRecord, classifier: Classifier, change: Change) {
  assign(map, 'nodeType', 'classifier', change)
  assign(map, 'name', classifier.name, change)
  assign(map, 'kind', classifier.kind, change)
  assign(map, 'isAbstract', classifier.isAbstract, change)
  syncMembers(
    ensureCollection(map, 'attributes', change),
    classifier.attributes,
    (attribute) => attribute.name,
    (member) => readString(member, 'name') ?? '',
    attributeFields,
    change,
  )
  syncMembers(
    ensureCollection(map, 'methods', change),
    classifier.methods,
    (method) =>
      methodSignature(
        method.name,
        method.params.map((param) => param.type),
      ),
    (member) =>
      methodSignature(
        readString(member, 'name') ?? '',
        readParams(member.get('params')).map((param) => param.type),
      ),
    methodFields,
    change,
  )
  const literals = classifier.literals ?? []
  let stored = map.get('literals')
  if (!(stored instanceof Y.Array)) {
    stored = new Y.Array<string>()
    map.set('literals', stored)
    change.changed = true
  }
  const array = stored as Y.Array<string>
  if (JSON.stringify(array.toArray()) !== JSON.stringify(literals)) {
    array.delete(0, array.length)
    array.insert(0, literals)
    change.changed = true
  }
}

const constraintFields = (keyOf: (id: string) => string) => (map: YRecord, constraint: Constraint, change: Change) => {
  assign(map, 'target', keyOf(constraint.target), change)
  assign(map, 'category', constraint.category, change)
  assign(map, 'text', constraint.text, change)
}

const nodeTypeIs = (nodeType: string) => (_: unknown, existing: YRecord) =>
  readString(existing, 'nodeType') === nodeType

const recordIds = (result: ApplyIrResult, planned: readonly Planned<{ id: string }>[]) => {
  for (const { item, key } of planned) result.idToKey[item.id] = key
}

function deleteUnused(parts: DiagramParts, used: ReadonlySet<string>, result: ApplyIrResult) {
  for (const collection of [parts.nodes, parts.edges, parts.constraints]) {
    for (const key of [...collection.keys()]) {
      const item = collection.get(key)
      if (used.has(key) || (item && readString(item, 'nodeType') === 'system')) continue
      collection.delete(key)
      parts.layout.delete(key)
      result.deletedKeys.push(key)
    }
  }
}

function applyUseCase(parts: DiagramParts, ir: UseCaseDiagram, options: ApplyIrOptions, result: ApplyIrResult) {
  const used = new Set<string>()
  const actors = planKeys(ir.actors, parts.nodes, nodeTypeIs('actor'), options.idToKey, used)
  const useCases = planKeys(ir.useCases, parts.nodes, nodeTypeIs('usecase'), options.idToKey, used)
  const relations = planKeys(ir.relations, parts.edges, () => true, options.idToKey, used)
  const constraints = planKeys(ir.constraints, parts.constraints, () => true, options.idToKey, used)
  const keyById = new Map([...actors, ...useCases, ...relations].map(({ item, key }) => [item.id, key]))
  const keyOf = (id: string) => keyById.get(id) as string
  recordIds(result, [...actors, ...useCases, ...relations, ...constraints])

  let system: [string, YRecord] | undefined
  parts.nodes.forEach((node, key) => {
    if (!system && readString(node, 'nodeType') === 'system') system = [key, node]
  })
  if (system) {
    const change: Change = { changed: false }
    assign(system[1], 'name', ir.system.name, change)
    if (change.changed) result.updatedKeys.push(system[0])
  } else {
    // Documents written by an older client may lack the boundary node.
    const key = newKey()
    const node = attachMap(parts.nodes, key)
    node.set('nodeType', 'system')
    node.set('name', ir.system.name)
    node.set('pos', positionAfter([]))
    result.createdKeys.push(key)
  }

  if (options.mode === 'replace') deleteUnused(parts, used, result)
  writePlanned<UseCaseDiagram['actors'][number] | UseCaseDiagram['useCases'][number]>(
    parts.nodes,
    [...actors, ...useCases],
    (map, node, change) => {
      if ('kind' in node) {
        assign(map, 'nodeType', 'actor', change)
        assign(map, 'name', node.name, change)
        assign(map, 'kind', node.kind, change)
      } else {
        assign(map, 'nodeType', 'usecase', change)
        assign(map, 'name', node.name, change)
        assign(map, 'description', node.description, change)
      }
    },
    result,
  )
  writePlanned(
    parts.edges,
    relations,
    (map, relation: UseCaseRelation, change) => {
      assign(map, 'type', relation.type, change)
      assign(map, 'from', keyOf(relation.from), change)
      assign(map, 'to', keyOf(relation.to), change)
      assignOptional(map, 'condition', relation.condition, change)
      for (const field of ['fromMultiplicity', 'toMultiplicity', 'label']) assignOptional(map, field, undefined, change)
    },
    result,
  )
  writePlanned(parts.constraints, constraints, constraintFields(keyOf), result)
}

function applyClass(parts: DiagramParts, ir: ClassDiagram, options: ApplyIrOptions, result: ApplyIrResult) {
  const used = new Set<string>()
  const classes = planKeys(ir.classes, parts.nodes, nodeTypeIs('classifier'), options.idToKey, used)
  const relations = planKeys(ir.relations, parts.edges, () => true, options.idToKey, used)
  const constraints = planKeys(ir.constraints, parts.constraints, () => true, options.idToKey, used)
  const keyById = new Map([...classes, ...relations].map(({ item, key }) => [item.id, key]))
  const keyOf = (id: string) => keyById.get(id) as string
  recordIds(result, [...classes, ...relations, ...constraints])

  if (options.mode === 'replace') deleteUnused(parts, used, result)
  writePlanned(parts.nodes, classes, classifierFields, result)
  writePlanned(
    parts.edges,
    relations,
    (map, relation: ClassRelation, change) => {
      assign(map, 'type', relation.type, change)
      assign(map, 'from', keyOf(relation.from), change)
      assign(map, 'to', keyOf(relation.to), change)
      assignOptional(map, 'condition', undefined, change)
      assignOptional(map, 'fromMultiplicity', relation.fromMultiplicity, change)
      assignOptional(map, 'toMultiplicity', relation.toMultiplicity, change)
      assignOptional(map, 'label', relation.label, change)
    },
    result,
  )
  writePlanned(parts.constraints, constraints, constraintFields(keyOf), result)
}

export function applyIr(doc: Y.Doc, diagramId: string, ir: unknown, options: ApplyIrOptions): ApplyIrResult {
  const parts = getDiagram(doc, diagramId)
  const valid = validate(parts, ir)
  const result: ApplyIrResult = { idToKey: {}, createdKeys: [], updatedKeys: [], deletedKeys: [] }
  doc.transact(() => {
    if (parts.type === 'usecase') applyUseCase(parts, valid as UseCaseDiagram, options, result)
    else applyClass(parts, valid as ClassDiagram, options, result)
  }, options.origin ?? LOCAL_ORIGIN)
  return result
}
