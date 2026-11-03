import type { LintError } from '@uml/diagram-core'
import { cn } from '@/shared/lib/utils'

/**
 * Surface shared by the boxed nodes (class, use case): the canvas palette from index.css, a soft shadow that lifts on
 * hover. Export drops the shadow with the other frame marks.
 */
export const NODE_SURFACE =
  'border border-[var(--uml-node-border)] bg-[var(--uml-node-bg)] text-foreground shadow-[var(--uml-node-shadow)] transition-shadow duration-200 hover:shadow-[var(--uml-node-shadow-hover)]'

/**
 * Selection and lint marks of a node box: selection is an outline with a halo in the `--uml-selection-*` colours of
 * the current mode, lint a red ring, so both can show at once. `uml-frame` lets an image export remove both (see
 * index.css).
 */
export const nodeFrame = (selected: boolean, problems: readonly LintError[]): string =>
  cn('uml-frame', selected && 'uml-selected', problems.length > 0 && 'ring-2 ring-destructive')

export const lintState = (problems: readonly LintError[]): 'error' | undefined =>
  problems.length > 0 ? 'error' : undefined
