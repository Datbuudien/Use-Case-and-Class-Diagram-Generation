import { describe, expect, it } from 'vitest'
import { edgeStroke } from './edge-style'

describe('edgeStroke', () => {
  it('draws a plain relation in the relation colour', () => {
    expect(edgeStroke({ selected: false, hasProblems: false })).toEqual({
      stroke: 'var(--uml-edge-stroke)',
      strokeWidth: 'var(--uml-edge-width)',
    })
  })

  it('recolours and thickens a selected relation', () => {
    expect(edgeStroke({ selected: true, hasProblems: false })).toEqual({
      stroke: 'var(--uml-selection)',
      strokeWidth: 'var(--uml-selection-edge-width)',
    })
  })

  it('lets the own selection win over every other mark', () => {
    const marks = { peerColor: '#e91e63', aiTouched: true, hasProblems: true }
    expect(edgeStroke({ ...marks, selected: true }).stroke).toBe('var(--uml-selection)')
    expect(edgeStroke({ ...marks, selected: false }).stroke).toBe('var(--uml-collab-stroke, #e91e63)')
  })

  it('draws the AI mark in its own colour, not the selection one', () => {
    expect(edgeStroke({ selected: false, aiTouched: true, hasProblems: true })).toEqual({
      stroke: 'var(--uml-collab-stroke, var(--uml-ai-highlight))',
      strokeWidth: 'var(--uml-edge-selected-width)',
    })
  })

  it('falls back to the lint colour', () => {
    expect(edgeStroke({ selected: false, hasProblems: true }).stroke).toBe('var(--uml-edge-lint-stroke)')
  })
})
