import type * as Y from 'yjs'
import type { ConstraintCategory } from '../../ir/constants'
import { attachMap, readString, setIfChanged, type DiagramParts } from '../doc-schema'
import { DiagramError } from '../errors'
import { newKey } from '../keys'
import { nextPosition, requireText, runCommand } from './context'

export type ConstraintInput = { target: string; category: ConstraintCategory; text: string }

/** A constraint targets an actor, use case, classifier or relation of the same diagram — never the system boundary. */
function requireTarget(parts: DiagramParts, key: string) {
  const node = parts.nodes.get(key)
  const valid = node ? readString(node, 'nodeType') !== 'system' : parts.edges.has(key)
  if (!valid) throw new DiagramError('element-not-found', `constraint target ${key} not found`)
}

export function addConstraint(doc: Y.Doc, diagramId: string, input: ConstraintInput): string {
  return runCommand(doc, diagramId, undefined, (parts) => {
    requireTarget(parts, input.target)
    const text = requireText(input.text, 'text-required', 'constraint text')
    return (target) => {
      const key = newKey()
      const pos = nextPosition(target.constraints)
      const constraint = attachMap(target.constraints, key)
      constraint.set('target', input.target)
      constraint.set('category', input.category)
      constraint.set('text', text)
      constraint.set('pos', pos)
      return key
    }
  })
}

export function updateConstraint(doc: Y.Doc, diagramId: string, key: string, patch: Partial<ConstraintInput>): void {
  runCommand(doc, diagramId, undefined, (parts) => {
    const constraint = parts.constraints.get(key)
    if (!constraint) throw new DiagramError('element-not-found', `constraint ${key} not found`)
    if (patch.target !== undefined) requireTarget(parts, patch.target)
    const text = patch.text === undefined ? undefined : requireText(patch.text, 'text-required', 'constraint text')
    return () => {
      if (patch.target !== undefined) setIfChanged(constraint, 'target', patch.target)
      if (patch.category !== undefined) setIfChanged(constraint, 'category', patch.category)
      if (text !== undefined) setIfChanged(constraint, 'text', text)
    }
  })
}
