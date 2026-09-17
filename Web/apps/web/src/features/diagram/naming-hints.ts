// Naming conventions checked by lint, shown as warnings while typing. Only a blank name blocks a change.
import { CAMEL, PASCAL, UPPER } from '@uml/diagram-core'
import { messages } from '@/messages/vi'

export type NameRole = 'classifier' | 'attribute' | 'staticAttribute' | 'method' | 'param' | 'literal' | 'free'

const RULES: Record<Exclude<NameRole, 'free'>, { pattern: RegExp; hint: string }> = {
  classifier: { pattern: PASCAL, hint: messages.naming.pascal },
  attribute: { pattern: CAMEL, hint: messages.naming.camel },
  staticAttribute: { pattern: UPPER, hint: messages.naming.upper },
  method: { pattern: CAMEL, hint: messages.naming.camel },
  param: { pattern: CAMEL, hint: messages.naming.camel },
  literal: { pattern: UPPER, hint: messages.naming.upper },
}

export const isBlank = (value: string): boolean => value.trim().length === 0

/** Warning for a name that breaks the convention of its role, or null when it is fine (or blank). */
export function namingHint(role: NameRole, value: string): string | null {
  if (role === 'free' || isBlank(value)) return null
  const rule = RULES[role]
  return rule.pattern.test(value.trim()) ? null : rule.hint
}
