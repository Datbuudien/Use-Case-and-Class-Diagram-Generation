import { createUndoManager } from '@uml/diagram-core'
import { render, screen } from '@testing-library/react'
import { createMemoryRouter, RouterProvider } from 'react-router'
import { describe, expect, it } from 'vitest'
import * as Y from 'yjs'
import { messages } from '@/messages/vi'
import { CollabContext, type CollabState } from './collab-context'
import { CollabGate } from './CollabGate'

function renderGate(values: Partial<CollabState>) {
  const doc = new Y.Doc()
  const state: CollabState = {
    doc,
    provider: {} as CollabState['provider'],
    role: 'editor',
    status: 'connected',
    synced: false,
    unsynced: 0,
    authError: null,
    undo: createUndoManager(doc),
    ...values,
  }
  const routes = [
    {
      path: '/p/:projectId',
      element: (
        <CollabContext.Provider value={state}>
          <CollabGate>
            <p>sơ đồ</p>
          </CollabGate>
        </CollabContext.Provider>
      ),
    },
  ]
  render(<RouterProvider router={createMemoryRouter(routes, { initialEntries: ['/p/p-1'] })} />)
}

describe('CollabGate', () => {
  it('holds the editor back until the document has arrived', () => {
    renderGate({ synced: false, status: 'connecting' })
    expect(screen.getByText(messages.collab.opening)).toBeInTheDocument()
    expect(screen.queryByText('sơ đồ')).not.toBeInTheDocument()
  })

  it('says it is retrying while the first connection is not up', () => {
    renderGate({ synced: false, status: 'disconnected' })
    expect(screen.getByText(messages.collab.reconnecting)).toBeInTheDocument()
  })

  it('shows the editor once the document has arrived', () => {
    renderGate({ synced: true })
    expect(screen.getByText('sơ đồ')).toBeInTheDocument()
  })

  it('keeps the editor open when the connection drops afterwards', () => {
    renderGate({ synced: true, status: 'disconnected' })
    expect(screen.getByText('sơ đồ')).toBeInTheDocument()
  })

  it('explains a refused socket instead of waiting forever', () => {
    renderGate({ synced: false, authError: 'Unauthorized' })
    expect(screen.getByRole('alert')).toHaveTextContent(messages.collab.accessDenied)
    expect(screen.getByRole('link', { name: messages.collab.backToProjects })).toBeInTheDocument()
  })
})
