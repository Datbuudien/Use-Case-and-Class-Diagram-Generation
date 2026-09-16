import type { LintError } from '../ir/lint'

export type DiagramErrorCode =
  | 'diagram-not-found'
  | 'wrong-diagram-type'
  | 'element-not-found'
  | 'member-not-found'
  | 'name-required'
  | 'type-required'
  | 'text-required'
  | 'condition-required'
  | 'relation-not-allowed'
  | 'invalid-ir'

/** Thrown by document commands; nothing has been written when it is thrown. */
export class DiagramError extends Error {
  readonly code: DiagramErrorCode
  /** Lint-style details for `invalid-ir` (schema errors, dangling references, duplicate ids). */
  readonly errors: readonly LintError[]

  constructor(code: DiagramErrorCode, message: string, errors: readonly LintError[] = []) {
    super(message)
    this.name = 'DiagramError'
    this.code = code
    this.errors = errors
  }
}
