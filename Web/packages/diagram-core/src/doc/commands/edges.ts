// Relations. Legal types and directions come from RELATION_RULES; required data gets dataset-style defaults
// (multiplicities 1 / 0..*, whole side 1, camelCase role label) except the extend condition, which the user must give.
import type * as Y from 'yjs'
import type { DiagramType } from '../../ir/lint'
import {
  allowedRelationTypes,
  isEndpointPairAllowed,
  relationRule,
  type EndpointKind,
  type RelationRule,
} from '../../ir/relation-rules'
import {
  attachMap,
  childMap,
  getDiagram,
  readString,
  setIfChanged,
  setOptional,
  type DiagramParts,
  type YRecord,
} from '../doc-schema'
import { dependencyKey } from '../enum-sync'
import { DiagramError } from '../errors'
import { newKey } from '../keys'
import { lowerFirst, uniqueWithSuffix } from '../naming'
import type { RelationType } from '../snapshot'
import { writeAnchors } from './anchors'
import {
  endpointKind,
  memberCollection,
  memberNames,
  nextPosition,
  requireEdge,
  requireNode,
  requireText,
  runCommand,
} from './context'

const DEFAULT_FROM_MULTIPLICITY = '1'
const DEFAULT_TO_MULTIPLICITY = '0..*'

export type ConnectOptions = {
  /** Defaults to the first type RELATION_RULES allows between the two nodes. */
  type?: RelationType
  /** Required for `extend`. */
  condition?: string
  label?: string
  fromMultiplicity?: string
  toMultiplicity?: string
  /** Where the new relation is pinned on the outline of `fromKey` / `toKey` (commands/anchors.ts); floating if unset. */
  fromAnchor?: number
  toAnchor?: number
}

type Direction = { from: string; to: string; fromKind: EndpointKind; toKind: EndpointKind; swapped: boolean }

function kindOf(parts: DiagramParts, key: string): EndpointKind {
  const kind = endpointKind(requireNode(parts, key))
  if (!kind) throw new DiagramError('relation-not-allowed', `node ${key} cannot be connected`)
  return kind
}

/** Relation types allowed between two nodes in either direction (for palettes and context menus). */
export function relationTypesBetween(doc: Y.Doc, diagramId: string, fromKey: string, toKey: string): RelationType[] {
  const parts = getDiagram(doc, diagramId)
  if (fromKey === toKey) return []
  const fromKind = kindOf(parts, fromKey)
  const toKind = kindOf(parts, toKey)
  const types = [
    ...allowedRelationTypes(parts.type, fromKind, toKind),
    ...allowedRelationTypes(parts.type, toKind, fromKind),
  ]
  return [...new Set(types)] as RelationType[]
}

/** Direction accepted by the rule, preferring the given one and the canonical one when the rule declares it. */
function resolveDirection(
  diagram: DiagramType,
  rule: RelationRule,
  from: string,
  to: string,
  fromKind: EndpointKind,
  toKind: EndpointKind,
): Direction {
  const forward = isEndpointPairAllowed(diagram, rule.type, fromKind, toKind)
  const backward = isEndpointPairAllowed(diagram, rule.type, toKind, fromKind)
  if (!forward && !backward) {
    throw new DiagramError('relation-not-allowed', `${rule.type} cannot join ${fromKind} and ${toKind}`)
  }
  const canonicalBackward =
    rule.canonical !== undefined && rule.canonical[0] === toKind && rule.canonical[1] === fromKind
  return !forward || canonicalBackward
    ? { from: to, to: from, fromKind: toKind, toKind: fromKind, swapped: true }
    : { from, to, fromKind, toKind, swapped: false }
}

const requireRule = (diagram: DiagramType, type: string): RelationRule => {
  const rule = relationRule(diagram, type)
  if (!rule) throw new DiagramError('relation-not-allowed', `${type} is not a ${diagram} relation`)
  return rule
}

const edgesBetween = (parts: DiagramParts, from: string, to: string, type: string): [string, YRecord][] => {
  const found: [string, YRecord][] = []
  parts.edges.forEach((edge, key) => {
    if (readString(edge, 'type') === type && readString(edge, 'from') === from && readString(edge, 'to') === to) {
      found.push([key, edge])
    }
  })
  return found
}

const defaultLabel = (parts: DiagramParts, direction: Direction, type: string, exceptKey?: string) => {
  const target = parts.nodes.get(direction.to)
  const labels = edgesBetween(parts, direction.from, direction.to, type)
    .filter(([key]) => key !== exceptKey)
    .map(([, edge]) => readString(edge, 'label') ?? '')
  return uniqueWithSuffix(labels, lowerFirst(readString(target as YRecord, 'name') ?? 'target'))
}

