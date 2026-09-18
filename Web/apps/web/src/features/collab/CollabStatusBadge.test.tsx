import { createUndoManager } from '@uml/diagram-core'
import { act, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import * as Y from 'yjs'
import { CollabStatusBadge } from './CollabStatusBadge'
import type { CollabState } from './collab-context'

const state = (values: Partial<CollabState>): CollabState => {
  const doc = new Y.Doc()
  return {
    doc,
    // Only its presence is read here; the badge says nothing about a document with no server behind it.
    provider: {} as CollabState['provider'],
    role: 'editor',
    status: 'connected',
    synced: true,
    unsynced: 0,
    authError: null,
    undo: createUndoManager(doc),
    ...values,
  }
}

describe('CollabStatusBadge', () => {
  beforeEach(() => vi.useFakeTimers({ shouldAdvanceTime: true }))
  afterEach(() => vi.useRealTimers())

  it('says the tab is connected', () => {
    render(<CollabStatusBadge state={state({})} />)
    expect(screen.getByText('Đã kết nối')).toBeInTheDocument()
    expect(screen.queryByTestId('collab-unsynced')).not.toBeInTheDocument()
  })

  it('warns when the connection is gone', () => {
    render(<CollabStatusBadge state={state({ status: 'disconnected' })} />)
    expect(screen.getByText('Mất kết nối')).toBeInTheDocument()
  })

  it('stays quiet about changes that are only in flight for a moment', () => {
    const view = render(<CollabStatusBadge state={state({ unsynced: 1 })} />)
    expect(screen.queryByTestId('collab-unsynced')).not.toBeInTheDocument()

    act(() => vi.advanceTimersByTime(400))
    view.rerender(<CollabStatusBadge state={state({ unsynced: 0 })} />)
    act(() => vi.advanceTimersByTime(2_000))
    expect(screen.queryByTestId('collab-unsynced')).not.toBeInTheDocument()
  })

  it('reports changes that stay unacknowledged', () => {
    render(<CollabStatusBadge state={state({ unsynced: 3 })} />)
    act(() => vi.advanceTimersByTime(1_000))
    expect(screen.getByTestId('collab-unsynced')).toHaveTextContent('3 thay đổi chưa đồng bộ')
  })

  it('clears the warning as soon as the server has acknowledged everything', () => {
    const view = render(<CollabStatusBadge state={state({ unsynced: 2 })} />)
    act(() => vi.advanceTimersByTime(1_000))
    expect(screen.getByTestId('collab-unsynced')).toBeInTheDocument()

    view.rerender(<CollabStatusBadge state={state({ unsynced: 0 })} />)
    expect(screen.queryByTestId('collab-unsynced')).not.toBeInTheDocument()
  })

  it('tells a viewer why the editor is inert, with no connection line in local mode', () => {
    render(<CollabStatusBadge state={state({ role: 'viewer', provider: null })} />)
    expect(screen.getByText('Chỉ xem')).toBeInTheDocument()
    expect(screen.queryByText('Đã kết nối')).not.toBeInTheDocument()
  })
})
