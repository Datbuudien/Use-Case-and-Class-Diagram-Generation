// Enum literals are stored in a Y.Array and addressed by value (lint forbids duplicates), never by index, so a
// concurrent insert by another client cannot redirect an edit to the wrong literal.
import type * as Y from 'yjs'
import { DiagramError } from '../errors'
import { uniqueWithSuffix } from '../naming'
import { literalArray, readLiteralValues, requireClassifier, requireText, runCommand } from './context'

/** Adds a literal (default `VALUE`, `VALUE2`, …) at the end. Returns the stored value. */
export function addLiteral(doc: Y.Doc, diagramId: string, classKey: string, value?: string): string {
  return runCommand(doc, diagramId, 'class', (parts) => {
    const node = requireClassifier(parts, classKey)
    const literal =
      value === undefined
        ? uniqueWithSuffix(readLiteralValues(node), 'VALUE')
        : requireText(value, 'name-required', 'literal')
    return () => {
      literalArray(node).push([literal])
      return literal
    }
  })
}

const requireLiteral = (values: readonly string[], value: string): number => {
  const index = values.indexOf(value)
  if (index < 0) throw new DiagramError('member-not-found', `literal ${value} not found`)
  return index
}

export function renameLiteral(doc: Y.Doc, diagramId: string, classKey: string, from: string, to: string): void {
  runCommand(doc, diagramId, 'class', (parts) => {
    const node = requireClassifier(parts, classKey)
    const renamed = requireText(to, 'name-required', 'literal')
    requireLiteral(readLiteralValues(node), from)
    return () => {
      if (renamed === from) return
      const literals = literalArray(node)
      const index = literals.toArray().indexOf(from)
      literals.delete(index, 1)
      literals.insert(index, [renamed])
    }
  })
}

export function deleteLiteral(doc: Y.Doc, diagramId: string, classKey: string, value: string): void {
  runCommand(doc, diagramId, 'class', (parts) => {
    const node = requireClassifier(parts, classKey)
    requireLiteral(readLiteralValues(node), value)
    return () => {
      const literals = literalArray(node)
      literals.delete(literals.toArray().indexOf(value), 1)
    }
  })
}

/** Moves a literal one place up (-1) or down (+1); does nothing at either end. */
export function moveLiteral(doc: Y.Doc, diagramId: string, classKey: string, value: string, offset: -1 | 1): void {
  runCommand(doc, diagramId, 'class', (parts) => {
    const node = requireClassifier(parts, classKey)
    const values = readLiteralValues(node)
    const index = requireLiteral(values, value)
    const target = index + offset
    return () => {
      if (target < 0 || target >= values.length) return
      const literals = literalArray(node)
      literals.delete(index, 1)
      literals.insert(target, [value])
    }
  })
}