/** A dependency towards an enum must be backed by an attribute of that enum type on the source classifier. */
function ensureEnumAttribute(parts: DiagramParts, direction: Direction) {
  if (direction.toKind !== 'enum') return
  const source = parts.nodes.get(direction.from) as YRecord
  const enumName = readString(parts.nodes.get(direction.to) as YRecord, 'name') ?? ''
  let backed = false
  childMap<YRecord>(source, 'attributes')?.forEach((attribute) => {
    if (readString(attribute, 'type') === enumName) backed = true
  })
  if (backed) return
  const attributes = memberCollection(source, 'attributes')
  const key = newKey()
  const pos = nextPosition(attributes)
  const attribute = attachMap(attributes, key)
  attribute.set('name', uniqueWithSuffix(memberNames(source, 'attributes'), lowerFirst(enumName)))
  attribute.set('type', enumName)
  attribute.set('visibility', 'private')
  attribute.set('pos', pos)
}

/** Applies the rule to an edge map: multiplicities, condition and label are added or removed as the rule requires. */
function shapeEdge(
  parts: DiagramParts,
  edge: YRecord,
  rule: RelationRule,
  direction: Direction,
  condition?: string,
  exceptKey?: string,
) {
  if (rule.multiplicity === 'required') {
    const from = readString(edge, 'fromMultiplicity')
    const whole = rule.wholeMultiplicity
    setIfChanged(
      edge,
      'fromMultiplicity',
      from === undefined || (whole && !whole.includes(from)) ? DEFAULT_FROM_MULTIPLICITY : from,
    )
    if (!edge.has('toMultiplicity')) edge.set('toMultiplicity', DEFAULT_TO_MULTIPLICITY)
  } else {
    setOptional(edge, 'fromMultiplicity', undefined)
    setOptional(edge, 'toMultiplicity', undefined)
  }
  if (rule.condition === 'required') setIfChanged(edge, 'condition', condition as string)
  else setOptional(edge, 'condition', undefined)
  if (rule.labelByConvention) {
    if (!(readString(edge, 'label') ?? '').trim())
      edge.set('label', defaultLabel(parts, direction, rule.type, exceptKey))
  }
}

const requireCondition = (rule: RelationRule, given: string | undefined, existing: string | undefined) => {
  if (rule.condition !== 'required') return undefined
  const condition = (given ?? existing ?? '').trim()
  if (!condition) throw new DiagramError('condition-required', `${rule.type} needs a condition`)
  return condition
}

/**
 * Connects two nodes and returns the edge key. A dependency towards an enum reuses an existing edge for the pair,
 * uses the deterministic key and adds the backing attribute when the source has none.
 */
export function connect(
  doc: Y.Doc,
  diagramId: string,
  fromKey: string,
  toKey: string,
  options: ConnectOptions = {},
): string {
  return runCommand(doc, diagramId, undefined, (parts) => {
    if (fromKey === toKey) throw new DiagramError('relation-not-allowed', 'a node cannot be connected to itself')
    const fromKind = kindOf(parts, fromKey)
    const toKind = kindOf(parts, toKey)
    const type =
      options.type ??
      allowedRelationTypes(parts.type, fromKind, toKind)[0] ??
      allowedRelationTypes(parts.type, toKind, fromKind)[0]
    if (!type) throw new DiagramError('relation-not-allowed', `nothing can join ${fromKind} and ${toKind}`)
    const rule = requireRule(parts.type, type)
    const direction = resolveDirection(parts.type, rule, fromKey, toKey, fromKind, toKind)
    const condition = requireCondition(rule, options.condition, undefined)
    const label = options.label?.trim()

    return (target) => {
      const enumDependency = type === 'dependency' && direction.toKind === 'enum'
      if (enumDependency) {
        const [existing] = edgesBetween(target, direction.from, direction.to, 'dependency')
        ensureEnumAttribute(target, direction)
        if (existing) return existing[0]
      }
      const key = enumDependency ? dependencyKey(direction.from, direction.to) : newKey()
      const pos = nextPosition(target.edges)
      const edge = attachMap(target.edges, key)
      edge.set('type', type)
      edge.set('from', direction.from)
      edge.set('to', direction.to)
      edge.set('pos', pos)
      const [fromMultiplicity, toMultiplicity] = direction.swapped
        ? [options.toMultiplicity, options.fromMultiplicity]
        : [options.fromMultiplicity, options.toMultiplicity]
      if (rule.multiplicity === 'required') {
        if (fromMultiplicity?.trim()) edge.set('fromMultiplicity', fromMultiplicity.trim())
        if (toMultiplicity?.trim()) edge.set('toMultiplicity', toMultiplicity.trim())
      }
      if (label) edge.set('label', label)
      shapeEdge(target, edge, rule, direction, condition, key)
      // Anchors are kept per node, so a direction swapped by the rule needs no swapping here.
      if (options.fromAnchor !== undefined || options.toAnchor !== undefined) {
        const anchorOf = (node: string) =>
          node === fromKey ? options.fromAnchor : node === toKey ? options.toAnchor : undefined
        writeAnchors(target, key, { from: anchorOf(direction.from), to: anchorOf(direction.to) })
      }
      return key
    }
  })
}

