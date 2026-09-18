import { attachMap, getAiBatches } from '@uml/diagram-core'
import { act, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import * as Y from 'yjs'
import { AiHighlightProvider } from './AiHighlightProvider'
import { HIGHLIGHT_MS, useAiHighlight } from './ai-highlight-context'

/** Writes a batch the way the collaboration service does (KI-002): plain fields in the `aiBatches` map. */
function writeBatch(doc: Y.Doc, id: string, batch: { at: string; nodeKeys?: string[]; edgeKeys?: string[] }) {
  doc.transact(() => {
    const record = attachMap(getAiBatches(doc), id)
    record.set('at', batch.at)
    record.set('jobId', 'job-1')
    record.set('diagramId', 'd1')
    record.set('nodeKeys', batch.nodeKeys ?? [])
    record.set('edgeKeys', batch.edgeKeys ?? [])
  }, 'remote')
}

function renderHighlight(doc: Y.Doc) {
  function Probe() {
    const keys = useAiHighlight()
    return <span data-testid="highlighted">{[...keys].sort().join(',')}</span>
  }
  render(
    <AiHighlightProvider doc={doc}>
      <Probe />
    </AiHighlightProvider>,
  )
  return () => screen.getByTestId('highlighted').textContent
}

describe('AiHighlightProvider', () => {
  beforeEach(() => vi.useFakeTimers({ shouldAdvanceTime: true }))
  afterEach(() => vi.useRealTimers())

  it('marks the elements of a new batch and clears them after eight seconds', () => {
    const doc = new Y.Doc()
    const highlighted = renderHighlight(doc)
    expect(highlighted()).toBe('')

    act(() => writeBatch(doc, 'b1', { at: new Date().toISOString(), nodeKeys: ['n1', 'n2'], edgeKeys: ['e1'] }))
    expect(highlighted()).toBe('e1,n1,n2')

    act(() => vi.advanceTimersByTime(HIGHLIGHT_MS - 100))
    expect(highlighted()).toBe('e1,n1,n2')

    act(() => vi.advanceTimersByTime(200))
    expect(highlighted()).toBe('')
  })

  it('keeps each batch for its own eight seconds', () => {
    const doc = new Y.Doc()
    const highlighted = renderHighlight(doc)

    act(() => writeBatch(doc, 'b1', { at: new Date().toISOString(), nodeKeys: ['n1'] }))
    act(() => vi.advanceTimersByTime(HIGHLIGHT_MS / 2))
    act(() => writeBatch(doc, 'b2', { at: new Date().toISOString(), nodeKeys: ['n2'] }))
    expect(highlighted()).toBe('n1,n2')

    act(() => vi.advanceTimersByTime(HIGHLIGHT_MS / 2 + 100))
    expect(highlighted()).toBe('n2')
  })

  it('ignores batches that were written long before the document was opened', () => {
    const doc = new Y.Doc()
    const highlighted = renderHighlight(doc)

    act(() => writeBatch(doc, 'old', { at: new Date(Date.now() - 10 * 60_000).toISOString(), nodeKeys: ['n1'] }))
    expect(highlighted()).toBe('')
  })

  it('ignores a record that is not a usable batch', () => {
    const doc = new Y.Doc()
    const highlighted = renderHighlight(doc)

    act(() =>
      doc.transact(() => {
        const record = attachMap(getAiBatches(doc), 'broken')
        record.set('nodeKeys', ['n1'])
      }, 'remote'),
    )
    expect(highlighted()).toBe('')
  })

  it('stops its timers when the editor is closed', () => {
    const doc = new Y.Doc()
    function Probe() {
      useAiHighlight()
      return null
    }
    const view = render(
      <AiHighlightProvider doc={doc}>
        <Probe />
      </AiHighlightProvider>,
    )
    act(() => writeBatch(doc, 'b1', { at: new Date().toISOString(), nodeKeys: ['n1'] }))
    view.unmount()
    // A timer left running would try to update an unmounted tree.
    expect(() => act(() => vi.advanceTimersByTime(HIGHLIGHT_MS * 2))).not.toThrow()
  })
})
