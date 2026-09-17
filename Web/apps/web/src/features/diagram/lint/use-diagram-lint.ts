import type { DiagramSnapshot } from '@uml/diagram-core'
import { useEffect, useState } from 'react'
import { EMPTY_REPORT, lintSnapshot, type LintReport } from './problem-map'

/** Quiet time after the last change before the diagram is linted again. */
export const LINT_DELAY_MS = 300

const reportOf = (snapshot: DiagramSnapshot | null) => (snapshot ? lintSnapshot(snapshot) : EMPTY_REPORT)

/**
 * Lint of the exported IR of a diagram. The first snapshot is linted at once (opening a diagram shows its problems
 * immediately); later snapshots are linted when edits pause for LINT_DELAY_MS.
 */
export function useDiagramLint(snapshot: DiagramSnapshot | null): LintReport {
  const [linted, setLinted] = useState(() => ({ snapshot, report: reportOf(snapshot) }))
  useEffect(() => {
    if (linted.snapshot === snapshot) return
    const timer = setTimeout(() => setLinted({ snapshot, report: reportOf(snapshot) }), LINT_DELAY_MS)
    return () => clearTimeout(timer)
  }, [snapshot, linted.snapshot])
  return linted.report
}
