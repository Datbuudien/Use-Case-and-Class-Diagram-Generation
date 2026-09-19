import { createUndoManager } from '@uml/diagram-core'
import { act, render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import * as Y from 'yjs'
import { messages } from '@/messages/vi'
import type { CollabState, CollabStatus } from './collab-context'
import { ReconnectBanner } from './ReconnectBanner'

const connect = vi.fn()

function state(status: CollabStatus, { remote = true } = {}): CollabState {
  const doc = new Y.Doc()
  return {
    doc,
    provider: remote ? ({ connect } as unknown as CollabState['provider']) : null,
    role: 'editor',
    status,
    synced: true,
    unsynced: 0,
    authError: null,
    undo: createUndoManager(doc),
  }
}

beforeEach(() => {
  vi.useFakeTimers({ shouldAdvanceTime: true })
  connect.mockReset()
})
afterEach(() => vi.useRealTimers())

const banner = () => screen.queryByTestId('reconnect-banner')

describe('ReconnectBanner', () => {
  it('says nothing while the connection is up', () => {
    render(<ReconnectBanner state={state('connected')} />)
    expect(banner()).toBeNull()
  })

  it('waits before reporting an outage, so a blip goes unmentioned', async () => {
    const { rerender } = render(<ReconnectBanner state={state('disconnected')} />)
    expect(banner()).toBeNull()

    await act(() => vi.advanceTimersByTimeAsync(1000))
    rerender(<ReconnectBanner state={state('connected')} />)
    await act(() => vi.advanceTimersByTimeAsync(5000))
    expect(banner()).toBeNull()
  })

  it('explains an outage that lasts, and offers to try again at once', async () => {
    render(<ReconnectBanner state={state('disconnected')} />)
    await act(() => vi.advanceTimersByTimeAsync(3000))

    const shown = screen.getByTestId('reconnect-banner')
    expect(shown).toHaveTextContent(messages.collab.offlineTitle)
    expect(shown).toHaveTextContent(messages.collab.offlineBanner)

    await userEvent.click(screen.getByRole('button', { name: messages.collab.retryNow }))
    expect(connect).toHaveBeenCalledOnce()
  })

  it('disappears as soon as the connection is back', async () => {
    const { rerender } = render(<ReconnectBanner state={state('disconnected')} />)
    await act(() => vi.advanceTimersByTimeAsync(3000))
    expect(banner()).toBeInTheDocument()

    rerender(<ReconnectBanner state={state('connected')} />)
    expect(banner()).toBeNull()
  })

  it('has nothing to report in local mode, where there is no server', async () => {
    render(<ReconnectBanner state={state('connecting', { remote: false })} />)
    await act(() => vi.advanceTimersByTimeAsync(5000))
    expect(banner()).toBeNull()
  })
})
