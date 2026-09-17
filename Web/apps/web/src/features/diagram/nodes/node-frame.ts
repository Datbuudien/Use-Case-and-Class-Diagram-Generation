import type { LintError } from '@uml/diagram-core'
import { cn } from '@/shared/lib/utils'

/**
 * Selection and lint marks of a node box: selection is an outline and lint a red ring, so both can show at once.
 * `uml-frame` lets an image export remove both (see index.css).
 */
export const nodeFrame = (selected: boolean, problems: readonly LintError[]): string =>
  cn(
    'uml-frame',
    selected && 'outline-2 outline-offset-2 outline-ring',
    problems.length > 0 && 'ring-2 ring-destructive',
  )

export const lintState = (problems: readonly LintError[]): 'error' | undefined =>
  problems.length > 0 ? 'error' : undefined
