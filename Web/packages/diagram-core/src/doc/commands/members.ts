import type * as Y from 'yjs'
import type { Visibility } from '../../ir/constants'
import { attachMap, childMap, readString, setIfChanged, setOptional, type YRecord } from '../doc-schema'
import { DiagramError } from '../errors'
import { newKey, positionsAfterMove, sortPositioned } from '../keys'
import { uniqueName } from '../naming'
import { memberCollection, memberNames, nextPosition, requireClassifier, requireText, runCommand } from './context'

export type MemberList = 'attributes' | 'methods'

export type AttributeInput = {
  name?: string
  type?: string
  visibility?: Visibility
  isStatic?: boolean
  isNullable?: boolean
  isDerived?: boolean
  /** `null` removes the default value. */
  defaultValue?: string | null
}

export type ParamInput = { name: string; type: string; isNullable?: boolean }

export type MethodInput = {
  name?: string
  returnType?: string
  visibility?: Visibility
  isStatic?: boolean
  params?: readonly ParamInput[]
}

const cleanParams = (params: readonly ParamInput[]) =>
  params.map((param) => {
    const name = requireText(param.name, 'name-required', 'parameter name')
    const type = requireText(param.type, 'type-required', 'parameter type')
    return param.isNullable ? { name, type, isNullable: true } : { name, type }
  })

function requireMember(node: YRecord, list: MemberList, memberKey: string): YRecord {
  const member = childMap<YRecord>(node, list)?.get(memberKey)
  if (!member) throw new DiagramError('member-not-found', `${list} member ${memberKey} not found`)
  return member
}

function writeAttribute(member: YRecord, input: AttributeInput) {
  if (input.name !== undefined) setIfChanged(member, 'name', input.name.trim())
  if (input.type !== undefined) setIfChanged(member, 'type', input.type.trim())
  if (input.visibility !== undefined) setIfChanged(member, 'visibility', input.visibility)
  if (input.isStatic !== undefined) setOptional(member, 'isStatic', input.isStatic)
  if (input.isNullable !== undefined) setOptional(member, 'isNullable', input.isNullable)
  if (input.isDerived !== undefined) setOptional(member, 'isDerived', input.isDerived)
  if (input.defaultValue !== undefined) setOptional(member, 'defaultValue', input.defaultValue)
}

const validateAttribute = (input: AttributeInput) => {
  if (input.name !== undefined) requireText(input.name, 'name-required', 'attribute name')
  if (input.type !== undefined) requireText(input.type, 'type-required', 'attribute type')
}

/** Adds an attribute (default `attributeN: String`, private). Returns its member key. */
export function addAttribute(doc: Y.Doc, diagramId: string, classKey: string, input: AttributeInput = {}): string {
  return runCommand(doc, diagramId, 'class', (parts) => {
    const node = requireClassifier(parts, classKey)
    validateAttribute(input)
    const name = input.name ?? uniqueName(memberNames(node, 'attributes'), (n) => `attribute${n}`)
    return () => {
      const collection = memberCollection(node, 'attributes')
      const key = newKey()
      const pos = nextPosition(collection)
      const member = attachMap(collection, key)
      member.set('name', name.trim())
      member.set('type', input.type?.trim() ?? 'String')
      member.set('visibility', input.visibility ?? 'private')
      member.set('pos', pos)
      writeAttribute(member, { ...input, name: undefined, type: undefined, visibility: undefined })
      return key
    }
  })
}

export function updateAttribute(
  doc: Y.Doc,
  diagramId: string,
  classKey: string,
  memberKey: string,
  patch: AttributeInput,
): void {
  runCommand(doc, diagramId, 'class', (parts) => {
    const member = requireMember(requireClassifier(parts, classKey), 'attributes', memberKey)
    validateAttribute(patch)
    return () => writeAttribute(member, patch)
  })
}

function writeMethod(member: YRecord, input: MethodInput) {
  if (input.name !== undefined) setIfChanged(member, 'name', input.name.trim())
  if (input.returnType !== undefined) setIfChanged(member, 'returnType', input.returnType.trim())
  if (input.visibility !== undefined) setIfChanged(member, 'visibility', input.visibility)
  if (input.isStatic !== undefined) setOptional(member, 'isStatic', input.isStatic)
  if (input.params !== undefined) {
    const params = cleanParams(input.params)
    if (JSON.stringify(member.get('params') ?? null) !== JSON.stringify(params)) member.set('params', params)
  }
}

const validateMethod = (input: MethodInput) => {
  if (input.name !== undefined) requireText(input.name, 'name-required', 'method name')
  if (input.returnType !== undefined) requireText(input.returnType, 'type-required', 'return type')
  if (input.params !== undefined) cleanParams(input.params)
}

/** Adds a method (default `methodN(): void`, public). Returns its member key. */
export function addMethod(doc: Y.Doc, diagramId: string, classKey: string, input: MethodInput = {}): string {
  return runCommand(doc, diagramId, 'class', (parts) => {
    const node = requireClassifier(parts, classKey)
    validateMethod(input)
    const name = input.name ?? uniqueName(memberNames(node, 'methods'), (n) => `method${n}`)
    return () => {
      const collection = memberCollection(node, 'methods')
      const key = newKey()
      const pos = nextPosition(collection)
      const member = attachMap(collection, key)
      member.set('name', name.trim())
      member.set('returnType', input.returnType?.trim() ?? 'void')
      member.set('visibility', input.visibility ?? 'public')
      member.set('params', cleanParams(input.params ?? []))
      member.set('pos', pos)
      writeMethod(member, { isStatic: input.isStatic })
      return key
    }
  })
}

export function updateMethod(
  doc: Y.Doc,
  diagramId: string,
  classKey: string,
  memberKey: string,
  patch: MethodInput,
): void {
  runCommand(doc, diagramId, 'class', (parts) => {
    const member = requireMember(requireClassifier(parts, classKey), 'methods', memberKey)
    validateMethod(patch)
    return () => writeMethod(member, patch)
  })
}

export function deleteMember(
  doc: Y.Doc,
  diagramId: string,
  classKey: string,
  list: MemberList,
  memberKey: string,
): void {
  runCommand(doc, diagramId, 'class', (parts) => {
    const node = requireClassifier(parts, classKey)
    requireMember(node, list, memberKey)
    return () => memberCollection(node, list).delete(memberKey)
  })
}

/** Moves a member one place up (-1) or down (+1); does nothing at either end. */
export function moveMember(
  doc: Y.Doc,
  diagramId: string,
  classKey: string,
  list: MemberList,
  memberKey: string,
  offset: -1 | 1,
): void {
  runCommand(doc, diagramId, 'class', (parts) => {
    const node = requireClassifier(parts, classKey)
    requireMember(node, list, memberKey)
    const ordered = sortPositioned(
      [...(childMap<YRecord>(node, list)?.entries() ?? [])].map(([key, member]) => ({
        key,
        pos: readString(member, 'pos') ?? '',
      })),
    )
    const index = ordered.findIndex((item) => item.key === memberKey)
    const positions = positionsAfterMove(ordered, index, index + offset)
    return () => {
      const collection = memberCollection(node, list)
      for (const [key, pos] of positions) collection.get(key)?.set('pos', pos)
    }
  })
}
