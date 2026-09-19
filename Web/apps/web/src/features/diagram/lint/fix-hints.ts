// What to do about a lint error, in one sentence per rule of the linter.
//
// The rules themselves belong to Codex (`ml/schema/uml_schema/lint.py`, ported in `packages/diagram-core/src/ir/lint.ts`);
// this file only says how the editor fixes each of them. Two rules fire for more than one reason and the fix differs
// per reason, so they are told apart by the error the linter produced, never by re-implementing the rule.
import type { LintError } from '@uml/diagram-core'
import { messages } from '@/messages/vi'

type HintKey = keyof typeof messages.lint.hints

const hints = messages.lint.hints

/** `naming` covers three checks; the message of the error is what says which one failed. */
function namingHint(error: LintError): HintKey {
  if (error.message.includes('literal')) return 'namingLiteral'
  return error.message.includes('static') ? 'namingStatic' : 'namingAttribute'
}

/** `enum-dependency` is reported both from an attribute and from a relation, and each is fixed at its own end. */
const enumDependencyHint = (error: LintError): HintKey =>
  error.path.includes('.attributes[') ? 'enumDependencyAttribute' : 'enumDependencyRelation'

/**
 * How to fix one lint error, or null for a rule this build does not know — a new rule from Codex still shows its
 * code, path and message, it just comes without advice.
 */
export function fixHintFor(error: LintError): string | null {
  if (error.code === 'naming') return hints[namingHint(error)]
  if (error.code === 'enum-dependency') return hints[enumDependencyHint(error)]
  return Object.hasOwn(hints, error.code) ? hints[error.code as HintKey] : null
}
