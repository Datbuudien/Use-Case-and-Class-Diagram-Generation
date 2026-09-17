import type { LintError } from '@uml/diagram-core'
import { createContext, useContext } from 'react'
import { EMPTY_REPORT, type LintReport } from './problem-map'

const NO_ERRORS: readonly LintError[] = []

/** Latest lint report of the open diagram (derived data: never stored in the document or the editor store). */
export const LintContext = createContext<LintReport>(EMPTY_REPORT)

export const useLintReport = (): LintReport => useContext(LintContext)

/** Lint errors of one node or edge. */
export const useElementProblems = (key: string): readonly LintError[] =>
  useContext(LintContext).byKey.get(key) ?? NO_ERRORS