export type ChangeRelationTypeOptions = { condition?: string }

/**
 * Changes the type of an edge, flipping it when only the other direction is legal. Returns the resulting edge key
 * (a dependency towards an enum that already exists for the pair replaces the edge).
 */
export function changeRelationType(
  doc: Y.Doc,
  diagramId: string,
  edgeKey: string,
  type: RelationType,
  options: ChangeRelationTypeOptions = {},
): string {
  return runCommand(doc, diagramId, undefined, (parts) => {
    const edge = requireEdge(parts, edgeKey)
    const from = readString(edge, 'from') ?? ''
    const to = readString(edge, 'to') ?? ''
    const rule = requireRule(parts.type, type)
    const direction = resolveDirection(parts.type, rule, from, to, kindOf(parts, from), kindOf(parts, to))
    const condition = requireCondition(rule, options.condition, readString(edge, 'condition'))

    return (target) => {
      if (direction.swapped) swapEnds(edge)
      setIfChanged(edge, 'type', type)
      if (!rule.labelByConvention) setOptional(edge, 'label', undefined)
      if (type === 'dependency' && direction.toKind === 'enum') {
        ensureEnumAttribute(target, direction)
        const duplicate = edgesBetween(target, direction.from, direction.to, 'dependency').find(
          ([key]) => key !== edgeKey,
        )
        if (duplicate) {
          target.edges.delete(edgeKey)
          target.layout.delete(edgeKey)
          return duplicate[0]
        }
      }
      shapeEdge(target, edge, rule, direction, condition, edgeKey)
      return edgeKey
    }
  })
}

function swapEnds(edge: YRecord) {
  const from = readString(edge, 'from') ?? ''
  const to = readString(edge, 'to') ?? ''
  edge.set('from', to)
  edge.set('to', from)
  const fromMultiplicity = readString(edge, 'fromMultiplicity')
  const toMultiplicity = readString(edge, 'toMultiplicity')
  setOptional(edge, 'fromMultiplicity', toMultiplicity)
  setOptional(edge, 'toMultiplicity', fromMultiplicity)
}

/**
 * Swaps the ends of an edge (multiplicities follow their nodes). Refused when the reversed direction is illegal, not
 * canonical (use-case association) or when the edge is a dependency derived from an enum attribute.
 */
export function reverseEdge(doc: Y.Doc, diagramId: string, edgeKey: string): void {
  runCommand(doc, diagramId, undefined, (parts) => {
    const edge = requireEdge(parts, edgeKey)
    const from = readString(edge, 'from') ?? ''
    const to = readString(edge, 'to') ?? ''
    const rule = requireRule(parts.type, readString(edge, 'type') ?? '')
    const fromKind = kindOf(parts, from)
    const toKind = kindOf(parts, to)
    const legal = isEndpointPairAllowed(parts.type, rule.type, toKind, fromKind)
    const canonical = !rule.canonical || (rule.canonical[0] === toKind && rule.canonical[1] === fromKind)
    const derived = rule.type === 'dependency' && toKind === 'enum'
    if (!legal || !canonical || derived) {
      throw new DiagramError('relation-not-allowed', `${rule.type} ${fromKind} → ${toKind} cannot be reversed`)
    }
    return (target) => {
      swapEnds(edge)
      shapeEdge(
        target,
        edge,
        rule,
        { from: to, to: from, fromKind: toKind, toKind: fromKind, swapped: true },
        undefined,
        edgeKey,
      )
    }
  })
}

export type EdgePatch = {
  /** `null` or blank removes the label. */
  label?: string | null
  /** `null` or blank removes the multiplicity. */
  fromMultiplicity?: string | null
  toMultiplicity?: string | null
  /** Only for `extend`, where it must not be blank. */
  condition?: string
}

export function updateEdge(doc: Y.Doc, diagramId: string, edgeKey: string, patch: EdgePatch): void {
  runCommand(doc, diagramId, undefined, (parts) => {
    const edge = requireEdge(parts, edgeKey)
    const type = readString(edge, 'type')
    let condition: string | undefined
    if (patch.condition !== undefined) {
      if (type !== 'extend') throw new DiagramError('relation-not-allowed', 'only extend relations have a condition')
      condition = requireText(patch.condition, 'condition-required', 'condition')
    }
    const optional = (value: string | null | undefined) => (value === null ? null : value?.trim() || null)
    return () => {
      if (patch.label !== undefined) setOptional(edge, 'label', optional(patch.label))
      if (patch.fromMultiplicity !== undefined) setOptional(edge, 'fromMultiplicity', optional(patch.fromMultiplicity))
      if (patch.toMultiplicity !== undefined) setOptional(edge, 'toMultiplicity', optional(patch.toMultiplicity))
      if (condition !== undefined) setIfChanged(edge, 'condition', condition)
    }
  })
}
