import { addUseCase, readDiagramSnapshot } from '@uml/diagram-core'
import { act, renderHook } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { docFromIr } from '@/test/diagram-fixtures'
import { LINT_DELAY_MS, useDiagramLint } from './use-diagram-lint'

const emptyUseCaseDiagram = {
  schemaVersion: '1.2',
  system: { name: 'Library' },
  actors: [],
  useCases: [],
  relations: [],
  constraints: [],
}

describe('useDiagramLint', () => {
  beforeEach(() => vi.useFakeTimers())
  afterEach(() => vi.useRealTimers())

  it('lints the first snapshot at once and later snapshots after a quiet period', () => {
    const { doc, diagramId } = docFromIr('usecase', emptyUseCaseDiagram)
    const { result, rerender } = renderHook(({ snapshot }) => useDiagramLint(snapshot), {
      initialProps: { snapshot: readDiagramSnapshot(doc, diagramId) },
    })
    expect(result.current.problems).toEqual([])

    addUseCase(doc, diagramId, { name: 'Borrow Book' })
    rerender({ snapshot: readDiagramSnapshot(doc, diagramId) })
    act(() => vi.advanceTimersByTime(LINT_DELAY_MS - 50))
    addUseCase(doc, diagramId, { name: 'Return Book' })
    rerender({ snapshot: readDiagramSnapshot(doc, diagramId) })
    act(() => vi.advanceTimersByTime(LINT_DELAY_MS - 50))
    // Every edit restarts the wait.
    expect(result.current.problems).toEqual([])

    act(() => vi.advanceTimersByTime(50))
    expect(result.current.problems.map((problem) => problem.error.code)).toEqual(['orphan-usecase', 'orphan-usecase'])
  })

  it('reports nothing for a diagram that no longer exists', () => {
    const { result } = renderHook(() => useDiagramLint(null))
    expect(result.current.problems).toEqual([])
  })
})
