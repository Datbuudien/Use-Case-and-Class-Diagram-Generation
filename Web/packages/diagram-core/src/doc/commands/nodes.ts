import * as Y from 'yjs'
import type { ActorKind, ClassifierKind } from '../../ir/constants'
import { attachMap, childMap, readString, setIfChanged, type DiagramParts, type YRecord } from '../doc-schema'
import { DiagramError } from '../errors'
import { newKey } from '../keys'
import { renameTypeReference, uniqueName } from '../naming'
import { readParams } from '../snapshot'
import {
  literalArray,
  namesOf,
  nextPosition,
  readLiteralValues,
  requireClassifier,
  requireNode,
  requireText,
  runCommand,
} from './context'

const USE_CASE_NAME_SPACE = ['actor', 'usecase'] as const

/** Where to place a new node (top-left, flow coordinates); written in the same transaction as the node. */
export type NodePlacement = { at?: { x: number; y: number } }

export type AddActorInput = NodePlacement & { name?: string; kind?: ActorKind }

export function addActor(doc: Y.Doc, diagramId: string, input: AddActorInput = {}): string {
  return runCommand(doc, diagramId, 'usecase', (parts) => {
    const name =
      input.name === undefined
        ? uniqueName(namesOf(parts, USE_CASE_NAME_SPACE), (n) => `Actor ${n}`)
        : requireText(input.name, 'name-required', 'actor name')
    return (target) => createNode(target, { nodeType: 'actor', name, kind: input.kind ?? 'primary' }, input.at)
  })
}

export type AddUseCaseInput = NodePlacement & { name?: string; description?: string }

/** A new use case is described by its name until the user writes a description (description must not be blank). */
export function addUseCase(doc: Y.Doc, diagramId: string, input: AddUseCaseInput = {}): string {
  return runCommand(doc, diagramId, 'usecase', (parts) => {
    const name =
      input.name === undefined
        ? uniqueName(namesOf(parts, USE_CASE_NAME_SPACE), (n) => `Use Case ${n}`)
        : requireText(input.name, 'name-required', 'use case name')
    const description =
      input.description === undefined ? name : requireText(input.description, 'text-required', 'description')
    return (target) => createNode(target, { nodeType: 'usecase', name, description }, input.at)
  })
}

export type AddClassifierInput = NodePlacement & { kind?: ClassifierKind; name?: string }

const DEFAULT_CLASSIFIER_NAME: Record<ClassifierKind, string> = { class: 'Class', interface: 'Interface', enum: 'Enum' }

/** New classifiers are lint-valid: interfaces are abstract, enums start with one literal. */
export function addClassifier(doc: Y.Doc, diagramId: string, input: AddClassifierInput = {}): string {
  return runCommand(doc, diagramId, 'class', (parts) => {
    const kind = input.kind ?? 'class'
    const name =
      input.name === undefined
        ? uniqueName(namesOf(parts, ['classifier']), (n) => `${DEFAULT_CLASSIFIER_NAME[kind]}${n}`)
        : requireText(input.name, 'name-required', 'class name')
    return (target) => {
      const key = createNode(target, { nodeType: 'classifier', name, kind, isAbstract: kind === 'interface' }, input.at)
      const node = target.nodes.get(key) as YRecord
      attachMap(node, 'attributes')
      attachMap(node, 'methods')
      node.set('literals', Y.Array.from(kind === 'enum' ? ['VALUE'] : []))
      return key
    }
  })
}

function createNode(parts: DiagramParts, fields: Record<string, string | boolean>, at: NodePlacement['at']): string {
  const key = newKey()
  const pos = nextPosition(parts.nodes)
  const node = attachMap(parts.nodes, key)
  for (const [field, value] of Object.entries(fields)) node.set(field, value)
  node.set('pos', pos)
  if (at && Number.isFinite(at.x) && Number.isFinite(at.y)) {
    const layout = attachMap(parts.layout, key)
    layout.set('x', Math.round(at.x))
    layout.set('y', Math.round(at.y))
  }
  return key
}

/** Renames any node. Renaming a classifier rewrites every type that references it (List<…> included). */
export function renameNode(doc: Y.Doc, diagramId: string, key: string, name: string): void {
  runCommand(doc, diagramId, undefined, (parts) => {
    const node = requireNode(parts, key)
    const trimmed = requireText(name, 'name-required', 'name')
    const previous = readString(node, 'name') ?? ''
    return (target) => {
      if (previous === trimmed) return
      node.set('name', trimmed)
      const nodeType = readString(node, 'nodeType')
      if (nodeType === 'usecase' && readString(node, 'description') === previous) node.set('description', trimmed)
      if (nodeType === 'classifier') renameTypeReferences(target, previous, trimmed)
    }
  })
}

