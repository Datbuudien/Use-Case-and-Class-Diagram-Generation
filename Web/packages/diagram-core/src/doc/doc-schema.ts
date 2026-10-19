// Accessors for the shared Y.Doc (one document per project). Layout of the document:
//   meta        { schemaVersion, createdAt }
//   diagrams    diagramId → { meta {type, name, pos}, nodes, edges, constraints, layout }
//   aiBatches   batchId → { at, userId, jobId, diagramId, nodeKeys, edgeKeys, changeSet }  (written by the collab
//               service; the keys are what the apply added or changed, the change set also tells what it deleted)
// Components never touch these Y types directly: they call the commands in ./commands.
import * as Y from 'yjs'
import { SCHEMA_VERSION } from '../ir/constants'
import type { DiagramType } from '../ir/lint'
import { DiagramError } from './errors'
import { comparePositioned, LOCAL_ORIGIN, newKey, positionAfter } from './keys'

export type YRecord = Y.Map<unknown>
export type YCollection = Y.Map<YRecord>

export type DiagramParts = {
  id: string
  type: DiagramType
  map: YRecord
  meta: YRecord
  nodes: YCollection
  edges: YCollection
  constraints: YCollection
  layout: YCollection
}

export type DiagramInfo = { id: string; type: DiagramType; name: string; pos: string }

const COLLECTIONS = ['nodes', 'edges', 'constraints', 'layout'] as const

export const getDocMeta = (doc: Y.Doc): YRecord => doc.getMap<unknown>('meta')
export const getDiagrams = (doc: Y.Doc): YCollection => doc.getMap<YRecord>('diagrams')
export const getAiBatches = (doc: Y.Doc): YCollection => doc.getMap<YRecord>('aiBatches')

export const readString = (map: YRecord, field: string): string | undefined => {
  const value = map.get(field)
  return typeof value === 'string' ? value : undefined
}

export const readNumber = (map: YRecord, field: string): number | undefined => {
  const value = map.get(field)
  return typeof value === 'number' && Number.isFinite(value) ? value : undefined
}

export const readFlag = (map: YRecord, field: string): boolean => map.get(field) === true

/** Returns the nested Y.Map stored under `field`, if any. */
export const childMap = <T>(map: YRecord, field: string): Y.Map<T> | undefined => {
  const value = map.get(field)
  return value instanceof Y.Map ? (value as Y.Map<T>) : undefined
}

/** Creates an empty Y.Map under `field` of an attached map and returns it (attached, so it can be read back). */
export const attachMap = <T = unknown>(
  parent: Y.Map<never> | Y.Map<unknown> | YCollection,
  field: string,
): Y.Map<T> => {
  const created = new Y.Map<T>()
  ;(parent as Y.Map<unknown>).set(field, created)
  return created
}

/** Canonical storage: optional booleans exist only when true, optional strings only when set. */
export function setOptional(map: YRecord, field: string, value: string | boolean | null | undefined): void {
  if (value === undefined || value === null || value === false) {
    if (map.has(field)) map.delete(field)
  } else if (map.get(field) !== value) {
    map.set(field, value)
  }
}

export function setIfChanged(map: YRecord, field: string, value: string | number | boolean): void {
  if (map.get(field) !== value) map.set(field, value)
}

/** Idempotent: safe to call from every client when a document is opened. */
export function initDoc(doc: Y.Doc, origin: unknown = LOCAL_ORIGIN): void {
  const meta = getDocMeta(doc)
  if (meta.has('schemaVersion')) return
  doc.transact(() => {
    meta.set('schemaVersion', SCHEMA_VERSION)
    meta.set('createdAt', new Date().toISOString())
  }, origin)
}

const toParts = (id: string, map: YRecord): DiagramParts | undefined => {
  const meta = childMap<unknown>(map, 'meta')
  const type = meta && readString(meta, 'type')
  const nodes = childMap<YRecord>(map, 'nodes')
  const edges = childMap<YRecord>(map, 'edges')
  const constraints = childMap<YRecord>(map, 'constraints')
  const layout = childMap<YRecord>(map, 'layout')
  if (!meta || (type !== 'usecase' && type !== 'class') || !nodes || !edges || !constraints || !layout) return undefined
  return { id, type, map, meta, nodes, edges, constraints, layout }
}

export function findDiagram(doc: Y.Doc, diagramId: string): DiagramParts | undefined {
  const map = getDiagrams(doc).get(diagramId)
  return map ? toParts(diagramId, map) : undefined
}

export function getDiagram(doc: Y.Doc, diagramId: string, expectedType?: DiagramType): DiagramParts {
  const parts = findDiagram(doc, diagramId)
  if (!parts) throw new DiagramError('diagram-not-found', `diagram ${diagramId} not found`)
  if (expectedType && parts.type !== expectedType) {
    throw new DiagramError('wrong-diagram-type', `diagram ${diagramId} is a ${parts.type} diagram, not ${expectedType}`)
  }
  return parts
}

export function listDiagrams(doc: Y.Doc): DiagramInfo[] {
  const result: DiagramInfo[] = []
  getDiagrams(doc).forEach((map, id) => {
    const parts = toParts(id, map)
    if (!parts) return
    result.push({
      id,
      type: parts.type,
      name: readString(parts.meta, 'name') ?? '',
      pos: readString(parts.meta, 'pos') ?? '',
    })
  })
  return result.sort((a, b) => comparePositioned({ key: a.id, pos: a.pos }, { key: b.id, pos: b.pos }))
}

export type CreateDiagramInput = { type: DiagramType; name: string; systemName?: string }

/** Creates an empty diagram tab; a use case diagram starts with its system boundary node. */
export function createDiagram(doc: Y.Doc, input: CreateDiagramInput, origin: unknown = LOCAL_ORIGIN): string {
  const name = input.name.trim()
  if (!name) throw new DiagramError('name-required', 'diagram name must not be blank')
  const id = newKey()
  const pos = positionAfter(listDiagrams(doc).map((diagram) => diagram.pos))
  doc.transact(() => {
    // Attach every Y type before filling it: a detached Y.Map cannot be read back.
    const map = attachMap(getDiagrams(doc), id)
    const meta = attachMap(map, 'meta')
    meta.set('type', input.type)
    meta.set('name', name)
    meta.set('pos', pos)
    const collections = Object.fromEntries(COLLECTIONS.map((field) => [field, attachMap(map, field)]))
    if (input.type === 'usecase' && collections.nodes) {
      const system = attachMap(collections.nodes, newKey())
      system.set('nodeType', 'system')
      system.set('name', input.systemName?.trim() || name)
      system.set('pos', positionAfter([]))
    }
  }, origin)
  return id
}

export function renameDiagram(doc: Y.Doc, diagramId: string, name: string, origin: unknown = LOCAL_ORIGIN): void {
  const trimmed = name.trim()
  if (!trimmed) throw new DiagramError('name-required', 'diagram name must not be blank')
  const { meta } = getDiagram(doc, diagramId)
  doc.transact(() => setIfChanged(meta, 'name', trimmed), origin)
}

export function deleteDiagram(doc: Y.Doc, diagramId: string, origin: unknown = LOCAL_ORIGIN): void {
  getDiagram(doc, diagramId)
  doc.transact(() => getDiagrams(doc).delete(diagramId), origin)
}
