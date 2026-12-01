// What the AI changed, in words, built here from the structured change set the collaboration service computed on
// apply: operation, kind and the element's own name — "Đã thêm class Payment". No model is ever asked to describe
// a change, so the sentence can never claim something the diagram does not show.
import { messages } from '@/messages'
import type { Change } from './api'

export function changeMessage(change: Pick<Change, 'op' | 'kind' | 'name'>): string {
  const kind = messages.ai.kinds[change.kind]
  return change.name ? `${messages.ai.ops[change.op]} ${kind} ${change.name}` : `${messages.ai.ops[change.op]} ${kind}`
}

/** One line of a change list: a change, or several relation changes told as one. */
export type ChangeRow = {
  key: string
  op: Change['op']
  kind: Change['kind']
  diagram: Change['diagram']
  /** The IR ids the row stands for, in change-set order. */
  refs: string[]
  text: string
}

/**
 * The lines to show for a change set, in its order. A relation's only name is its type ("association"), so a run of
 * relation changes with the same operation on the same diagram is one line — "Đã thêm 3 quan hệ" — instead of three
 * that say the same thing. Every other change keeps a line of its own.
 */
export function changeRows(changes: readonly Change[]): ChangeRow[] {
  const rows: ChangeRow[] = []
  changes.forEach((change, index) => {
    const last = rows.at(-1)
    if (
      change.kind === 'relation' &&
      last?.kind === 'relation' &&
      last.op === change.op &&
      last.diagram === change.diagram
    ) {
      last.refs.push(change.ref)
      last.text = `${messages.ai.ops[change.op]} ${messages.ai.relationCount(last.refs.length)}`
      return
    }
    rows.push({
      key: `${change.diagramId}:${change.ref}:${change.op}:${index}`,
      op: change.op,
      kind: change.kind,
      diagram: change.diagram,
      refs: [change.ref],
      text: changeMessage(change),
    })
  })
  return rows
}