function renameTypeReferences(parts: DiagramParts, from: string, to: string) {
  parts.nodes.forEach((node) => {
    childMap<YRecord>(node, 'attributes')?.forEach((attribute) => {
      const type = readString(attribute, 'type')
      if (type !== undefined) setIfChanged(attribute, 'type', renameTypeReference(type, from, to))
    })
    childMap<YRecord>(node, 'methods')?.forEach((method) => {
      const returnType = readString(method, 'returnType')
      if (returnType !== undefined) setIfChanged(method, 'returnType', renameTypeReference(returnType, from, to))
      const params = readParams(method.get('params'))
      const renamed = params.map((param) => ({ ...param, type: renameTypeReference(param.type, from, to) }))
      if (renamed.some((param, index) => param.type !== params[index]?.type)) {
        method.set(
          'params',
          renamed.map((param) =>
            param.isNullable
              ? { name: param.name, type: param.type, isNullable: true }
              : { name: param.name, type: param.type },
          ),
        )
      }
    })
  })
}

export function updateActor(doc: Y.Doc, diagramId: string, key: string, patch: { kind?: ActorKind }): void {
  runCommand(doc, diagramId, 'usecase', (parts) => {
    const node = requireActorOrUseCase(parts, key, 'actor')
    return () => {
      if (patch.kind !== undefined) setIfChanged(node, 'kind', patch.kind)
    }
  })
}

export function updateUseCase(doc: Y.Doc, diagramId: string, key: string, patch: { description?: string }): void {
  runCommand(doc, diagramId, 'usecase', (parts) => {
    const node = requireActorOrUseCase(parts, key, 'usecase')
    const description =
      patch.description === undefined ? undefined : requireText(patch.description, 'text-required', 'description')
    return () => {
      if (description !== undefined) setIfChanged(node, 'description', description)
    }
  })
}

function requireActorOrUseCase(parts: DiagramParts, key: string, nodeType: 'actor' | 'usecase'): YRecord {
  const node = requireNode(parts, key)
  if (readString(node, 'nodeType') !== nodeType)
    throw new DiagramError('element-not-found', `node ${key} is not a ${nodeType}`)
  return node
}

export type UpdateClassifierInput = { kind?: ClassifierKind; isAbstract?: boolean }

/**
 * Kind changes keep the shape lint expects where it costs no user data: interfaces become abstract, enums become
 * concrete with at least one literal, and leaving enum drops the literals. Members are never removed.
 */
export function updateClassifier(doc: Y.Doc, diagramId: string, key: string, patch: UpdateClassifierInput): void {
  runCommand(doc, diagramId, 'class', (parts) => {
    const node = requireClassifier(parts, key)
    const previousKind = readString(node, 'kind')
    return () => {
      if (patch.kind !== undefined && patch.kind !== previousKind) {
        node.set('kind', patch.kind)
        const literals = literalArray(node)
        if (patch.kind === 'interface') setIfChanged(node, 'isAbstract', true)
        if (patch.kind === 'enum') {
          setIfChanged(node, 'isAbstract', false)
          if (readLiteralValues(node).length === 0) literals.push(['VALUE'])
        } else if (literals.length > 0) {
          literals.delete(0, literals.length)
        }
      }
      if (patch.isAbstract !== undefined) setIfChanged(node, 'isAbstract', patch.isAbstract)
    }
  })
}

/**
 * Deletes nodes, edges and constraints in one step. Edges touching a deleted node, constraints targeting a deleted
 * element and layout entries go with them. The system boundary is never deleted. Returns every deleted key.
 */
export function deleteElements(doc: Y.Doc, diagramId: string, keys: readonly string[]): string[] {
  return runCommand(doc, diagramId, undefined, (parts) => {
    const nodeKeys = new Set(
      keys.filter((key) => {
        const node = parts.nodes.get(key)
        return node !== undefined && readString(node, 'nodeType') !== 'system'
      }),
    )
    const edgeKeys = new Set(keys.filter((key) => parts.edges.has(key)))
    parts.edges.forEach((edge, key) => {
      if (nodeKeys.has(readString(edge, 'from') ?? '') || nodeKeys.has(readString(edge, 'to') ?? '')) edgeKeys.add(key)
    })
    const constraintKeys = new Set(keys.filter((key) => parts.constraints.has(key)))
    parts.constraints.forEach((constraint, key) => {
      const target = readString(constraint, 'target') ?? ''
      if (nodeKeys.has(target) || edgeKeys.has(target)) constraintKeys.add(key)
    })
    return (target) => {
      for (const key of nodeKeys) {
        target.nodes.delete(key)
        target.layout.delete(key)
      }
      for (const key of edgeKeys) {
        target.edges.delete(key)
        // Where the relation was pinned (commands/anchors.ts).
        target.layout.delete(key)
      }
      for (const key of constraintKeys) target.constraints.delete(key)
      return [...nodeKeys, ...edgeKeys, ...constraintKeys]
    }
  })
}
