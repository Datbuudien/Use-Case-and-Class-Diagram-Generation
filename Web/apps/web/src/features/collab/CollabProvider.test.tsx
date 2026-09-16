import { addClassifier, createDiagram, getDocMeta, listDiagrams } from '@uml/diagram-core'
import { act, render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import * as Y from 'yjs'
import type { CollabState } from './collab-context'
import { CollabProvider } from './CollabProvider'
import { useCollab } from './use-collab'

function renderWithProvider() {
  const captured: { state: CollabState | null } = { state: null }
  function Probe() {
    captured.state = useCollab()
    return <span>ready</span>
  }
  const view = render(
    <CollabProvider projectId="p-1" mode="local">
      <Probe />
    </CollabProvider>,
  )
  return { ...view, captured }
}

describe('CollabProvider (local mode)', () => {
  it('provides an initialised document with the remote-ready shape', async () => {
    const { captured } = renderWithProvider()
    expect(await screen.findByText('ready')).toBeInTheDocument()
    const state = captured.state!
    expect(state).toMatchObject({ provider: null, role: 'editor', status: 'connected', synced: true, unsynced: 0 })
    expect(state.doc.guid).toBe('p-1')
    expect(getDocMeta(state.doc).get('schemaVersion')).toBe('1.2')
  })

  it('undoes local commands only', async () => {
    const { captured } = renderWithProvider()
    await screen.findByText('ready')
    const { doc, undo } = captured.state!
    const id = createDiagram(doc, { type: 'class', name: 'Model' }, 'remote')
    act(() => {
      addClassifier(doc, id, { name: 'Book' })
    })
    expect(undo.undoStack).toHaveLength(1)
    undo.undo()
    expect(listDiagrams(doc)).toHaveLength(1)
    const remote = new Y.Doc()
    Y.applyUpdate(remote, Y.encodeStateAsUpdate(doc))
    addClassifier(remote, id, { name: 'Author' })
    Y.applyUpdate(doc, Y.encodeStateAsUpdate(remote, Y.encodeStateVector(doc)), 'remote')
    expect(undo.undoStack).toHaveLength(0)
  })

  it('destroys the document when unmounted', async () => {
    const { captured, unmount } = renderWithProvider()
    await screen.findByText('ready')
    let destroyed = false
    captured.state!.doc.on('destroy', () => {
      destroyed = true
    })
    unmount()
    expect(destroyed).toBe(true)
  })
})
