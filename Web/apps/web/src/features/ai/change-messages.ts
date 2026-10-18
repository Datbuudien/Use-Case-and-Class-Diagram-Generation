// What the AI changed, in words, built here from the structured change set the collaboration service computed on
// apply: operation, kind and the element's own name — "Đã thêm class Payment". No model is ever asked to describe
// a change, so the sentence can never claim something the diagram does not show.
import { messages } from '@/messages/vi'
import type { Change } from './api'

export function changeMessage(change: Pick<Change, 'op' | 'kind' | 'name'>): string {
  const kind = messages.ai.kinds[change.kind]
  return change.name ? `${messages.ai.ops[change.op]} ${kind} ${change.name}` : `${messages.ai.ops[change.op]} ${kind}`
}
