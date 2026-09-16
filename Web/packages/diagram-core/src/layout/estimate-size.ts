import { formatAttribute, formatMethod, stereotypeOf } from '../format/class-lines'
import type { NodeSnapshot } from '../doc/snapshot'

export type Size = { w: number; h: number }
export type SizeOf = (node: NodeSnapshot) => Size

const CHAR_W = 7.2
const LINE_H = 18
const PAD = 12

/** Size estimate used when real DOM measurements are not available (collab service, first render). */
export function estimateSize(node: NodeSnapshot): Size {
  switch (node.nodeType) {
    case 'actor':
      return { w: Math.max(80, Math.ceil(node.name.length * CHAR_W)), h: 110 }
    case 'usecase':
      return { w: Math.min(260, Math.max(140, Math.ceil(node.name.length * CHAR_W + 48))), h: 64 }
    case 'classifier': {
      const lines = [
        stereotypeOf(node.kind),
        node.name,
        ...node.attributes.map((attribute) => formatAttribute(attribute).text),
        ...node.methods.map((method) => formatMethod(method).text),
        ...node.literals,
      ].filter((line): line is string => line !== undefined)
      const widest = Math.max(...lines.map((line) => line.length * CHAR_W + 2 * PAD))
      const compartments = node.kind === 'enum' ? 2 : 3
      return { w: Math.ceil(Math.min(420, Math.max(160, widest))), h: lines.length * LINE_H + compartments * PAD + 8 }
    }
    default:
      return { w: 160, h: 60 }
  }
}
