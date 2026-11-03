// Plain, ordered, immutable view of one diagram — what export, layout and React components read.
import * as Y from 'yjs'
import {
  ACTOR_KINDS,
  CLASSIFIER_KINDS,
  CLASS_RELATION_TYPES,
  CONSTRAINT_CATEGORIES,
  USECASE_RELATION_TYPES,
  VISIBILITIES,
  type ActorKind,
  type ClassifierKind,
  type ClassRelationType,
  type ConstraintCategory,
  type UseCaseRelationType,
  type Visibility,
} from '../ir/constants'
import type { DiagramType } from '../ir/lint'
import {
  childMap,
  getDiagram,
  readFlag,
  readNumber,
  readString,
  type DiagramParts,
  type YCollection,
  type YRecord,
} from './doc-schema'
import { sortPositioned } from './keys'

export type RelationType = UseCaseRelationType | ClassRelationType

export type SystemNodeSnapshot = { key: string; pos: string; nodeType: 'system'; name: string }
export type ActorNodeSnapshot = { key: string; pos: string; nodeType: 'actor'; name: string; kind: ActorKind }
export type UseCaseNodeSnapshot = { key: string; pos: string; nodeType: 'usecase'; name: string; description: string }

export type AttributeSnapshot = {
  key: string
  pos: string
  name: string
  type: string
  visibility: Visibility
  isStatic: boolean
  isNullable: boolean
  isDerived: boolean
  defaultValue?: string
}

export type ParamSnapshot = { name: string; type: string; isNullable: boolean }

export type MethodSnapshot = {
  key: string
  pos: string
  name: string
  returnType: string
  visibility: Visibility
  isStatic: boolean
  params: ParamSnapshot[]
}

export type ClassifierNodeSnapshot = {
  key: string
  pos: string
  nodeType: 'classifier'
  name: string
  kind: ClassifierKind
  isAbstract: boolean
  attributes: AttributeSnapshot[]
  methods: MethodSnapshot[]
  literals: string[]
}

export type NodeSnapshot = SystemNodeSnapshot | ActorNodeSnapshot | UseCaseNodeSnapshot | ClassifierNodeSnapshot

export type EdgeSnapshot = {
  key: string
  pos: string
  type: RelationType
  from: string
  to: string
  condition?: string
  fromMultiplicity?: string
  toMultiplicity?: string
  label?: string
}

export type ConstraintSnapshot = {
  key: string
  pos: string
  target: string
  category: ConstraintCategory
  text: string
}

export type LayoutEntry = { x: number; y: number; w?: number; h?: number }

/** Where a relation is pinned on the outline of its `from` / `to` node (commands/anchors.ts); absent = floating. */
export type EdgeAnchors = { from?: number; to?: number }

export type DiagramSnapshot = {
  id: string
  type: DiagramType
  name: string
  pos: string
  nodes: NodeSnapshot[]
  edges: EdgeSnapshot[]
  constraints: ConstraintSnapshot[]
  layout: Record<string, LayoutEntry>
  /** Edge key → anchors, only for edges pinned at one end at least. Layout data: never part of the IR. */
  anchors: Record<string, EdgeAnchors>
}

const oneOf = <T extends string>(values: readonly T[], value: string | undefined): T | undefined =>
  values.find((candidate) => candidate === value)

export const readParams = (value: unknown): ParamSnapshot[] =>
  Array.isArray(value)
    ? value.flatMap((param: unknown) => {
        if (typeof param !== 'object' || param === null) return []
        const { name, type, isNullable } = param as Record<string, unknown>
        return typeof name === 'string' && typeof type === 'string'
          ? [{ name, type, isNullable: isNullable === true }]
          : []
      })
    : []

const readAttributes = (node: YRecord): AttributeSnapshot[] => {
  const members: AttributeSnapshot[] = []
  childMap<YRecord>(node, 'attributes')?.forEach((member, key) => {
    const name = readString(member, 'name')
    const type = readString(member, 'type')
    const visibility = oneOf(VISIBILITIES, readString(member, 'visibility'))
    if (name === undefined || type === undefined || !visibility) return
    const attribute: AttributeSnapshot = {
      key,
      pos: readString(member, 'pos') ?? '',
      name,
      type,
      visibility,
      isStatic: readFlag(member, 'isStatic'),
      isNullable: readFlag(member, 'isNullable'),
      isDerived: readFlag(member, 'isDerived'),
    }
    const defaultValue = readString(member, 'defaultValue')
    if (defaultValue !== undefined) attribute.defaultValue = defaultValue
    members.push(attribute)
  })
  return sortPositioned(members)
}

const readMethods = (node: YRecord): MethodSnapshot[] => {
  const members: MethodSnapshot[] = []
  childMap<YRecord>(node, 'methods')?.forEach((member, key) => {
    const name = readString(member, 'name')
    const returnType = readString(member, 'returnType')
    const visibility = oneOf(VISIBILITIES, readString(member, 'visibility'))
    if (name === undefined || returnType === undefined || !visibility) return
    members.push({
      key,
      pos: readString(member, 'pos') ?? '',
      name,
      returnType,
      visibility,
      isStatic: readFlag(member, 'isStatic'),
      params: readParams(member.get('params')),
    })
  })
  return sortPositioned(members)
}

