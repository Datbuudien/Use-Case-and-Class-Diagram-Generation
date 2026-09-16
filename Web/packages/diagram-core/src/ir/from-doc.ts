// Yjs → IR. IR ids are generated here, in document order, and never stored. The output follows the canonical
// form of the dataset: models.py key order, optional booleans only when true, no nulls.
import type * as Y from 'yjs'
import { getDiagram } from '../doc/doc-schema'
import {
  snapshotOf,
  type AttributeSnapshot,
  type ClassifierNodeSnapshot,
  type ConstraintSnapshot,
  type DiagramSnapshot,
  type EdgeSnapshot,
  type MethodSnapshot,
} from '../doc/snapshot'
import { SCHEMA_VERSION } from './constants'
import type {
  Attribute,
  ClassDiagram,
  ClassRelation,
  Classifier,
  Constraint,
  Method,
  UseCaseDiagram,
  UseCaseRelation,
} from './schema'

export type IdToKey = Record<string, string>

export type ExportedDiagram =
  { type: 'usecase'; ir: UseCaseDiagram; idToKey: IdToKey } | { type: 'class'; ir: ClassDiagram; idToKey: IdToKey }

/** Reference to an element that no longer exists (concurrent delete): never matches an IR id, so lint reports it. */
export const missingReference = (key: string): string => `missing:${key}`

const numbering = (idToKey: IdToKey, keyToId: Map<string, string>) => (prefix: string, key: string, index: number) => {
  const id = `${prefix}${index + 1}`
  idToKey[id] = key
  keyToId.set(key, id)
  return id
}

const exportConstraints = (
  constraints: readonly ConstraintSnapshot[],
  resolve: (key: string) => string,
  assign: (prefix: string, key: string, index: number) => string,
): Constraint[] =>
  constraints.map((constraint, index) => ({
    id: assign('k', constraint.key, index),
    target: resolve(constraint.target),
    category: constraint.category,
    text: constraint.text,
  }))

function exportUseCase(snapshot: DiagramSnapshot): ExportedDiagram {
  const idToKey: IdToKey = {}
  const keyToId = new Map<string, string>()
  const assign = numbering(idToKey, keyToId)
  const resolve = (key: string) => keyToId.get(key) ?? missingReference(key)

  const system = snapshot.nodes.find((node) => node.nodeType === 'system')
  const actorKeys = new Set<string>()
  const useCaseKeys = new Set<string>()
  const actors: UseCaseDiagram['actors'] = []
  const useCases: UseCaseDiagram['useCases'] = []
  for (const node of snapshot.nodes) {
    if (node.nodeType === 'actor') {
      actors.push({ id: assign('a', node.key, actors.length), name: node.name, kind: node.kind })
      actorKeys.add(node.key)
    } else if (node.nodeType === 'usecase') {
      useCases.push({ id: assign('uc', node.key, useCases.length), name: node.name, description: node.description })
      useCaseKeys.add(node.key)
    }
  }

  const relations = snapshot.edges.map((edge, index): UseCaseRelation => {
    // Use-case associations are always written actor → use case (canonical form).
    const swap = edge.type === 'association' && useCaseKeys.has(edge.from) && actorKeys.has(edge.to)
    const relation: UseCaseRelation = {
      id: assign('r', edge.key, index),
      type: edge.type as UseCaseRelation['type'],
      from: resolve(swap ? edge.to : edge.from),
      to: resolve(swap ? edge.from : edge.to),
    }
    if (edge.condition !== undefined) relation.condition = edge.condition
    return relation
  })

  const ir: UseCaseDiagram = {
    schemaVersion: SCHEMA_VERSION,
    system: { name: system?.name ?? snapshot.name },
    actors,
    useCases,
    relations,
    constraints: exportConstraints(snapshot.constraints, resolve, assign),
  }
  return { type: 'usecase', ir, idToKey }
}

const exportAttribute = (attribute: AttributeSnapshot): Attribute => {
  const result: Attribute = { name: attribute.name, type: attribute.type, visibility: attribute.visibility }
  if (attribute.isStatic) result.isStatic = true
  if (attribute.isNullable) result.isNullable = true
  if (attribute.isDerived) result.isDerived = true
  if (attribute.defaultValue !== undefined) result.defaultValue = attribute.defaultValue
  return result
}

const exportMethod = (method: MethodSnapshot): Method => {
  const { name, returnType, visibility } = method
  const params = method.params.map((param) =>
    param.isNullable
      ? { name: param.name, type: param.type, isNullable: true }
      : { name: param.name, type: param.type },
  )
  return method.isStatic
    ? { name, returnType, visibility, isStatic: true, params }
    : { name, returnType, visibility, params }
}

const exportClassifier = (node: ClassifierNodeSnapshot, id: string): Classifier => {
  const result: Classifier = {
    id,
    name: node.name,
    kind: node.kind,
    isAbstract: node.isAbstract,
    attributes: node.attributes.map(exportAttribute),
    methods: node.methods.map(exportMethod),
  }
  // Literals belong to enums; stray literals on other kinds are kept so lint reports literals-misuse.
  if (node.kind === 'enum' || node.literals.length > 0) result.literals = [...node.literals]
  return result
}

const exportClassRelation = (edge: EdgeSnapshot, id: string, resolve: (key: string) => string): ClassRelation => {
  const relation: ClassRelation = {
    id,
    type: edge.type as ClassRelation['type'],
    from: resolve(edge.from),
    to: resolve(edge.to),
  }
  if (edge.fromMultiplicity !== undefined) relation.fromMultiplicity = edge.fromMultiplicity
  if (edge.toMultiplicity !== undefined) relation.toMultiplicity = edge.toMultiplicity
  if (edge.label !== undefined) relation.label = edge.label
  return relation
}

function exportClass(snapshot: DiagramSnapshot): ExportedDiagram {
  const idToKey: IdToKey = {}
  const keyToId = new Map<string, string>()
  const assign = numbering(idToKey, keyToId)
  const resolve = (key: string) => keyToId.get(key) ?? missingReference(key)

  const classifiers = snapshot.nodes.filter((node): node is ClassifierNodeSnapshot => node.nodeType === 'classifier')
  const classes = classifiers.map((node, index) => exportClassifier(node, assign('c', node.key, index)))
  const relations = snapshot.edges.map((edge, index) =>
    exportClassRelation(edge, assign('e', edge.key, index), resolve),
  )
  const ir: ClassDiagram = {
    schemaVersion: SCHEMA_VERSION,
    classes,
    relations,
    constraints: exportConstraints(snapshot.constraints, resolve, assign),
  }
  return { type: 'class', ir, idToKey }
}

/** Pure mapping, shared by the browser and the collab service. */
export const snapshotToIr = (snapshot: DiagramSnapshot): ExportedDiagram =>
  snapshot.type === 'usecase' ? exportUseCase(snapshot) : exportClass(snapshot)

export const exportDiagram = (doc: Y.Doc, diagramId: string): ExportedDiagram =>
  snapshotToIr(snapshotOf(getDiagram(doc, diagramId)))
