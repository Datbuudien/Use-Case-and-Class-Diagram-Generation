// Shared plumbing for commands: every command validates first (throwing DiagramError before any write), then runs
// its writes in ONE transaction with LOCAL_ORIGIN, followed by the enum ⇄ dependency reconciliation.
import * as Y from 'yjs'
import type { EndpointKind } from '../../ir/relation-rules'
import type { DiagramType } from '../../ir/lint'
import {
  attachMap,
  childMap,
  getDiagram,
  readString,
  type DiagramParts,
  type YCollection,
  type YRecord,
} from '../doc-schema'
import { reconcileEnumDependencies } from '../enum-sync'
import { DiagramError } from '../errors'
import { LOCAL_ORIGIN, positionAfter } from '../keys'

export function runCommand<T>(
  doc: Y.Doc,
  diagramId: string,
  expectedType: DiagramType | undefined,
  prepare: (parts: DiagramParts) => (parts: DiagramParts) => T,
): T {
  const parts = getDiagram(doc, diagramId, expectedType)
  const write = prepare(parts)
  let result: T | undefined
  doc.transact(() => {
    result = write(parts)
    reconcileEnumDependencies(parts)
  }, LOCAL_ORIGIN)
  return result as T
}

export const requireText = (
  value: string,
  code: 'name-required' | 'type-required' | 'text-required' | 'condition-required',
  what: string,
) => {
  const trimmed = value.trim()
  if (!trimmed) throw new DiagramError(code, `${what} must not be blank`)
  return trimmed
}

export function requireNode(parts: DiagramParts, key: string): YRecord {
  const node = parts.nodes.get(key)
  if (!node) throw new DiagramError('element-not-found', `node ${key} not found`)
  return node
}

export function requireClassifier(parts: DiagramParts, key: string): YRecord {
  const node = requireNode(parts, key)
  if (readString(node, 'nodeType') !== 'classifier') {
    throw new DiagramError('element-not-found', `node ${key} is not a classifier`)
  }
  return node
}

export function requireEdge(parts: DiagramParts, key: string): YRecord {
  const edge = parts.edges.get(key)
  if (!edge) throw new DiagramError('element-not-found', `edge ${key} not found`)
  return edge
}

/** Kind of a node as used by RELATION_RULES; the system boundary cannot be connected. */
export function endpointKind(node: YRecord | undefined): EndpointKind | undefined {
  if (!node) return undefined
  const nodeType = readString(node, 'nodeType')
  if (nodeType === 'actor' || nodeType === 'usecase') return nodeType
  if (nodeType !== 'classifier') return undefined
  const kind = readString(node, 'kind')
  return kind === 'class' || kind === 'interface' || kind === 'enum' ? kind : undefined
}

export const positionsOf = (collection: YCollection): string[] => {
  const positions: string[] = []
  collection.forEach((item) => positions.push(readString(item, 'pos') ?? ''))
  return positions
}

export const nextPosition = (collection: YCollection): string => positionAfter(positionsOf(collection))

export const namesOf = (parts: DiagramParts, nodeTypes: readonly string[]): string[] => {
  const names: string[] = []
  parts.nodes.forEach((node) => {
    if (nodeTypes.includes(readString(node, 'nodeType') ?? '')) names.push(readString(node, 'name') ?? '')
  })
  return names
}

/** Member collection of a classifier, created when missing (only call inside a transaction). */
export const memberCollection = (node: YRecord, list: 'attributes' | 'methods'): YCollection =>
  childMap<YRecord>(node, list) ?? attachMap<YRecord>(node, list)

/** Literal array of a classifier, created when missing (only call inside a transaction). */
export function literalArray(node: YRecord): Y.Array<string> {
  const existing = node.get('literals')
  if (existing instanceof Y.Array) return existing as Y.Array<string>
  const created = new Y.Array<string>()
  node.set('literals', created)
  return created
}

export const readLiteralValues = (node: YRecord): string[] => {
  const existing = node.get('literals')
  return existing instanceof Y.Array ? existing.toArray().filter((v): v is string => typeof v === 'string') : []
}

export const memberNames = (node: YRecord, list: 'attributes' | 'methods'): string[] => {
  const names: string[] = []
  childMap<YRecord>(node, list)?.forEach((member) => names.push(readString(member, 'name') ?? ''))
  return names
}