const readLiterals = (node: YRecord): string[] => {
  const literals = node.get('literals')
  return literals instanceof Y.Array
    ? literals.toArray().filter((value): value is string => typeof value === 'string')
    : []
}

export function readNode(node: YRecord, key: string): NodeSnapshot | undefined {
  const name = readString(node, 'name')
  const pos = readString(node, 'pos') ?? ''
  if (name === undefined) return undefined
  switch (readString(node, 'nodeType')) {
    case 'system':
      return { key, pos, nodeType: 'system', name }
    case 'actor':
      return { key, pos, nodeType: 'actor', name, kind: oneOf(ACTOR_KINDS, readString(node, 'kind')) ?? 'primary' }
    case 'usecase':
      return { key, pos, nodeType: 'usecase', name, description: readString(node, 'description') ?? '' }
    case 'classifier': {
      const kind = oneOf(CLASSIFIER_KINDS, readString(node, 'kind'))
      if (!kind) return undefined
      return {
        key,
        pos,
        nodeType: 'classifier',
        name,
        kind,
        isAbstract: readFlag(node, 'isAbstract'),
        attributes: readAttributes(node),
        methods: readMethods(node),
        literals: readLiterals(node),
      }
    }
    default:
      return undefined
  }
}

export function readEdge(edge: YRecord, key: string, type: DiagramType): EdgeSnapshot | undefined {
  const relationTypes: readonly RelationType[] = type === 'usecase' ? USECASE_RELATION_TYPES : CLASS_RELATION_TYPES
  const relationType = oneOf(relationTypes, readString(edge, 'type'))
  const from = readString(edge, 'from')
  const to = readString(edge, 'to')
  if (!relationType || from === undefined || to === undefined) return undefined
  const snapshot: EdgeSnapshot = { key, pos: readString(edge, 'pos') ?? '', type: relationType, from, to }
  for (const field of ['condition', 'fromMultiplicity', 'toMultiplicity', 'label'] as const) {
    const value = readString(edge, field)
    if (value !== undefined) snapshot[field] = value
  }
  return snapshot
}

const readCollection = <T extends { key: string; pos: string }>(
  collection: YCollection,
  read: (item: YRecord, key: string) => T | undefined,
): T[] => {
  const items: T[] = []
  collection.forEach((item, key) => {
    const snapshot = read(item, key)
    if (snapshot) items.push(snapshot)
  })
  return sortPositioned(items)
}

export function snapshotOf(parts: DiagramParts): DiagramSnapshot {
  const layout: Record<string, LayoutEntry> = {}
  parts.layout.forEach((entry, key) => {
    const x = readNumber(entry, 'x')
    const y = readNumber(entry, 'y')
    if (x === undefined || y === undefined) return
    const w = readNumber(entry, 'w')
    const h = readNumber(entry, 'h')
    layout[key] = { x, y, ...(w === undefined ? {} : { w }), ...(h === undefined ? {} : { h }) }
  })
  const edges = readCollection(parts.edges, (edge, key) => readEdge(edge, key, parts.type))
  const anchors: Record<string, EdgeAnchors> = {}
  for (const edge of edges) {
    const entry = parts.layout.get(edge.key)
    if (!entry) continue
    // Anchors are stored per node: one whose node is no longer an end of the edge is not read.
    const from = readNumber(entry, edge.from)
    const to = readNumber(entry, edge.to)
    if (from !== undefined || to !== undefined) {
      anchors[edge.key] = { ...(from === undefined ? {} : { from }), ...(to === undefined ? {} : { to }) }
    }
  }
  return {
    id: parts.id,
    type: parts.type,
    name: readString(parts.meta, 'name') ?? '',
    pos: readString(parts.meta, 'pos') ?? '',
    nodes: readCollection(parts.nodes, readNode),
    edges,
    constraints: readCollection(parts.constraints, (constraint, key) => {
      const target = readString(constraint, 'target')
      const category = oneOf(CONSTRAINT_CATEGORIES, readString(constraint, 'category'))
      const text = readString(constraint, 'text')
      if (target === undefined || !category || text === undefined) return undefined
      return { key, pos: readString(constraint, 'pos') ?? '', target, category, text }
    }),
    layout,
    anchors,
  }
}

/** The size a user gave the system boundary, or undefined when it fits the use cases (commands/anchors.ts). */
export function boundaryFrame(snapshot: DiagramSnapshot): { x: number; y: number; w: number; h: number } | undefined {
  const system = snapshot.nodes.find((node) => node.nodeType === 'system')
  const entry = system && snapshot.layout[system.key]
  return entry?.w !== undefined && entry.h !== undefined
    ? { x: entry.x, y: entry.y, w: entry.w, h: entry.h }
    : undefined
}

export const readDiagramSnapshot = (doc: Y.Doc, diagramId: string): DiagramSnapshot =>
  snapshotOf(getDiagram(doc, diagramId))
